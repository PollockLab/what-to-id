"""A region is a row; its pool is the national pool's rows inside the place's boundary."""

import json

import numpy as np
import pandas as pd
import pytest

from what_to_id import pool_region
from what_to_id.pool_region import boundary, cut, inside, main, region, rings

from .conftest import make_pool

SQUARE = [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]
HOLE = [[4, 4], [6, 4], [6, 6], [4, 6], [4, 4]]
ISLAND = [[20, 0], [22, 0], [22, 2], [20, 2], [20, 0]]
# a mainland with a lake, and an island
PLACE = {"type": "MultiPolygon", "coordinates": [[SQUARE, HOLE], [ISLAND]]}


class _Session:
    def __init__(self, geo):
        self.geo, self.urls = geo, []

    def get(self, url, timeout=None):
        self.urls.append(url)
        return self

    def raise_for_status(self):
        pass

    def json(self):
        return {"results": [{"id": 1, "name": "Somewhere", "geometry_geojson": self.geo}]}


def _inside(geo, *points):
    lon, lat = zip(*points, strict=True)
    return inside(rings(geo), lon, lat).tolist()


def test_holes_and_islands_follow_the_even_odd_rule():
    got = _inside(PLACE, (1, 1), (5, 5), (21, 1), (15, 1), (-1, 5), (5, 11))
    assert got == [True, False, True, False, False, False]


def test_a_point_on_an_edge_is_inside_on_the_west_and_south_sides_only():
    # the rule map_rings.js uses, so the map's filter and the build agree on the same points
    square = {"type": "Polygon", "coordinates": [SQUARE]}
    assert _inside(square, (0, 5), (5, 0), (0, 0)) == [True, True, True]
    assert _inside(square, (10, 5), (5, 10), (10, 10), (0, 10), (10, 0)) == [False] * 5
    # the lake's west and south shores are lake, its east and north shores are land
    assert _inside(PLACE, (4, 5), (5, 4), (6, 5), (5, 6)) == [False, False, True, True]


def test_a_place_split_at_the_antimeridian_keeps_both_sides():
    east = [[179, 0], [180, 0], [180, 1], [179, 1], [179, 0]]
    west = [[-180, 0], [-179, 0], [-179, 1], [-180, 1], [-180, 0]]
    geo = {"type": "MultiPolygon", "coordinates": [[east], [west]]}
    got = _inside(geo, (179.5, 0.5), (-179.5, 0.5), (0, 0.5), (-180, 0.5))
    assert got == [True, True, False, True]


def test_no_coordinates_and_no_points_are_outside():
    r = rings(PLACE)
    assert inside(r, [np.nan, 1], [1, np.nan]).tolist() == [False, False]
    assert inside(r, [], []).tolist() == []
    assert inside([], [1], [1]).tolist() == [False]


def test_rings_refuses_what_is_not_a_polygon():
    with pytest.raises(ValueError, match="Polygon or MultiPolygon, not 'Point'"):
        rings({"type": "Point", "coordinates": [0, 0]})


def test_unknown_slug_names_the_regions():
    assert region("bc") == (7085, "British Columbia")
    with pytest.raises(ValueError, match="unknown region 'atlantis'; the regions are bc"):
        region("atlantis")
    with pytest.raises(SystemExit):
        main(["--region", "atlantis"])


def test_boundary_is_fetched_once_and_kept(tmp_path):
    s = _Session(PLACE)
    first = boundary(1, tmp_path, s)
    again = boundary(1, tmp_path, _Session(None))  # would fail if asked
    assert s.urls == ["https://api.inaturalist.org/v1/places/1"]
    assert json.loads((tmp_path / "place-1.json").read_text()) == PLACE
    assert [a.tolist() for a in again] == [a.tolist() for a in first]


def test_a_place_with_no_boundary_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="Polygon or MultiPolygon"):
        boundary(1, tmp_path, _Session(None))
    with pytest.raises(ValueError, match="place 1 has no boundary"):
        boundary(1, tmp_path, _Session({"type": "MultiPolygon", "coordinates": []}))
    assert not list(tmp_path.iterdir())


def test_cut_keeps_the_rows_inside_and_the_schema(tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(pool_region.REGIONS, "lake", (1, "Lakeland"))
    pool = make_pool(6)
    pool["lon"] = [1.0, 5.0, 21.0, 15.0, 9.0, np.nan]
    pool["lat"] = [1.0, 5.0, 1.0, 1.0, 9.0, 1.0]
    (tmp_path / "place-1.json").write_text(json.dumps(PLACE))
    out = tmp_path / "pool-lake.parquet"
    pool.to_parquet(src := tmp_path / "pool.parquet")
    assert main(["--region", "lake", "--pool", str(src), "--out", str(out)]) == 0
    got = pd.read_parquet(out)
    assert got.id.tolist() == [1000, 1002, 1004]
    assert got.dtypes.to_dict() == pool.dtypes.to_dict()
    assert "3 records in Lakeland (place 1)" in capsys.readouterr().out


def test_an_empty_region_writes_an_empty_pool(tmp_path, monkeypatch):
    monkeypatch.setitem(pool_region.REGIONS, "lake", (1, "Lakeland"))
    make_pool(5).to_parquet(tmp_path / "pool.parquet")  # all near Vancouver
    (tmp_path / "place-1.json").write_text(json.dumps(PLACE))
    out = tmp_path / "pool-lake.parquet"
    assert cut(tmp_path / "pool.parquet", "lake", out) == 0
    assert list(pd.read_parquet(out).columns) == list(make_pool(5).columns)


def test_region_alone_prints_its_place_id(capsys):
    assert main(["--region", "bc"]) == 0
    assert capsys.readouterr().out == "7085\n"
