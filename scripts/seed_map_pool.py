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

The export also names each record's province or territory, kept as the pool's admin1 column (the
map's pool-admin1.bin, map_points.py). The fresh pools do not: the first one is the
``--fresh-place`` pool, so its records take that name, and each other fresh record takes the name
of the nearest record that has one.

``--left`` is the ``--fresh-place`` map's log of records that left needs-ID (resolved.parquet,
map_resolved). Only that map's pool is reconciled, so the other pools still hold records the log
says left; those are dropped unless the first fresh pool has them. It repeats: the national log
(what_to_id.left_sync) names the records that left anywhere in the country.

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
from scipy.spatial import cKDTree

from what_to_id.map_points import ADMIN1
from what_to_id.map_resolved import REASON, UNKNOWN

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
    # the national grid keeps a province or territory, or none named (Unknown: at sea) near Canada
    # shortcut: a box, so unnamed records off Alaska or New England stay; a polygon if that matters
    near = df["lat"].between(41.6, 83.2) & df["lon"].between(-141.1, -52.5)
    in_canada = df["admin1"].isin([*ADMIN1, "Québec"]) | (df["admin1"].isna() & near)
    df = df[in_canada & (df["admin1"] != place) & (observed < pd.Timestamp(since))]
    df = df[df["lat"].notna() & df["lon"].notna()].drop_duplicates("id").copy()
    df["observed_on"] = observed[df.index].dt.strftime("%Y-%m-%d")
    df["ident_count"] = df["agree"].fillna(0) + df.pop("disagree").fillna(0)
    df["license_code"] = df["license_code"].str.lower()
    if "created_at" in df:
        stamp = pd.to_datetime(df["created_at"], utc=True, errors="coerce")
        df["created_at"] = stamp.dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    df["admin1"] = df["admin1"].replace("Québec", "Quebec")  # ADMIN1's spelling
    return df


def foreign_points(path: Path) -> np.ndarray:
    """lon, lat of the export's records that name a province or state outside Canada."""
    df = pd.read_parquet(path, columns=["longitude", "latitude", "place_admin1_name"]).dropna()
    return df[~df["place_admin1_name"].isin([*ADMIN1, "Québec"])].iloc[:, :2].to_numpy(dtype=float)


def nearer_canada(pool: pd.DataFrame, foreign: np.ndarray) -> np.ndarray:
    """False for a record without a province that lies nearer a ``foreign`` point than a named one:
    at sea off Washington, Saint-Pierre or Greenland, not off Canada."""

    def xyz(lonlat):  # on the unit sphere, so nearer is nearer on the ground at any latitude
        lon, lat = np.radians(lonlat).T
        return np.c_[np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)]

    keep = np.ones(len(pool), dtype=bool)
    known = pool["admin1"].isin(ADMIN1).to_numpy()
    todo = pool["admin1"].isna().to_numpy()
    if len(foreign) and known.any() and todo.any():
        at = xyz(pool[["lon", "lat"]].to_numpy(dtype=float))
        keep[todo] = (
            cKDTree(at[known]).query(at[todo])[0] <= cKDTree(xyz(foreign)).query(at[todo])[0]
        )
    return keep


def created_from_ids(ids: np.ndarray, fresh: pd.DataFrame) -> np.ndarray:
    """An upload time for each id, read between the fresh records' ids and upload times."""
    known = fresh[["id", "created_at"]].dropna().sort_values("id")
    t = pd.to_datetime(known["created_at"], utc=True, format="mixed").dt.as_unit("s")
    at = np.interp(ids, known["id"].to_numpy(), np.maximum.accumulate(t.astype("int64").to_numpy()))
    stamp = pd.to_datetime(at.astype("int64"), unit="s", utc=True)  # seconds, whatever pandas' unit
    return stamp.strftime("%Y-%m-%dT%H:%M:%SZ").to_numpy()


def nearest_admin1(pool: pd.DataFrame, fresh: pd.Series) -> pd.Series:
    """admin1 with each ``fresh`` record's missing one read off the nearest record that names a
    province or territory. An export record without one stays without: it lies off any province.

    shortcut: nearest in degrees, so a record a few hundred metres from a border can take the far
    side's name; upgrade when pool_state sync records the province iNaturalist gives.
    """
    known = pool["admin1"].isin(ADMIN1).to_numpy()
    todo = (pool["admin1"].isna() & pool["id"].isin(fresh) & pool["lat"].notna()).to_numpy()
    out = pool["admin1"].copy()
    if known.any() and todo.any():
        xy = pool[["lon", "lat"]].to_numpy(dtype=float)
        _, at = cKDTree(xy[known]).query(xy[todo])
        out[todo] = pool["admin1"].to_numpy()[known][at]
    return out


def seed(
    export: pd.DataFrame,
    fresh: list[pd.DataFrame],
    tree: dict,
    place: str | None = None,
    foreign: np.ndarray | None = None,
) -> pd.DataFrame:
    """The fresh pools, then the export rows they lack, in the fresh pools' columns; with
    ``place`` (the first fresh pool's province) and an export that has it, plus admin1."""
    if not fresh:
        raise ValueError("need at least one fresh pool: its columns and upload times are the model")
    if place and "admin1" in export:
        fresh = [fresh[0].assign(admin1=place), *(f.assign(admin1=None) for f in fresh[1:])]
    base = pd.concat(fresh, ignore_index=True).drop_duplicates("id", keep="first")
    add = export[~export["id"].isin(base["id"])].copy()
    guess = pd.Series(created_from_ids(add["id"].to_numpy(), base), index=add.index)
    add["created_at"] = add["created_at"].fillna(guess) if "created_at" in add else guess
    add["rank"] = add["taxon_id"].map(lambda t: (tree.get(str(int(t))) or [None] * 4)[3], "ignore")
    out = pd.concat([base, add.reindex(columns=base.columns)], ignore_index=True)
    out = out.astype(base.dtypes.to_dict()).sort_values("id").reset_index(drop=True)
    if "admin1" not in out:
        return out
    out = out.assign(admin1=nearest_admin1(out, base["id"]))
    return out if foreign is None else out[nearer_canada(out, foreign)].reset_index(drop=True)


def drop_left(pool: pd.DataFrame, log: Path, keep: pd.Series) -> pd.DataFrame:
    """``pool`` less the records the leavers log at ``log`` names, bar those in ``keep`` (the pool
    the log is of: back in it, back in needs-ID). A row whose reason is needs_id still needs ID and
    one whose reason is UNKNOWN may have moved province, so both stay. Without a readable log the
    pool comes back whole."""
    try:
        left = pd.read_parquet(log, columns=["id", "reason"])
    except (OSError, ValueError, KeyError) as e:
        print(f"no records dropped: cannot read the leavers log {log} ({type(e).__name__})")
        return pool
    gone = left.loc[~left["reason"].isin([REASON["needs_id"], UNKNOWN]), "id"]
    out = pool[~pool["id"].isin(gone) | pool["id"].isin(keep)].reset_index(drop=True)
    print(f"{len(pool) - len(out):,} records dropped: in the leavers log {log}")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--export", required=True, type=Path)
    ap.add_argument("--fresh", required=True, type=Path, action="append")
    ap.add_argument("--tree", type=Path, help="taxonomy.json, for the export rows' ranks")
    ap.add_argument("--fresh-place", default="British Columbia")
    ap.add_argument("--fresh-since", default="2025-01-01")
    ap.add_argument("--left", type=Path, action="append", default=[], help="a leavers log")
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args(argv)
    tree = json.loads(a.tree.read_text())["taxa"] if a.tree else {}
    rows = export_rows(a.export, place=a.fresh_place, since=a.fresh_since)
    fresh = [pd.read_parquet(p) for p in a.fresh]
    pool = seed(rows, fresh, tree, a.fresh_place, foreign_points(a.export))
    for log in a.left:
        pool = drop_left(pool, log, fresh[0]["id"])
    pool.to_parquet(a.out, index=False)
    kept = int(pool["id"].isin(rows["id"]).sum()) - sum(
        int(f["id"].isin(rows["id"]).sum()) for f in fresh
    )
    print(f"{len(pool):,} records: {len(pool) - kept:,} fresh, {kept:,} from the export")
    print(pool["admin1"].value_counts(dropna=False).head(15).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
