import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from what_to_id.map_parks import encode_rings, parks_blob, parks_version, read_parks
from what_to_id.page_map import _ASSETS

_SCRIPT = Path(__file__).parents[1] / "scripts" / "bc_park_places.py"


def _script():
    spec = importlib.util.spec_from_file_location("bc_park_places", _SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_encode_rings_codes_as_the_page_does():
    rings = [[-123.12345, 49.2, -123, 49.30005, -122.9, 49.2], [0, 0, 0.0001, 0, 0, -0.0001]]
    js = (
        "var document={};"
        + (_ASSETS / "identify_links.js").read_text()
        + (_ASSETS / "map_rings.js").read_text() + (_ASSETS / "map_area.js").read_text()
        + f"console.log(JSON.stringify([MapArea.encode({json.dumps(rings)}),"
        + f"MapArea.decode({json.dumps(encode_rings(rings))})]));"
    )  # fmt: skip
    code, back = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True,
                                           check=True).stdout)  # fmt: skip
    assert encode_rings(rings) == code
    assert back[0] == [-123.1234, 49.2, -123, 49.3001, -122.9, 49.2]


def test_park_list_holds_every_bc_area_once():
    doc = read_parks()
    assert doc["kinds"] == ["Park", "Ecological reserve", "Protected area", "Recreation area",
                            "Conservancy", "National park"]  # fmt: skip
    rows = doc["parks"]
    kind = {r[1]: doc["kinds"][r[2]] for r in rows}
    assert kind["Strathcona Park"] == "Park"
    assert kind["Tacheeda Lakes Ecological Reserve"] == "Ecological reserve"
    assert kind["Yoho National Park"] == "National park"
    keys = [r[0] for r in rows]
    assert len(keys) == len(set(keys))
    assert all(re.fullmatch(r"\d{4}(-\d+)?|NP[A-Z]+", k) for k in keys)
    # a park in several sites has a row for each site and one for the whole park
    sites = {k.split("-")[0] for k in keys if "-" in k}
    assert sites and sites <= set(keys)
    for key, name, kind, place, bbox, rings, alt in rows:
        assert name and name == name.strip() and 0 <= kind < len(doc["kinds"])
        assert isinstance(place, int) and place >= 0 and isinstance(alt, str)
        w, s, e, n = bbox
        assert -140 < w < e < -114 and 48 < s < n < 60.1, key
        # a matched park takes its boundary from iNaturalist; the rest carry their own
        assert (rings == "") == bool(place), key
        assert place or re.fullmatch(r"[A-Za-z0-9_\-]+(\.[A-Za-z0-9_\-]+)*", rings), key
    # a matched place stands for one area only
    places = [r[3] for r in rows if r[3]]
    assert len(places) == len(set(places))
    assert len(parks_version(parks_blob())) == 12


def test_names_come_out_readable():
    m = _script()
    assert m.display("STRATHCONA PARK") == "Strathcona Park"
    assert m.display("BABINE MOUNTAINS PARK") == "Babine Mountains Park"
    assert (m.display("TAHSISH-KWOIS PARK [A.K.A. TAHSISH RIVER]")
            == "Tahsish-Kwois Park (a.k.a. Tahsish River)")  # fmt: skip
    # the catalogue cuts names at 50 characters
    assert m.display("SOMETHING VERY LONG AND WINDING CREEK PROVINCIAL PA") == (
        "Something Very Long and Winding Creek Provincial Park"
    )
    assert m.display("A NAME LONG ENOUGH THAT THE CATALOGUE CUTS IT [A.K.A") == (
        "A Name Long Enough That the Catalogue Cuts It"
    )


def test_names_match_across_forms_and_designations():
    m = _script()
    assert m.core("Strathcona Provincial Park") == m.core("STRATHCONA PARK") == "strathcona"
    assert "TAHSISH RIVER" in m.forms("TAHSISH-KWOIS PARK [A.K.A. TAHSISH RIVER]")
    assert m.forms("A / B PARK") == ["A / B PARK", "A", "B PARK"]
    assert m.name_score("CAPE SCOTT PARK", "Cape Scott Provincial Park") == 1.0
    assert m.name_score("CAPE SCOTT PARK", "Cape Sutil") < m.MIN_NAME
    # a park and a protected area often share a name, and are different areas
    assert m.kind_ok("PROVINCIAL PARK", "Cape Scott Provincial Park")
    assert not m.kind_ok("PROVINCIAL PARK", "Cape Scott Protected Area")
    assert m.kind_ok("RECREATION AREA", "Strathcona-Westmin Provincial Park")
    assert m.kind_ok("ECOLOGICAL RESERVE", "Ten Mile Point")


def test_national_parks_match_by_name_and_designation():
    m = _script()
    assert m.core("Yoho National Park") == m.core("YOHO NATIONAL PARK") == "yoho"
    assert m.name_score("PACIFIC RIM NATIONAL PARK RESERVE", "Pacific Rim National Park") == 1.0
    assert m.kind("Gwaii Haanas National Park Reserve") == "national park"
    # a reserve matches a place named either way; a provincial park or a plain park is another area
    assert m.kind_ok("NATIONAL PARK RESERVE", "Pacific Rim National Park")
    assert m.kind_ok("NATIONAL PARK", "Yoho")
    assert not m.kind_ok("NATIONAL PARK", "Yoho Provincial Park")
    assert not m.kind_ok("PROVINCIAL PARK", "Yoho National Park")


def test_a_place_matches_by_geometry_only_when_it_covers_the_area_both_ways():
    m = _script()
    assert m.two_way(0.95, 0.95, 1.0, 1.0)
    # each covers 90% of the other
    assert m.two_way(0.82, 0.9, 1.0, 1.0)
    # one part of the area, or a place much larger than it
    assert not m.two_way(0.5, 0.5, 1.0, 0.5)
    assert not m.two_way(0.5, 1.0, 1.0, 2.0)


def test_national_list_is_bc_rows_plus_the_rest_of_canada():
    bc, ca = read_parks(), read_parks(parks_blob(False))
    assert ca["kinds"][: len(bc["kinds"])] == bc["kinds"]
    rows = {r[0]: r for r in ca["parks"]}
    assert len(rows) == len(ca["parks"])
    # a BC park keeps its key, name and iNaturalist place on the national page
    assert all(rows[r[0]] == r for r in bc["parks"])
    rest = [r for r in ca["parks"] if r[0].startswith("ca")]
    assert len(rest) + len(bc["parks"]) == len(ca["parks"])
    for key, name, kind, place, bbox, rings, alt in rest:
        # no "-" (a site of a park) and not a number the page would pad to an ORCS key
        assert re.fullmatch(r"ca\d+", key) and name and isinstance(alt, str)
        assert re.search(r", [A-Z]", ca["kinds"][kind]), key
        w, s, e, n = bbox
        assert -141.1 < w <= e < -47 and 41 < s <= n < 90, key
        assert place == 0 and re.fullmatch(r"[A-Za-z0-9_\-]+(\.[A-Za-z0-9_\-]+)*", rings), key
    kind = {r[1]: ca["kinds"][r[2]] for r in rest}
    assert kind["Banff National Park"] == "National Park, AB"
    assert kind["Wood Buffalo National Park"] == "National Park, AB/NT"
    assert kind["Fundy National Park"] == "National Park, NB"
    # one name in two provinces apart is two parks
    assert sum(r[1] == "Long Lake Provincial Park" for r in rest) == 2


def test_cpcad_rows_kept_are_public_parks_and_reserves(monkeypatch):
    monkeypatch.syspath_prepend(str(_SCRIPT.parent))
    import ca_parks as m

    assert m.kept(1, 2, 9, "Provincial Park", "Algonquin Provincial Park")
    assert m.kept(1, 1, 1, "National Park", "Banff National Park Of Canada")
    assert m.kept(1, 2, 11, "Ecological Reserve", "Rivière-Rouge Ecological Reserve")
    assert not m.kept(1, 2, m.BC, "Provincial Park", "Strathcona Park")  # BC has its own list
    assert not m.kept(2, 2, 9, "Provincial Park", "An area that is not a protected area")
    assert not m.kept(1, 8, 9, "Nature Reserve", "A land trust's parcel")
    assert not m.kept(1, 2, 11, "Biological Refuge", "Refuge biologique 04151R003")
    assert not m.kept(1, 2, 4, "Protected Natural Area", "12345")
    assert m.clean(" Banff National Park  Of Canada") == "Banff National Park"
