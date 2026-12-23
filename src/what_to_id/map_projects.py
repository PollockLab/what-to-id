"""Which of a few iNaturalist projects each map record sits in, so the map can combine them.

For each project in PROJECTS this keeps the ids of the BC records in it that the map pool holds
(needs an ID, has a photo, observed from d1), and writes them to pool-projects.bin next to the
map's shards, which stay as they are. The page turns the lists into a per-record bitmask.

pool-projects.bin, gzipped, little-endian: uint32 header length, the header (UTF-8 JSON,
``{"projects": [{"id", "n", "since"}, ...]}``, with ``above`` and ``next`` while a listing is
unfinished), then each project's n ids, sorted, as uint32 steps
from the previous id (the first is the id itself), stored byte by byte like the shards' columns.
``since`` is when that project's list was last brought up to date.

The same file is the daily state. A full listing pages through a project with ``id_above``, 200
ids a request; that is cheap for a small project but not for a big one (the BC Biodiversity
Program holds over 500,000 BC needs-ID records, about 2,700 requests), so a big project is seeded
once with a high ``--max-requests`` and then kept up to date: ids that left the pool are dropped,
ids iNaturalist updated since the last run are added, and the id-range count check that
reconciles the pool repairs what is left (records that left the project, members added later).

The national build (WHAT_TO_ID_PLACE_ID=6712) adds PROJECTS_CA and runs with ``--no-reconcile``:
its pool is seeded from an export and lacks some records iNaturalist lists (obscured ones, and
those that changed since the export), so the count check would find the same differences on every
run. Without it a record that leaves a project while still needing an ID stays in its list until
the project is seeded again.

Every request goes through Paced: at least ``--sleep`` seconds after the one before, retries
included, and at most ``--budget`` a run. When the budget is spent, ``--deadline`` seconds have
passed, or iNaturalist answers 429 twice in a row, the run stops and saves what it has: the project
it was listing keeps its ``since`` and gains ``above`` (the id its listing reached) and ``next``
(when that listing began, its ``since`` once the listing is done), so the next run carries on from
there. A first listing stopped part way is saved the same way with an empty ``since``, and stays
off the map until it is done.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import logging
import struct
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from what_to_id.inat import (
    PER_PAGE,
    PLACE_ID,
    RETRIES,
    RETRY_STATUS,
    SLEEP,
    _results,
    make_session,
    pool_params,
    total_results,
)
from what_to_id.inat_sync import reconcile_ids

# iNaturalist project ids, found with /v1/projects?q=: 86886 is the umbrella of the BC Parks iNat
# Team Big Summer projects (2019 on). A project dropped from here leaves the state file on the next
# run; the page still takes any other project, pasted, for its Identify link only.
PROJECTS = ({"id": 86886, "title": "BC Biodiversity Program"},)
# The national map's, after BC's: what scripts/national_projects.py picks from the counts saved
# beside it (2026-12-23). Its size cutoff and request budget were chosen by hand.
PROJECTS_CA = (
    {"id": 100514, "title": "Biological Survey of Canada member observations"},
    {"id": 29325, "title": "Parks Canada / Parcs Canada"},
)
if PLACE_ID == 6712:
    PROJECTS += PROJECTS_CA
PROJECTS_NAME = "pool-projects.bin"
MAX_REQUESTS = 600
# updated_since starts this much before the last run, so a slow clock cannot skip an update
SINCE_MARGIN = pd.Timedelta(hours=1)


def encode_projects(state: dict[int, dict]) -> bytes:
    """``{project id: {"ids": ids, "since": iso time}}`` to the gzipped file."""
    head, body = [], []
    for pid, p in state.items():
        ids = np.unique(np.asarray(p["ids"], dtype=np.int64))
        if len(ids) and (ids[0] < 0 or ids[-1] > 0xFFFFFFFF):
            raise ValueError(f"project {pid}: record ids do not fit in uint32")
        steps = np.diff(ids, prepend=0).astype("<u4")
        resume = {k: p[k] for k in ("above", "next") if k in p}
        head.append({"id": int(pid), "n": len(ids), "since": p["since"], **resume})
        body.append(steps.view("u1").reshape(-1, 4).T.tobytes())
    h = json.dumps({"projects": head}, separators=(",", ":")).encode()
    return gzip.compress(struct.pack("<I", len(h)) + h + b"".join(body), compresslevel=9, mtime=0)


def decode_projects(blob: bytes) -> dict[int, dict]:
    """The file back to ``{project id: {"ids": sorted int64 ids, "since": iso time}}``."""
    raw = gzip.decompress(blob)
    if len(raw) < 4:
        raise ValueError("project file is too short")
    (hn,) = struct.unpack_from("<I", raw)
    head = json.loads(raw[4 : 4 + hn])["projects"]
    off = 4 + hn
    if len(raw) != off + 4 * sum(int(p["n"]) for p in head):
        raise ValueError("project file size does not match its header")
    out = {}
    for p in head:
        n = int(p["n"])
        planes = np.frombuffer(raw, "u1", 4 * n, off).reshape(4, n)
        steps = planes.T.copy().view("<u4").ravel()
        resume = {k: p[k] for k in ("above", "next") if k in p}
        out[int(p["id"])] = {"ids": np.cumsum(steps, dtype=np.int64), "since": p["since"], **resume}
        off += 4 * n
    return out


class Stop(Exception):
    """The run asks iNaturalist nothing more: its requests or its time are spent, or it was
    refused twice in a row."""


class Paced:
    """A session for a run that has to stay polite. Each request, a retry included, starts at
    least ``gap`` seconds after the one before ended and counts against ``budget``. After a 429 it
    waits ``pause`` seconds; a Retry-After longer than that, a second 429 with no answer taken in
    between, a spent budget or a request that would start ``deadline`` seconds or more after the
    session was made raises Stop, there and on every later request. ``session`` must not retry by
    itself.
    """

    def __init__(
        self,
        session,
        gap,
        budget=None,
        deadline=None,
        *,
        pause=60.0,
        clock=time.monotonic,
        sleep=None,
    ):
        self.session, self.gap, self.budget, self.pause = session, gap, budget, pause
        self.clock, self.sleep = clock, sleep or time.sleep
        self.deadline, self.until = deadline, None if deadline is None else clock() + deadline
        self.used = self.refused = 0
        self.ready = None  # the clock time before which no request goes out

    def get(self, url, **kw):
        for attempt in range(RETRIES):
            if self.refused > 1:
                raise Stop("iNaturalist answered 429 twice in a row")
            if self.budget is not None and self.used >= self.budget:
                raise Stop(f"the run's {self.budget} requests are spent")
            wait = 0 if self.ready is None else self.ready - self.clock()
            if self.until is not None and self.clock() + max(wait, 0) >= self.until:
                raise Stop(f"the run's {self.deadline:g} s are up")
            if wait > 0:
                self.sleep(wait)
            self.used += 1
            last, back = attempt == RETRIES - 1, max(self.gap, 2.0**attempt)
            try:
                r = self.session.get(url, **kw)
            except (requests.ConnectionError, requests.Timeout):
                self.ready = self.clock() + back
                if last:
                    raise
                continue
            self.ready = self.clock() + self.gap
            if r.status_code == 429:
                self.refused += 1
                after = r.headers.get("Retry-After") or ""
                if after.isdigit() and int(after) > self.pause:
                    self.refused = 2
                    raise Stop(f"iNaturalist answered 429 and asked for {after} s")
                self.ready = self.clock() + max(self.gap, self.pause)
            elif r.status_code not in RETRY_STATUS:
                self.refused = 0
                return r
            elif last:
                return r
            else:
                self.ready = self.clock() + back
        return r


def list_ids(params: dict, *, session, max_requests: int = MAX_REQUESTS, above: int = 0):
    """Every record id over ``above`` the query matches, paging up by ``id_above``; the requests
    used; and None, or the id to carry on from when the session stopped the run part way."""
    ids: list[int] = []
    used = 0
    q = {**params, "only_id": "true", "per_page": PER_PAGE, "order_by": "id", "order": "asc"}
    while True:
        if used >= max_requests:
            raise RuntimeError(f"listing needs more than {max_requests} requests; raise the cap")
        try:
            res = _results(session, {**q, "id_above": above})
        except Stop as e:
            _warn(f"listing stopped at id {above}: {e}")
            return np.unique(np.asarray(ids, dtype=np.int64)), used, above
        used += 1
        ids += [int(o["id"]) for o in res]
        if len(res) < PER_PAGE:
            return np.unique(np.asarray(ids, dtype=np.int64)), used, None
        above = ids[-1]


def update_projects(
    state: dict[int, dict],
    pool_ids,
    *,
    d1: str,
    now: pd.Timestamp,
    session=None,
    sleep: float = SLEEP,
    budget: int | None = None,
    deadline: float | None = None,
    max_requests: int = MAX_REQUESTS,
    projects=PROJECTS,
    reconcile: bool = True,
) -> tuple[dict[int, dict], dict[int, dict]]:
    """Bring each project's list in line with iNaturalist; returns the new state and per-project
    counts. A project that fails keeps its old list, cut to the pool, and its old ``since``; a
    project with no list yet is listed in full, or skipped if that takes over ``max_requests``.
    Without a ``session`` the requests are Paced, ``sleep`` apart, ``budget`` at most and none
    after ``deadline`` seconds; a listing the session stops is saved as far as it got (see the
    module text) and the projects after it keep their lists.
    """
    session = session or Paced(make_session(False), sleep, budget, deadline)
    pool = np.unique(np.asarray(pool_ids, dtype=np.int64))
    tomorrow = (now + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    stamp = now.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")
    out: dict[int, dict] = {}
    stats: dict[int, dict] = {}
    stopped = False
    for p in projects:
        pid = int(p["id"])
        params = {**pool_params(None, d1=d1, freeze=tomorrow), "project_id": pid}
        old = state.get(pid)
        st = stats[pid] = {"requests": 0}
        try:
            if stopped:
                raise Stop("the run stopped before it")
            if old is None:
                n = total_results(params, session=session)
                st["requests"] = 1
                if n // PER_PAGE + 1 > max_requests - 1:
                    raise RuntimeError(
                        f"{n:,} records need about {n // PER_PAGE + 1} requests to list, over the "
                        f"cap of {max_requests}; seed it with a higher --max-requests"
                    )
                ids, used, above = list_ids(params, session=session, max_requests=max_requests)
                st.update(requests=1 + used, listed=len(ids))
                out[pid] = {"ids": ids, "since": stamp}
                if above is not None:
                    stopped = True
                    out[pid] = {"ids": ids, "since": "", "above": above, "next": stamp}
            else:
                kept = np.intersect1d(old["ids"], pool)
                if old["since"]:  # empty while a first listing is unfinished: that takes them all
                    since = pd.Timestamp(old["since"]) - SINCE_MARGIN
                    params["updated_since"] = since.strftime("%Y-%m-%dT%H:%M:%SZ")
                new, used, above = list_ids(
                    params,
                    session=session,
                    max_requests=max_requests,
                    above=old.get("above", 0),
                )
                ids = np.union1d(kept, new)
                gone, missing, used2 = (), (), 0
                if reconcile and above is None:
                    try:
                        # the session spaces the requests
                        gone, missing, used2 = reconcile_ids(
                            ids,
                            d1=d1,
                            session=session,
                            sleep=0,
                            max_requests=max_requests - used,
                            extra={"project_id": pid},
                        )
                    except Stop as e:
                        _warn(f"project {pid} ({p['title']}): no count check, {e}")
                        stopped = True
                gone_a, missing_a = (np.array(sorted(x), dtype=np.int64) for x in (gone, missing))
                ids = np.union1d(np.setdiff1d(ids, gone_a), missing_a)
                st.update(
                    requests=used + used2,
                    left_pool=len(old["ids"]) - len(kept),
                    updated=len(new),
                    gone=len(gone),
                    missing=len(missing),
                )
                out[pid] = {"ids": ids, "since": old.get("next", stamp)}
                if above is not None:
                    stopped = True
                    resume = {"above": above, "next": old.get("next", stamp)}
                    out[pid] = {"ids": ids, "since": old["since"], **resume}
        except (requests.RequestException, RuntimeError, KeyError, ValueError, Stop) as e:
            stopped = stopped or isinstance(e, Stop)
            _warn(f"project {pid} ({p['title']}): {e}; keeping its last list")
            if old is not None:
                out[pid] = {**old, "ids": np.intersect1d(old["ids"], pool)}
        if pid in out:
            st["n"] = len(out[pid]["ids"])
    return out, stats


def load_projects(path: Path | None) -> bytes | None:
    """The project file for the map, or None (with a warning) if it is missing or unreadable."""
    if path is None:
        return None
    try:
        blob = Path(path).read_bytes()
        decode_projects(blob)
    except (OSError, ValueError, KeyError, EOFError, gzip.BadGzipFile) as e:
        _warn(f"building the map without project filters: {e}")
        return None
    return blob


def project_meta(blob: bytes, projects=PROJECTS) -> dict | None:
    """What the page needs to read the file: its versioned name and the configured projects in
    it, in PROJECTS order, less any whose first listing is unfinished. None when the file holds
    none of them."""
    have = decode_projects(blob)
    rows = [
        {"id": p["id"], "title": p["title"], "n": len(have[p["id"]]["ids"])}
        for p in projects
        if p["id"] in have and have[p["id"]]["since"]
    ]
    if not rows:
        return None
    v = hashlib.sha256(blob).hexdigest()[:12]
    return {"file": f"{PROJECTS_NAME}?v={v}", "list": rows}


def add_projects(blobs: dict, meta: dict, path: Path | None) -> None:
    """Add the project file and its page meta to the map's files, if the file is readable."""
    if (blob := load_projects(path)) and (pm := project_meta(blob)):
        blobs[PROJECTS_NAME], meta["projects"] = blob, pm


def _warn(msg: str) -> None:
    from what_to_id.page_map import _warn as warn

    warn(msg)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Update the map's project lists (pool-projects.bin).")
    ap.add_argument("--pool", required=True, type=Path, help="the map pool parquet")
    ap.add_argument("--state", required=True, type=Path, help="pool-projects.bin, read and written")
    ap.add_argument("--d1", required=True)
    ap.add_argument("--max-requests", type=int, default=MAX_REQUESTS, help="per project")
    ap.add_argument("--sleep", type=float, default=SLEEP, help="seconds between requests")
    ap.add_argument("--budget", type=int, help="requests a run; the rest waits for the next run")
    ap.add_argument("--deadline", type=float, help="seconds after which no request starts")
    ap.add_argument("--no-reconcile", action="store_true", help="skip the id-range count check")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    log = logging.getLogger("what_to_id")
    state = decode_projects(a.state.read_bytes()) if a.state.exists() else {}
    pool_ids = pd.read_parquet(a.pool, columns=["id"])["id"]
    new, stats = update_projects(
        state,
        pool_ids,
        d1=a.d1,
        now=pd.Timestamp.now("UTC"),
        sleep=a.sleep,
        budget=a.budget,
        deadline=a.deadline,
        max_requests=a.max_requests,
        reconcile=not a.no_reconcile,
    )
    for pid, st in stats.items():
        log.info("project %d: %s", pid, json.dumps(st))
    if not new:
        _warn("no project list could be built")
        return 1
    blob = encode_projects(new)
    tmp = a.state.with_suffix(".tmp")
    tmp.write_bytes(blob)
    tmp.replace(a.state)
    log.info("wrote %s (%d bytes)", a.state, len(blob))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
