"""Daily update of the confirmed look-alike reference index (see `atlas_reference`).

    python -m what_to_id.reference_update plan --index DIR --out todo.json [--since ISO]
    python -m what_to_id.atlas_update encode --todo todo.json --shard 0 --shards 4 \\
        --out vec-0.npz
    python -m what_to_id.reference_update apply --index DIR --todo todo.json \\
        --vectors 'vec-*.npz' --part delta-20260101-0300
    python -m what_to_id.reference_update compact --index DIR

`plan` asks iNaturalist for BC research-grade observations with an openly licensed first photo that
changed since the cursor (the manifest's ``update.updated_at``, or ``--since`` on the first run),
oldest change first, skips uuids already in the rows file and stops at ``--max-new``. `encode` is
`atlas_update encode` (BioCLIP 2.5, CPU, sharded, resumable). `apply` appends the vectors as one
part with row-number ids, extends the rows files and moves the cursor to the last observation of
the planned list whose whole prefix is encoded or failed, so an unfinished run is planned again
tomorrow. The cursor is part of the manifest, so it only advances when the push that carries the
manifest lands. Dedup by uuid makes every step idempotent: the query overlaps the cursor by
`OVERLAP` and an observation already in the rows is never added twice.

shortcut: an observation that later loses research grade stays in the index, and a failed photo
download is not retried; a periodic reseed from the iNaturalist open data export fixes both.
"""

from __future__ import annotations

import argparse
import glob
import json
import logging
import sys
import time
import uuid as uuidlib
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from what_to_id import atlas_index, inat
from what_to_id import atlas_reference as ref
from what_to_id.atlas_index_io import check_ids, read_manifest, write_manifest
from what_to_id.atlas_update import _check_model, _load_vectors

log = logging.getLogger("what_to_id")

OPEN_LICENSES = "cc0,cc-by,cc-by-nc,cc-by-sa,cc-by-nc-sa,cc-by-nd,cc-by-nc-nd"
OVERLAP = pd.Timedelta(hours=1)  # re-read this much before the cursor: search lag, equal timestamps
WINDOW_PAGES = 50  # the API serves at most 10,000 results per query, so restart past that
MAX_NEW = 6000  # per run; four 160-minute CPU shards embed about 15k photos (2.4 s each)
Fetch = Callable[[dict], list[dict]]


def _utc(value) -> pd.Timestamp:
    t = pd.Timestamp(value)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def _iso(t: pd.Timestamp) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _fetcher() -> Fetch:
    session = inat.make_session()

    def fetch(params: dict) -> list[dict]:
        time.sleep(inat.SLEEP)
        return inat._results(session, params)

    return fetch


def _query(since: pd.Timestamp) -> dict:
    return {
        "place_id": inat.BC_PLACE_ID,
        "quality_grade": "research",
        "photos": "true",
        "photo_license": OPEN_LICENSES,
        "updated_since": _iso(since),
        "order_by": "updated_at",
        "order": "asc",
        "per_page": inat.PER_PAGE,
    }


def _scan(fetch: Fetch, since: pd.Timestamp) -> Iterator[dict]:
    """Observations changed since ``since``, oldest change first, across the 10k-result window."""
    while True:
        last = None
        for page in range(1, WINDOW_PAGES + 1):
            res = fetch({**_query(since), "page": page})
            yield from res
            if len(res) < inat.PER_PAGE:
                return
            last = res[-1]
        nxt = _utc(last["updated_at"])
        if nxt <= since:
            raise ValueError(f"{WINDOW_PAGES * inat.PER_PAGE} observations share one updated_at")
        since = nxt


def _item(obs: dict) -> dict | None:
    """The fields the index needs, or None without an openly licensed first photo or a taxon."""
    photos, taxon = obs.get("photos") or [], obs.get("taxon") or {}
    if not (photos and photos[0].get("license_code") and taxon.get("id") and obs.get("uuid")):
        return None
    return {
        "id": int(obs["id"]),
        "uuid": str(obs["uuid"]),
        "taxon_id": int(taxon["id"]),
        "taxon_name": str(taxon.get("name") or ""),
        "observer_id": int((obs.get("user") or {}).get("id") or 0),
        "updated_at": _iso(_utc(obs["updated_at"])),
        "url": str(photos[0].get("url", "")).replace("/square.", "/medium."),
    }


def _known(index) -> set[bytes]:
    rec, _ = ref.load_rows(index)
    return set(rec["uuid"].tolist())


def cursor_of(manifest: dict) -> str | None:
    return (manifest.get("update") or {}).get("updated_at")


# ---- plan -------------------------------------------------------------------------------
def plan(
    index,
    out,
    *,
    since: str | None = None,
    max_new: int = MAX_NEW,
    fetch: Fetch | None = None,
    now: pd.Timestamp | None = None,
) -> dict:
    """Write ``out`` (the `atlas_update encode` todo plus the items' metadata) and summarise."""
    if max_new < 1:
        raise ValueError("--max-new must be positive")
    cursor = cursor_of(read_manifest(index)) or since
    if not cursor:
        raise ValueError("the manifest has no update.updated_at; pass --since for the first run")
    start = _utc(cursor)
    known, seen = _known(index), set()
    items, scanned, end = [], 0, start
    for obs in _scan(fetch or _fetcher(), start - OVERLAP):
        scanned += 1
        end = max(end, _utc(obs["updated_at"]))
        item = _item(obs)
        if item is None or uuid_bytes(item["uuid"]) in known or item["uuid"] in seen:
            continue
        seen.add(item["uuid"])
        items.append(item)
        if len(items) >= max_new:
            break
    capped = len(items) >= max_new
    if capped:
        end = _utc(items[-1]["updated_at"])  # everything after it is planned again next run
    todo = {
        "since": _iso(start),
        "scan_end": _iso(end),
        "ids": [i["id"] for i in items],
        "urls": [i["url"] for i in items],
        "items": items,
    }
    Path(out).write_text(json.dumps(todo))
    return {
        "since": todo["since"],
        "scan_end": todo["scan_end"],
        "scanned": scanned,
        "planned": len(items),
        "capped": capped,
        "behind_hours": round(((now or pd.Timestamp.now("UTC")) - end).total_seconds() / 3600, 1),
        "next_id": ref.next_row_id(index),
        "parts": len(read_manifest(index)["parts"]),
    }


def uuid_bytes(u: str) -> bytes:
    return uuidlib.UUID(u).bytes


# ---- apply ------------------------------------------------------------------------------
def apply(index, todo, vectors: list[str], part: str, *, now: datetime | None = None) -> dict:
    """Append the encoded photos as ``part``, extend the rows files, move the cursor last."""
    manifest = read_manifest(index)
    spec = json.loads(Path(todo).read_text())
    items = spec["items"]
    by_id = {i["id"]: i for i in items}
    loaded = [(v, _load_vectors(v)) for v in vectors]
    for v, p in loaded:
        if p["E"].shape[1:] != (manifest["dims"],):
            raise ValueError(f"dims mismatch: {v} has {p['E'].shape[1:]}, index {manifest['dims']}")
        _check_model(manifest, p["info"], v)
    ids = np.concatenate([p["ids"] for _, p in loaded]) if loaded else np.empty(0, np.int64)
    E = np.concatenate([p["E"] for _, p in loaded]) if loaded else np.empty((0, manifest["dims"]))
    failed = {int(i) for _, p in loaded for i in p["failed"]}
    if len(ids):
        check_ids(ids, len(ids))  # duplicates across or within files
    stray = (set(ids.tolist()) | failed) - by_id.keys()
    if stray:
        raise ValueError(f"vectors for ids the todo does not list, e.g. {sorted(stray)[0]}")

    known = _known(index)
    order = {i["id"]: n for n, i in enumerate(items)}
    rows = sorted(
        (r for r, i in enumerate(ids.tolist()) if uuid_bytes(by_id[i]["uuid"]) not in known),
        key=lambda r: order[int(ids[r])],
    )
    added = [by_id[int(ids[r])] for r in rows]
    start = ref.next_row_id(index)
    if added:
        atlas_index.append(index, part, E[rows], np.arange(start, start + len(added)))
        ref.append_rows(
            index,
            [i["uuid"] for i in added],
            [i["taxon_id"] for i in added],
            [i["taxon_name"] for i in added],
            [i["observer_id"] for i in added],
            start=start,
        )
    # the cursor moves over the planned prefix that is encoded, failed or already indexed
    done = set(ids.tolist()) | failed
    prefix = 0
    while prefix < len(items) and (
        items[prefix]["id"] in done or uuid_bytes(items[prefix]["uuid"]) in known
    ):
        prefix += 1
    old = cursor_of(manifest) or spec["since"]
    new = (
        spec["scan_end"]
        if prefix == len(items)
        else (items[prefix - 1]["updated_at"] if prefix else old)
    )
    manifest = read_manifest(index)
    manifest["update"] = {
        "updated_at": max(old, new),
        "added": len(added),
        "failed": len(failed),
        "at": (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    write_manifest(index, manifest)
    return {
        "added": len(added),
        "failed": len(failed),
        "unfinished": len(items) - prefix,
        "first_id": start,
        "cursor": manifest["update"]["updated_at"],
        "count": manifest["count"],
        "parts": len(manifest["parts"]),
    }


def compact(index, *, now: datetime | None = None) -> dict:
    """Fold the parts into one, under a new name so a reader holding the old manifest is safe."""
    name = "base-" + (now or datetime.now(UTC)).strftime("%Y%m%d-%H%M")
    m = atlas_index.compact(index, name=name)
    return {"parts": [p["name"] for p in m["parts"]], "count": m["count"]}


# ---- cli --------------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m what_to_id.reference_update", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("plan")
    sp.add_argument("--index", required=True)
    sp.add_argument("--out", required=True)
    sp.add_argument("--since", help="first-run cursor, ISO date or datetime (UTC)")
    sp.add_argument("--max-new", type=int, default=MAX_NEW)
    sp = sub.add_parser("apply")
    sp.add_argument("--index", required=True)
    sp.add_argument("--todo", required=True)
    sp.add_argument("--vectors", nargs="*", default=[], help="vec-*.npz files or glob patterns")
    sp.add_argument("--part", required=True, help="new part name, e.g. delta-20260101-0300")
    sp = sub.add_parser("compact")
    sp.add_argument("--index", required=True)
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        if a.cmd == "plan":
            result = plan(a.index, a.out, since=a.since, max_new=a.max_new)
        elif a.cmd == "apply":
            files = sorted({f for pat in a.vectors for f in (glob.glob(pat) or [pat])})
            result = apply(a.index, a.todo, files, a.part)
        else:
            result = compact(a.index)
    except (ValueError, FileNotFoundError, KeyError) as exc:
        print(f"reference_update {a.cmd}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
