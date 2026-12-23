"""Build the national park list: BC's rows as they are, then the rest of Canada from CPCAD.

Usage: uv run --with geopandas --with pyogrio python scripts/ca_parks.py \
    --gdb ProtectedConservedArea_2025.gdb --index src/what_to_id/map_assets/ca_parks.json.gz

The source is the Canadian Protected and Conserved Areas Database (Environment and Climate Change
Canada, Open Government Licence - Canada), ProtectedConservedArea_2025.zip from
https://data-donnees.az.ec.gc.ca/data/species/protectrestore/canadian-protected-conserved-areas-database/Databases
(sha256 39ad7a58aec50b3e216c5d6958968fac286095cff5229dfdf331b3a1f9befaee). The file's name
carries its year and the old one is replaced, so the built list is committed, not built in CI.

BC's rows are map_assets/bc_parks.json.gz unchanged (scripts/bc_park_places.py), so a BC park
keeps its key, name and iNaturalist place on the national page. A CPCAD row outside BC is kept when
it is a protected area (PA_OECM_DF 1), no private body governs it (GOV_TYPE is not an individual,
a non-profit or a for-profit), its type says park, reserve, wilderness, sanctuary or a
conservation, natural, protected, wildlife or recreation area (KEEP), and its name has a letter.
That leaves out Quebec's and Nova Scotia's forest and wildlife habitat parcels (about 5,900),
land-trust parcels, areas other than protected areas and proposed ones.

Rows of one name and type are one park. Its key is "ca" and its lowest ZONE_ID, its kind the
type and the province, its other name the French one. No row is matched to an iNaturalist place:
each carries its boundary, in at most --max-corners corners and no finer than --min-tol degrees.

The boundary keeps every part of the park of MIN_PART (under a hectare) or more, and the largest
parts that together hold SHARE of its area, so a park of many islands drops only its islets. The
parts are one union, simplified so that no ring crosses itself or another, then snapped to the
page's grid; each ring adds PER_RING corners to the park's allowance. A park whose simplified area
is off its source area by more than AREA_TOL is simplified less until it is within it. A park's box
is its kept rings' box. check() fails the build when a boundary's area, box or rings are wrong, or
a part of MIN_PART or more is gone: each such part has a point in tests/ca_parks_areas.json, beside
the park's source area, that the boundary must hold. The parts with no such point are counted in
DROPPED. tests/test_ca_parks.py runs check() on the committed list against that file, which this
script writes.

CPCAD holds only the protected zones of a park in PARTIAL: its name says so in place of the whole
park's (map_area.js has the French).
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
from pathlib import Path

import numpy as np
from bc_park_places import fold

from what_to_id.map_parks import _B64, Q, encode_rings, read_parks

LAYER = "ProtectedConservedArea_2025"
BC = 2
PRIVATE = (7, 8, 9)  # individual landowners, non-profit and for-profit organizations
KEEP = re.compile(
    r"\bparks?\b|\breserves?\b|wilderness|sanctuary|"
    r"\b(conservation|natural|protected|wildlife|wildlife management|recreation) area\b",
    re.I,
)
LOC = {1: "AB", 3: "MB", 4: "NB", 5: "NL", 6: "NT", 7: "NS", 8: "NU", 9: "ON", 10: "PE", 11: "QC",
       12: "SK", 13: "YT", 14: "Arctic", 15: "Atlantic", 16: "Pacific", 17: "Arctic",
       18: "Atlantic", 19: "Pacific", 20: "Arctic", 21: "Arctic/Atlantic"}  # fmt: skip
SHARE = 0.99  # of a park's area, held by the largest parts: its boundary keeps those
MIN_PART = 1e-6  # square degrees, under a hectare: and every part this large
AREA_TOL = 0.05  # a boundary's area is within this share of its source area
PER_RING = 6  # corners more a ring, over --max-corners
# Algonquin: its recreation-utilization zone, two thirds of the park, is logged and not in CPCAD
PARTIAL = {"ca350036900"}
PART = " (protected zones only)"
# parts of MIN_PART or more (1 to 2.3 ha each) that the grid leaves no point of, by park
DROPPED = {"ca715900000": 1, "ca350036900": 1, "ca350008900": 1, "ca350010600": 1, "ca350040600": 1,
           "ca350015900": 1}  # fmt: skip
AREAS = Path(__file__).parents[1] / "tests" / "ca_parks_areas.json"
SOURCE = (
    "; outside BC, the Canadian Protected and Conserved Areas Database 2025, Environment and "
    "Climate Change Canada, Open Government Licence - Canada"
)


def kept(pa: int, gov: int, loc: int, type_: str, name: str) -> bool:
    """Whether a CPCAD row is a park of the list."""
    return (
        pa == 1
        and loc != BC
        and gov not in PRIVATE
        and bool(KEEP.search(type_ or ""))
        and bool(re.search(r"[^\W\d_]", name or ""))
    )


def clean(name: str) -> str:
    """The name without "of Canada": Banff National Park, Parc national Forillon."""
    return re.sub(r" (of|du) canada\b", "", re.sub(r"\s+", " ", name.strip()), flags=re.I)


def main_parts(geom):
    """The polygons of geom of MIN_PART or more, and the largest that together hold SHARE of its
    area: the people's small corner of a park stays, a lake's thousandth islet does not."""
    import shapely

    parts = sorted(
        (p for p in shapely.get_parts(geom) if p.geom_type == "Polygon"), key=lambda p: -p.area
    )
    need, got, keep = SHARE * sum(p.area for p in parts), 0.0, []
    for p in parts:
        if got < need or p.area >= MIN_PART:
            keep.append(p)
        got += p.area
    return shapely.multipolygons(keep)


def ring_list(geom, tol: float) -> list[list[float]]:
    """geom's rings on the page's grid, simplified by tol degrees with no ring crossing itself or
    another; outer rings run counter-clockwise and holes clockwise, so signed areas add up."""
    import shapely
    from shapely.geometry.polygon import orient

    g = shapely.simplify(geom, tol, preserve_topology=True) if tol else geom
    g = shapely.set_precision(g, 1e-4)  # snaps to the grid and unions what the snap made overlap
    out = []
    for poly in shapely.get_parts(g):
        if poly.geom_type != "Polygon" or poly.is_empty:
            continue
        poly = orient(poly, 1.0)
        for ring in [poly.exterior, *poly.interiors]:
            out.append([round(c, 4) for xy in ring.coords[:-1] for c in xy])
    return out


def corners(rings: list[list[float]]) -> int:
    return sum(len(r) for r in rings) // 2


def decode_rings(code: str) -> list[list[float]]:
    """encode_rings undone."""
    out = []
    for part in code.split("."):
        r, prev, v, shift = [], [0, 0], 0, 0
        for ch in part:
            b = _B64.index(ch)
            v |= (b & 31) << shift
            shift += 5
            if not b & 32:
                prev[len(r) % 2] += (v >> 1) ^ -(v & 1)
                r.append(prev[len(r) % 2] / Q)
                v = shift = 0
        out.append(r)
    return out


def _grid(r: list[float]) -> np.ndarray:
    return np.rint(np.array(r).reshape(-1, 2) * Q).astype(np.int64)


def off(rings: list[list[float]], source: float) -> bool:
    """Whether the rings' area (signed areas summed, in square degrees) is further from the
    source area than AREA_TOL of it plus half a grid step along the boundary."""
    got = slack = 0.0
    for r in rings:
        p = _grid(r) / Q
        q = np.roll(p, -1, axis=0)
        got += float(p[:, 0] @ q[:, 1] - p[:, 1] @ q[:, 0]) / 2
        slack += float(np.hypot(*(q - p).T).sum()) / Q / 2
    return abs(got - source) > AREA_TOL * source + slack


def crossed(rings: list[list[float]]) -> bool:
    """Whether two edges of the rings cross (a shared corner or a touch is not a crossing)."""
    a = np.concatenate([_grid(r) for r in rings])
    b = np.concatenate([np.roll(_grid(r), -1, axis=0) for r in rings])
    d = b - a

    def side(i, pts):  # of each point from each edge of i: the sign of the cross product
        v = pts[None, :, :] - a[i, None, :]
        return np.sign(d[i, None, 0] * v[:, :, 1] - d[i, None, 1] * v[:, :, 0])

    for lo in range(0, len(a), 256):
        i = slice(lo, lo + 256)
        split = side(i, a) * side(i, b) < 0  # edge j's ends lie on both sides of edge i
        j = np.nonzero(split.any(axis=0))[0]
        if len(j) and (split[:, j] & (side(j, a[i]) * side(j, b[i]) < 0).T).any():
            return True
    return False


def box(rings: list[list[float]]) -> list[float]:
    p = np.concatenate([_grid(r) for r in rings])
    return [float(v) / Q for v in (*p.min(axis=0), *p.max(axis=0))]


def holds(rings: list[list[float]], x, y) -> np.ndarray:
    """Whether the rings hold each point (even-odd, as the page tests)."""
    p = [np.array(r).reshape(-1, 2) for r in rings]
    q = np.concatenate([np.roll(r, -1, axis=0) for r in p])
    p = np.concatenate(p)
    x, y = np.atleast_1d(x)[:, None], np.atleast_1d(y)[:, None]
    with np.errstate(divide="ignore", invalid="ignore"):  # a level edge cuts no line
        at = p[:, 0] + (y - p[:, 1]) * (q[:, 0] - p[:, 0]) / (q[:, 1] - p[:, 1])
    return (((p[:, 1] > y) != (q[:, 1] > y)) & (at > x)).sum(axis=1) % 2 == 1


def witnesses(geom, rings: list[list[float]]) -> tuple[list[float], int]:
    """A grid point inside both the source part and the rings, for each part of geom of MIN_PART
    or more, as one flat list; and how many such parts have none."""
    import shapely

    built = shapely.Polygon()
    for r in rings:  # even-odd: a hole takes its ring out
        built = built.symmetric_difference(shapely.Polygon(np.array(r).reshape(-1, 2)))
    out, none = [], 0
    for part in shapely.get_parts(geom):
        if part.geom_type != "Polygon" or part.area < MIN_PART:
            continue
        both = shapely.get_parts(built.intersection(part))
        both = [q for q in both if q.geom_type == "Polygon" and q.area]
        for q in sorted(both, key=lambda q: -q.area)[:3]:
            tries = [q.representative_point(), shapely.maximum_inscribed_circle(q)]
            hit = [
                (x, y)
                for x, y in ((round(t.coords[0][0], 4), round(t.coords[0][1], 4)) for t in tries)
                if shapely.contains_xy(part, x, y) and holds(rings, x, y)
            ]
            if hit:
                out += hit[0]
                break
        else:
            none += 1
    return out, none


def check(doc: dict, areas: dict[str, list]) -> list[str]:
    """What is wrong with the list's CPCAD boundaries, a line a fault: an area off its source
    area, a part of MIN_PART or more gone (areas holds [source area, its parts' points as
    encode_rings writes them] by key), a box that is not its rings' box, or rings that cross."""
    faults = []
    for key, name, _, _, bbox, code, _ in doc["parks"]:
        if not key.startswith("ca"):
            continue
        rings = decode_rings(code)
        if key not in areas or off(rings, areas[key][0]):
            faults.append(f"{key} {name}: area is not within {AREA_TOL:.0%} of its source area")
        elif not holds(rings, *(decode_rings(areas[key][1])[0][i::2] for i in (0, 1))).all():
            faults.append(f"{key} {name}: a part of a hectare or more is gone")
        if bbox != box(rings):
            faults.append(f"{key} {name}: box {bbox} is not its rings' box {box(rings)}")
        if crossed(rings):
            faults.append(f"{key} {name}: rings cross")
    return faults


def shape_rings(geom, max_corners: int, min_tol: float) -> list[list[float]]:
    """The park's boundary: its main parts, simplified the least that fits max_corners and
    PER_RING more a ring (islands and lakes each cost corners, however far it is simplified), and
    less than that while its area is off."""
    main = main_parts(geom)
    budget = max_corners + PER_RING * len(ring_list(main, 0))
    tol, hi = min_tol, 1.0
    if corners(ring_list(main, tol)) > budget:
        for _ in range(30):
            mid = (tol * hi) ** 0.5
            tol, hi = (tol, mid) if corners(ring_list(main, mid)) <= budget else (mid, hi)
        tol = hi
    rings = ring_list(main, tol)
    while tol > 1e-5 and (not rings or off(rings, geom.area)):
        tol /= 2
        rings = ring_list(main, tol)
    return rings if rings and not off(rings, geom.area) else ring_list(main, 0)


def rows(gdb: Path, max_corners: int, min_tol: float) -> tuple[list[str], list[list], dict, list]:
    """The CPCAD parks as (kinds, rows, source areas and part points by key, faults); a row's kind
    indexes kinds, and a fault is a park whose parts without a point are not DROPPED's count."""
    import geopandas as gpd
    from shapely import make_valid

    a = gpd.read_file(gdb, layer=LAYER)
    a = a[[kept(*r) for r in zip(a.PA_OECM_DF, a.GOV_TYPE, a.LOC, a.TYPE_E, a.NAME_E, strict=True)]]
    a = a.to_crs(4326)
    a["geometry"] = [make_valid(g) for g in a.geometry]
    kinds: list[str] = []
    out, areas, faults = [], {}, []
    for (name, type_), both in a.groupby(["NAME_E", "TYPE_E"]):
        # a park across a border is one row; parks of one name in provinces apart are a row each
        parts = [(p, p.geometry.union_all()) for _, p in both.groupby("LOC")]
        if all(q.distance(parts[0][1]) < 0.01 for _, q in parts[1:]):
            parts = [(both, both.geometry.union_all())]
        for g, geom in parts:
            kind = f"{type_}, {'/'.join(sorted({LOC[x] for x in g.LOC}))}"
            if kind not in kinds:
                kinds.append(kind)
            rings = shape_rings(geom, max_corners, min_tol)
            if not rings:  # too small for the page's grid
                continue
            key, label, alt = (
                f"ca{int(g.ZONE_ID.min())}",
                clean(name),
                clean(g.NAME_F.iloc[0] or ""),
            )
            if key in PARTIAL:
                label = re.sub(r" \([^)]* Class\)$", "", label) + PART
            points, none = witnesses(geom, rings)
            if none != DROPPED.get(key, 0):
                faults.append(f"{key} {label}: {none} parts of a hectare or more are gone")
            areas[key] = [float(f"{geom.area:.6g}"), encode_rings([points])]
            out.append([key, label, kinds.index(kind), 0, box(rings), encode_rings(rings),
                        alt if fold(alt) != fold(label) else ""])  # fmt: skip
    return kinds, out, areas, faults


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--gdb", required=True, type=Path, help="the unzipped CPCAD geodatabase")
    ap.add_argument("--index", required=True, type=Path, help="the national park list to write")
    ap.add_argument("--max-corners", type=int, default=400, help="per park")
    ap.add_argument("--min-tol", type=float, default=0.0005, help="least simplification, degrees")
    a = ap.parse_args(argv)
    doc = read_parks()
    kinds, new, areas, faults = rows(a.gdb, a.max_corners, a.min_tol)
    for r in new:
        r[2] += len(doc["kinds"])
    doc["source"] += SOURCE
    doc["kinds"] += kinds
    doc["parks"] = sorted(doc["parks"] + new, key=lambda r: (fold(r[1]), r[0]))
    faults += check(doc, areas)
    if faults:
        raise SystemExit("\n".join(faults))
    AREAS.write_text(json.dumps(areas, separators=(",", ":"), sort_keys=True) + "\n")
    raw = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode()
    a.index.write_bytes(gzip.compress(raw, compresslevel=9, mtime=0))
    print(f"index: {len(new)} CPCAD rows, {len(doc['parks'])} in all, {len(raw):,} bytes, "
          f"{a.index.stat().st_size:,} gzipped")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
