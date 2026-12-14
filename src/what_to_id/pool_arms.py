"""The ``--pool-arms`` file of ``what_to_id.analysis``: list and map score per pool record.

``confirmatory``'s ``p_pool`` redraws lists over the whole pool, so it needs the list of every
pool record participants identified, served or not. A record nobody identified adds 0 under every
redraw, so this keeps only the pool records named in ``--ids`` (the served log and the
participants' identifications, ``what_to_id.blitz_ids``). The list comes from the build's keyed
rule (``assign.assign_keyed``): the same ``--arms`` in the same order and the same key give each
record the list it had in every daily build. The output names lists in the clear, so it stays
private like the key.

    python -m what_to_id.pool_arms --pools state/days/pool-*.parquet \\
        --ids served_log.parquet blitz/identifications.parquet \\
        --arms "$ARMS" --webapp-dir "$WTB_DIR" --out pool_arms.parquet

The file holds the served records too (they are in the served log), so one read-back gives the
idents file the analysis needs (``--pool`` is any one daily pool file; ``--out`` is required):

    python -m what_to_id.readback --pool state/days/pool-DAY.parquet \\
        --assign pool_arms.parquet --out readback.parquet

Use only the ``_idents`` and ``_obs`` files of that run. Its printed table and ``readback.parquet``
count every record of this file under ``n_served``, served or not. Then pass this file to
``what_to_id.analysis --pool-arms``, with the served log still in ``--served``.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Sequence
from pathlib import Path

import pandas as pd

from what_to_id.assign import assign_keyed
from what_to_id.cells import score_records
from what_to_id.manifest import key_from_env

ID_COLUMNS = ("id", "observation_id")


def read_ids(paths: Iterable[Path]) -> set[int]:
    """Record ids from parquet files that carry an ``id`` or ``observation_id`` column."""
    ids: set[int] = set()
    for path in paths:
        have = pd.read_parquet(path, engine="pyarrow").columns
        col = next((c for c in ID_COLUMNS if c in have), None)
        if col is None:
            raise ValueError(f"{path}: no column of {ID_COLUMNS}")
        ids.update(pd.read_parquet(path, columns=[col], engine="pyarrow")[col].astype("int64"))
    return ids


def pool_arms(
    pools: Iterable[pd.DataFrame], ids: set[int], arms: Sequence[str], *, key: bytes
) -> pd.DataFrame:
    """The daily pools' records in ``ids``, one row each, with the keyed list as ``arm``."""
    kept = [pool[pool["id"].isin(ids)] for pool in pools]
    if not kept:
        raise ValueError("no pool files")
    pool = pd.concat(kept, ignore_index=True).drop_duplicates("id", keep="last")
    if pool.empty:
        raise ValueError("none of the ids is in a pool file")
    arm_of = assign_keyed(pool, arms, key=key).set_index("id")["arm"]
    return pool.assign(arm=pool["id"].map(arm_of)).sort_values("id").reset_index(drop=True)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="List and map score of identified pool records.")
    ap.add_argument("--pools", required=True, type=Path, nargs="+", help="daily pool parquets")
    ap.add_argument("--ids", required=True, type=Path, nargs="+", help="parquets naming records")
    ap.add_argument("--arms", required=True, help="the build's --arms, same names and order")
    ap.add_argument("--key-env", default="WHAT_TO_ID_KEY")
    ap.add_argument("--webapp-dir", required=True, type=Path, help="where-to-blitz grid")
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args(argv)
    arms = [name.strip() for name in a.arms.split(",") if name.strip()]
    pools = (pd.read_parquet(p, engine="pyarrow") for p in a.pools)
    out = pool_arms(pools, read_ids(a.ids), arms, key=key_from_env(a.key_env))
    out["cell_score"] = score_records(out, webapp_dir=a.webapp_dir).to_numpy()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    out[["id", "arm", "cell_score"]].to_parquet(a.out, engine="pyarrow", index=False)
    print(f"{len(out)} pool records -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
