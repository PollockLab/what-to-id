"""Cut the national pool to a region: the rows inside an iNaturalist place's boundary.

    python -m what_to_id.pool_region --region bc --pool POOL.parquet --out POOL-bc.parquet

A region is one row of ``REGIONS``: a slug (the site folder), an iNaturalist place id and a name.
The site steps then build the region from the cut pool as they build the nation from the whole one
(``WHAT_TO_ID_PLACE_ID`` the region's place id, ``--out`` the region's folder), so another province,
or any other iNaturalist place, is one more row.

The boundary is the place's ``geometry_geojson`` from ``/v1/places/<id>``, the one the map's
``park=<place id>`` filter fetches in the browser (map_area.js), kept beside the output as
``place-<id>.json`` so a rebuild asks once. Points are tested as map_rings.js tests them: even-odd
over all rings, so holes and islands need no special case, and a point on an edge is inside on the
west and south sides of a ring and outside on the east and north.

The test sees the public coordinates the pool holds. iNaturalist assigns places from the true
ones, so an obscured record, moved at random within its 0.2 degree cell, can fall on the other side
of a border from its place, and a row with no coordinates is never inside.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from what_to_id.inat import TIMEOUT, make_session

# slug: (iNaturalist place id, name)
REGIONS = {
    "bc": (7085, "British Columbia"),
}
PLACES = "https://api.inaturalist.org/v1/places/"


def region(slug: str) -> tuple[int, str]:
    """The place id and name of a region, by slug."""
    if slug not in REGIONS:
        raise ValueError(f"unknown region {slug!r}; the regions are {', '.join(sorted(REGIONS))}")
    return REGIONS[slug]


def rings(geojson: dict) -> list[np.ndarray]:
    """The rings of a GeoJSON Polygon or MultiPolygon, each an (n, 2) array of lon, lat."""
    kind, coords = geojson.get("type"), geojson.get("coordinates") or []
    if kind == "Polygon":
        coords = [coords]
    elif kind != "MultiPolygon":
        raise ValueError(f"a boundary must be a Polygon or MultiPolygon, not {kind!r}")
    return [np.asarray(r, dtype=float)[:, :2] for poly in coords for r in poly if len(r) >= 3]


def boundary(place_id: int, cache: Path | None = None, session=None) -> list[np.ndarray]:
    """The rings of an iNaturalist place, read from ``cache`` when it holds them."""
    f = cache / f"place-{place_id}.json" if cache else None
    if f and f.exists():
        return rings(json.loads(f.read_text()))
    r = (session or make_session()).get(f"{PLACES}{place_id}", timeout=TIMEOUT)
    r.raise_for_status()
    geo = ((r.json().get("results") or [{}])[0]).get("geometry_geojson")
    out = rings(geo or {})
    if not out:
        raise ValueError(f"iNaturalist place {place_id} has no boundary")
    if f:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(geo))
    return out


def inside(rings: list[np.ndarray], lon, lat) -> np.ndarray:
    """Whether each point is inside the rings, by the even-odd rule. A NaN point is outside."""
    lon, lat = np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)
    out = np.zeros(lon.shape, dtype=bool)
    if not rings:
        return out
    pts = np.concatenate(rings)
    (w, s), (e, n) = pts.min(axis=0), pts.max(axis=0)
    box = np.flatnonzero((lon >= w) & (lon <= e) & (lat >= s) & (lat <= n))
    # points sorted by latitude, so an edge meets only the slice between its two ends
    box = box[np.argsort(lat[box], kind="stable")]
    x, y = lon[box], lat[box]
    c = np.zeros(x.shape, dtype=bool)
    for r in rings:
        for (xa, ya), (xb, yb) in zip(r, np.roll(r, -1, axis=0), strict=True):
            lo, hi = np.searchsorted(y, (min(ya, yb), max(ya, yb)))
            c[lo:hi] ^= x[lo:hi] < xa + (y[lo:hi] - ya) * (xb - xa) / (yb - ya)
    out[box] = c
    return out


def cut(pool: Path, slug: str, out: Path, session=None) -> int:
    """Write the rows of ``pool`` inside the region to ``out``, with the pool's schema."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    place_id, _ = region(slug)
    table = pq.read_table(pool)
    keep = inside(
        boundary(place_id, out.parent, session),
        table["lon"].to_numpy(zero_copy_only=False),
        table["lat"].to_numpy(zero_copy_only=False),
    )
    tmp = out.with_name(out.name + ".tmp")
    pq.write_table(table.filter(pa.array(keep)), tmp)
    tmp.replace(out)
    return int(keep.sum())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Cut a pool parquet to a region's iNaturalist place.")
    ap.add_argument("--region", required=True, help="a slug of REGIONS, e.g. bc")
    ap.add_argument("--pool", type=Path, help="the national pool parquet")
    ap.add_argument("--out", type=Path, help="the region's pool parquet")
    a = ap.parse_args(argv)
    try:
        place_id, name = region(a.region)
    except ValueError as e:
        ap.error(str(e))
    if not (a.pool and a.out):  # the region's place id alone, for WHAT_TO_ID_PLACE_ID
        print(place_id)
        return 0
    n = cut(a.pool, a.region, a.out)
    print(f"pool_region: {n:,} records in {name} (place {place_id}) -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
