#!/usr/bin/env python3
"""Seed an all-time map pool for a place from files, without a bulk pull from iNaturalist.

    scripts/seed_map_pool.py --export canada.parquet --fresh map-state/pool.parquet \
        --fresh pool-state-ca/pool.parquet --tree taxonomy.json --out pool.parquet

The fresh pools (``pool_state sync`` keeps them current) are taken as they are, the first one
winning a shared id. Between them they hold every BC record and every record observed since
``--fresh-since``, so the export only fills what is left: needs-ID records outside ``--fresh-place``
observed before ``--fresh-since``. An export row is as old as the export, and the export lists
only records with open coordinates and does not say whether a record has a photo; the first
``pool_state sync`` and ``reconcile`` on the result bring those in line.

The export (an iNaturalist CSV export saved as parquet) lacks some of the pool's columns. The v2
export has image_url, created_at and user_id, which become photo_url, created_at and user_id (the
observer, for the Who filter's Observed); an older export lacks them, and then created_at is read
off the record id, which iNaturalist hands out in upload order, between the fresh pools' records,
and photo_url stays empty. Rank comes from the taxon
tree; ident_count is agreements plus disagreements; introduced and threatened stay empty until a
sync replaces the row, as does user_id when the file leaves it out.

Then build the map and its tree from the result, for Canada:

    python -m what_to_id.page_map --pool pool.parquet --tree taxonomy.json --place-id 6712 \
        --totals --out site/canada
    python -m what_to_id.tree_page --out site/canada
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

EXPORT_COLS = {
    "id": "id",
    "observed_on": "observed_on",
    "latitude": "lat",
    "longitude": "lon",
    "iconic_taxon_name": "iconic_taxon",
    "taxon_id": "taxon_id",
    "scientific_name": "taxon_name",
    "num_identification_agreements": "agree",
    "num_identification_disagreements": "disagree",
    "common_name": "common_name",
    "coordinates_obscured": "obscured",
    "public_positional_accuracy": "pos_acc",
    "license": "license_code",
    "place_admin1_name": "admin1",
}
# Read when the export has them (the v2 export does): the pool's photo_url, created_at and user_id.
OPTIONAL_COLS = {"image_url": "photo_url", "created_at": "created_at", "user_id": "user_id"}


def export_rows(path: Path, *, place: str, since: str) -> pd.DataFrame:
    """The export's needs-ID records outside ``place`` observed before ``since``, as pool rows."""
    have = set(pq.read_schema(path).names)
    cols = list(EXPORT_COLS) + [c for c in OPTIONAL_COLS if c in have]
    df = pd.read_parquet(path, columns=cols, filters=[("quality_grade", "==", "needs_id")]).rename(
        columns={**EXPORT_COLS, **OPTIONAL_COLS}
    )
    observed = pd.to_datetime(df["observed_on"], errors="coerce")
    df = df[(df["admin1"] != place) & (observed < pd.Timestamp(since))]
    df = df[df["lat"].notna() & df["lon"].notna()].drop_duplicates("id").copy()
    df["observed_on"] = observed[df.index].dt.strftime("%Y-%m-%d")
    df["ident_count"] = df["agree"].fillna(0) + df.pop("disagree").fillna(0)
    df["license_code"] = df["license_code"].str.lower()
    if "created_at" in df:
        stamp = pd.to_datetime(df["created_at"], utc=True, errors="coerce")
        df["created_at"] = stamp.dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    return df.drop(columns="admin1")


def created_from_ids(ids: np.ndarray, fresh: pd.DataFrame) -> np.ndarray:
    """An upload time for each id, read between the fresh records' ids and upload times."""
    known = fresh[["id", "created_at"]].dropna().sort_values("id")
    t = pd.to_datetime(known["created_at"], utc=True, format="mixed").dt.as_unit("s")
    at = np.interp(ids, known["id"].to_numpy(), np.maximum.accumulate(t.astype("int64").to_numpy()))
    stamp = pd.to_datetime(at.astype("int64"), unit="s", utc=True)  # seconds, whatever pandas' unit
    return stamp.strftime("%Y-%m-%dT%H:%M:%SZ").to_numpy()


def seed(export: pd.DataFrame, fresh: list[pd.DataFrame], tree: dict) -> pd.DataFrame:
    """The fresh pools, then the export rows they lack, in the fresh pools' columns."""
    if not fresh:
        raise ValueError("need at least one fresh pool: its columns and upload times are the model")
    base = pd.concat(fresh, ignore_index=True).drop_duplicates("id", keep="first")
    add = export[~export["id"].isin(base["id"])].copy()
    guess = pd.Series(created_from_ids(add["id"].to_numpy(), base), index=add.index)
    add["created_at"] = add["created_at"].fillna(guess) if "created_at" in add else guess
    add["rank"] = add["taxon_id"].map(lambda t: (tree.get(str(int(t))) or [None] * 4)[3], "ignore")
    out = pd.concat([base, add.reindex(columns=base.columns)], ignore_index=True)
    return out.astype(base.dtypes.to_dict()).sort_values("id").reset_index(drop=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--export", required=True, type=Path)
    ap.add_argument("--fresh", required=True, type=Path, action="append")
    ap.add_argument("--tree", type=Path, help="taxonomy.json, for the export rows' ranks")
    ap.add_argument("--fresh-place", default="British Columbia")
    ap.add_argument("--fresh-since", default="2025-01-01")
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args(argv)
    tree = json.loads(a.tree.read_text())["taxa"] if a.tree else {}
    rows = export_rows(a.export, place=a.fresh_place, since=a.fresh_since)
    fresh = [pd.read_parquet(p) for p in a.fresh]
    pool = seed(rows, fresh, tree)
    pool.to_parquet(a.out, index=False)
    kept = int(pool["id"].isin(rows["id"]).sum()) - sum(
        int(f["id"].isin(rows["id"]).sum()) for f in fresh
    )
    print(f"{len(pool):,} records: {len(pool) - kept:,} fresh, {kept:,} from the export")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
