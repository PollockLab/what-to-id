"""Shards: the daily build cut by taxon group, and the shards joined back into the one build.

A list's order is computed within one taxon group and a record's list is a keyed hash of its id,
so building the groups apart serves the same batches as building them together. `pool` cuts a
shard's groups out of a pool. `combine` joins what each shard's build left (scripts/daily.sh
build with SHARD_GROUPS: its groups, its day pool, its build record, its served log and its
rows of the state pool) into the state and the study.json of the one build. None of those files
names a list, so they can pass between public jobs; the lists come back from the key.

    python -m what_to_id.shards pool --pool POOL.parquet --groups Aves,Plantae --out SHARD.parquet
    python -m what_to_id.shards combine --state STATE --site SITE --freeze DAY --key-env NAME DIR...
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import pandas as pd

from what_to_id.batches import UNKNOWN_GROUP
from what_to_id.manifest import (
    Manifest,
    blind_labels_keyed,
    build_record,
    key_fingerprint,
    key_from_env,
    sha256_file,
)
from what_to_id.page_rotation import write_study
from what_to_id.pool_state import _atomic_write
from what_to_id.served_log import append_served

log = logging.getLogger("what_to_id")

EMPTY = 3  # `pool` exit status when the groups hold no pool rows
# Build record fields that describe one shard's inputs; every other field must agree.
PER_SHARD = {
    "pool_sha256",
    "pool_rows",
    "served_rows",
    "created_at",
    "input_files",
    "embeddings_sha256",
    "reference_sha256",
    "backbone",
    "machine",  # shards may run on different runners
}


def in_groups(pool: pd.DataFrame, groups: list[str]) -> pd.Series:
    return pool["iconic_taxon"].fillna(UNKNOWN_GROUP).astype(str).isin(groups)


def shard_pool(pool_path: Path, groups: list[str], out: Path) -> int:
    """Write the rows of `groups`, in pool order, to `out`; return how many."""
    pool = pd.read_parquet(pool_path)
    # Named here, so the base files, the bundle and the lists all find the no-group records.
    part = pool[in_groups(pool, groups)].fillna({"iconic_taxon": UNKNOWN_GROUP})
    out.parent.mkdir(parents=True, exist_ok=True)
    part.to_parquet(out, index=False)
    return len(part)


def _input_files(records: list[dict]) -> dict[str, dict]:
    merged: dict[str, dict] = {}
    for record in records:
        for role, files in record["input_files"].items():
            merged.setdefault(role, {}).update(files)
    return {role: dict(sorted(files.items())) for role, files in merged.items()}


def _sha_if_single(files: dict[str, dict]) -> str | None:
    return next(iter(files.values()))["sha256"] if len(files) == 1 else None


def _machines(records: list[dict]) -> dict | None:
    """The shards' machine block when they agree, else the distinct blocks under "shards"."""
    blocks = [r["machine"] for r in records if r.get("machine")]
    distinct = [b for i, b in enumerate(blocks) if b not in blocks[:i]]
    if len(distinct) > 1:
        return {"shards": distinct}
    return distinct[0] if distinct else None


def combine(shards: list[Path], state: Path, site: Path, freeze: str, key: bytes) -> Manifest:
    """Join the shard builds of `freeze` into state/ and site/study.json; return the manifest.

    Refuses shards that overlap, disagree on a build setting, or were not assigned with `key`.
    """
    groups = [(d / "groups").read_text().strip().split(",") for d in shards]
    flat = [g for gs in groups for g in gs]
    if len(set(flat)) != len(flat):
        raise ValueError("a taxon group is in more than one shard")
    built = [d for d in shards if (d / "build.json").exists()]
    for d in sorted(set(shards) - set(built)):
        log.info("shard %s built nothing: no pool records in its groups", d)
    if not built:
        raise ValueError("no shard built anything")
    records = [json.loads((d / "build.json").read_text()) for d in built]
    first = records[0]
    for d, record in zip(built, records, strict=True):
        differ = sorted(k for k in set(first) - PER_SHARD if record.get(k) != first[k])
        if differ:
            raise ValueError(f"{d}: build record differs from {built[0]} in {differ}")
    if first["assignment"] != "keyed" or first["freeze"] != freeze:
        raise ValueError(f"shards must be keyed builds of {freeze}")
    if key_fingerprint(key) != first["key_fingerprint"]:
        raise ValueError("the key is not the one the shards were built with")
    # Each shard hashed the state pool it started from; that must be the pool combine starts from.
    want = sha256_file(state / "pool.parquet")
    for d in built:
        recorded = d / "start-pool.sha256"
        if not recorded.exists() or recorded.read_text().strip() != want:
            raise ValueError(f"{d} was not built from the state pool combine starts from")

    # The state pool is sorted by id (pool_state.merge_new), so the one build's pool is too.
    pool = pd.concat([pd.read_parquet(d / "pool.parquet") for d in built], ignore_index=True)
    pool = pool.sort_values("id", kind="stable").reset_index(drop=True)
    days = state / "days"
    days.mkdir(parents=True, exist_ok=True)
    _atomic_write(pool, days / f"pool-{freeze}.parquet")

    # The one build writes its rows list by list in name order, then group, batch and position.
    labels = blind_labels_keyed(first["arms"], key)
    arm_of = {label: arm for arm, label in labels.items()}
    served = pd.concat([pd.read_parquet(d / "served.parquet") for d in built], ignore_index=True)
    served = served[served["build_date"] == freeze]
    served = (
        served.assign(arm=served["label"].map(arm_of))
        .sort_values(["arm", "group", "batch_index", "position"])
        .drop(columns="arm")
        .reset_index(drop=True)
    )
    if len(served) != sum(r["served_rows"] for r in records):
        raise ValueError("the shards' served logs do not hold the rows their records count")
    batches: dict[str, dict] = {}
    for (label, group, index), rows in served.groupby(["label", "group", "batch_index"]):
        arm = arm_of[label]
        batches[f"{arm}-{group}-{index:03d}"] = {
            "arm": arm,
            "group": group,
            "ids": [int(i) for i in rows.sort_values("position")["id"]],
        }
    append_served(state / "served.parquet", served)

    inputs = _input_files(records)
    embeddings = inputs.get("embeddings", {})
    labelfirst = first.get("labelfirst")
    m = Manifest(
        **{k: v for k, v in first.items() if k not in PER_SHARD},
        arm_labels=labels,
        pool_sha256=sha256_file(days / f"pool-{freeze}.parquet"),
        pool_rows=len(pool),
        served_rows=len(served),
        created_at=max(r["created_at"] for r in records),
        input_files=inputs,
        embeddings_sha256=_sha_if_single(embeddings),
        reference_sha256=_sha_if_single(inputs.get("reference_embeddings", {})),
        backbone=next((f["backbone"] for f in embeddings.values()), None),
        batches=batches,
        labelfirst_commit=str(labelfirst.get("commit") or "") if labelfirst else "",
        machine=_machines(records),
    )
    with open(days / f"build-{freeze}.json", "w") as fh:
        json.dump(build_record(m), fh, indent=1, sort_keys=True)
        fh.write("\n")
    write_study(site, m)

    # Each shard dropped the records it found closed from its own copy of the state pool.
    state_pool = pd.read_parquet(state / "pool.parquet")
    for d, gs in zip(shards, groups, strict=True):
        if (d / "state-pool.parquet").exists():
            kept = pd.read_parquet(d / "state-pool.parquet", columns=["id"])["id"]
            state_pool = state_pool[~in_groups(state_pool, gs) | state_pool["id"].isin(kept)]
    _atomic_write(state_pool, state / "pool.parquet")
    log.info(
        "combined %d shards: %d rows served in %d batches", len(built), len(served), len(batches)
    )
    return m


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m what_to_id.shards", description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("pool", help=f"cut a shard's groups out of a pool; exits {EMPTY} if none")
    p.add_argument("--pool", required=True, type=Path)
    p.add_argument("--groups", required=True, help="comma list of taxon groups")
    p.add_argument("--out", required=True, type=Path)
    c = sub.add_parser("combine", help="join the shard builds into the one build's state")
    c.add_argument(
        "--state", required=True, type=Path, help="holds the pool the shards started from"
    )
    c.add_argument("--site", required=True, type=Path, help="where study.json goes")
    c.add_argument("--freeze", required=True)
    c.add_argument("--key-env", required=True, metavar="NAME")
    c.add_argument("shards", nargs="+", type=Path, help="a shard build's $OUT/shard")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if a.command == "pool":
        return 0 if shard_pool(a.pool, a.groups.split(","), a.out) else EMPTY
    try:
        combine(a.shards, a.state, a.site, a.freeze, key_from_env(a.key_env))
    except (OSError, ValueError, KeyError) as exc:
        ap.exit(1, f"shards: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
