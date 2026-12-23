"""The national park list's boundaries (scripts/ca_parks.py) and how the picker names and finds
its parks: the committed list passes the script's own check, and the search of map_area.js."""

import json
from pathlib import Path

import pytest

from what_to_id.map_parks import encode_rings, parks_blob, read_parks

from .test_map_picker import NODE, _row, node

AREAS = Path(__file__).parent / "ca_parks_areas.json"
SQUARE = [0.0, 0.0, 1.0, 0.0, 1.0, 1.0, 0.0, 1.0]


@pytest.fixture
def m(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    import ca_parks

    return ca_parks


def test_committed_boundaries_hold_their_source_area_fill_their_box_and_do_not_cross(m):
    doc, areas = read_parks(parks_blob(False)), json.loads(AREAS.read_text())
    assert sorted(areas) == sorted(r[0] for r in doc["parks"] if r[0].startswith("ca"))
    assert m.check(doc, areas) == []


def test_check_names_an_area_off_a_wrong_box_and_crossing_rings(m):
    bowtie = [0.0, 0.0, 1.0, 1.0, 1.0, 0.0, 0.0, 1.0]

    def faults(rings, bbox, area, points=(0.5, 0.5)):
        row = ["ca1", "A", 0, 0, bbox, encode_rings(rings), ""]
        areas = {"ca1": [area, encode_rings([list(points)])]}
        return [f.split(": ")[1][:9] for f in m.check({"parks": [row]}, areas)]

    assert m.decode_rings(encode_rings([SQUARE, bowtie])) == [SQUARE, bowtie]
    assert faults([SQUARE], [0.0, 0.0, 1.0, 1.0], 1.0) == []
    assert faults([SQUARE], [0.0, 0.0, 1.0, 1.0], 1.04) == []
    assert faults([SQUARE], [0.0, 0.0, 1.0, 1.0], 1.2) == ["area is n"]
    assert faults([SQUARE], [0.0, 0.0, 2.0, 1.0], 1.0) == ["box [0.0,"]
    assert faults([bowtie], [0.0, 0.0, 1.0, 1.0], 0.0, ()) == ["rings cro"]
    # a part's point outside the rings is a part gone, however small beside the park
    assert faults([SQUARE], [0.0, 0.0, 1.0, 1.0], 1.0, (0.5, 0.5, 1.001, 0.5)) == ["a part of"]
    # a hole inside its ring and a second ring that only touches the first do not cross
    hole = [0.2, 0.2, 0.2, 0.8, 0.8, 0.8, 0.8, 0.2]
    assert not m.crossed([SQUARE, hole, [1.0, 0.0, 2.0, 0.0, 2.0, 1.0, 1.0, 1.0]])
    assert m.crossed([SQUARE, [0.5, 0.5, 1.5, 0.5, 1.5, 1.5, 0.5, 1.5]])
    assert m.off([SQUARE], 1.0) is False and m.off([SQUARE, hole], 1.0) is True


def test_every_part_of_a_hectare_or_more_has_a_point_but_the_listed_few(m):
    doc, areas = read_parks(parks_blob(False)), json.loads(AREAS.read_text())
    # 12,135 such parts in CPCAD 2025; DROPPED counts those with no point
    points = sum(len(m.decode_rings(code)[0]) // 2 for _, code in areas.values())
    assert points + sum(m.DROPPED.values()) == 12135 and set(m.DROPPED) <= set(areas)
    # a boundary without the smallest island that holds a part's point fails, far under 5% as it is
    row = next(r for r in doc["parks"] if r[1] == "Thousand Islands National Park")
    at = m.decode_rings(areas[row[0]][1])[0]
    rings = sorted(m.decode_rings(row[5]), key=len)
    gone = next(r for r in rings if m.holds([r], at[::2], at[1::2]).any())
    rings.remove(gone)
    cut = [*row[:4], m.box(rings), encode_rings(rings), row[6]]
    assert [f.split(": ")[1] for f in m.check({"parks": [cut]}, areas)] == [
        "a part of a hectare or more is gone"
    ]


# a place well inside each park as the province draws it, not taken from CPCAD: Algonquin's
# centre is in the logged zone the database leaves out
INSIDE = {"ca350036900": (-78.4, 45.8)}


def test_a_park_the_source_holds_part_of_says_so_in_its_name(m):
    rows = {r[0]: r for r in read_parks(parks_blob(False))["parks"]}
    assert set(INSIDE) == m.PARTIAL
    for key, at in INSIDE.items():
        assert not m.holds(m.decode_rings(rows[key][5]), *at)
        assert rows[key][1] == "Algonquin Provincial Park (protected zones only)"
    assert [r[0] for r in rows.values() if r[1].endswith(m.PART)] == sorted(INSIDE)


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_a_part_park_is_named_in_french_for_a_french_reader():
    rows = [_row("ca350036900", "Algonquin Provincial Park (protected zones only)")]
    got = node(
        "var en=MapArea.entry(R[0],['Provincial Park, ON'],true).name;globalThis.I18N={lang:'fr'};"
        "var p=MapArea.entry(R[0],['Provincial Park, ON'],true);"
        "return [en,p.name,!!MapArea.match(p,'zones protegees'),MapArea.entry(R[0],K).name];",
        rows,
    )
    assert got == [
        rows[0][1],
        "Algonquin Provincial Park (zones protégées seulement)",
        True,
        rows[0][1],
    ]


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_a_park_outside_bc_is_tagged_with_its_province_and_found_by_its_french_name():
    rows = [
        _row("ca240000134", "Mont-Tremblant National Park", alt="Parc national du Mont-Tremblant")
    ]
    got = node(
        'var p=MapArea.entry(R[0],["Quebec\'s national park, QC"],true);'
        "return [p.tag,p.kind,!!MapArea.match(p,'parc national du mont')];",
        rows,
    )
    assert got == ["QC", "Quebec's national park, QC", True]


def test_names_drop_of_canada_wherever_it_stands(m):
    assert m.clean("Parc national du Canada Forillon") == "Parc national Forillon"
    assert m.clean("Banff National Park Of Canada") == "Banff National Park"
    alt = {r[1]: r[6] for r in read_parks(parks_blob(False))["parks"]}
    assert alt["Forillon National Park"] == "Parc national Forillon"
    assert alt["Banff National Park"] == "Parc national Banff"
    assert not [n for n in (*alt, *alt.values()) if "du Canada" in n or "Of Canada" in n]


NATIONAL = (
    "var D=JSON.parse(require('zlib').gunzipSync(require('fs').readFileSync(%s)));"
    "var N=MapArea.tagged(D.parks.map(function(r){return MapArea.entry(r,D.kinds,true);}));"
)


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_national_rows_show_a_province_and_same_names_in_one_show_their_type(tmp_path):
    (tmp_path / "ca.gz").write_bytes(parks_blob(False))
    got = node(
        NATIONAL
        % json.dumps(str(tmp_path / "ca.gz"))
        + "var by={},seen={},dup=0;N.forEach(function(p){by[p.name]=(by[p.name]||[]).concat(p.tag);"
        "var k=p.name+'|'+p.tag;dup+=seen[k]||0;seen[k]=1;});"
        "return {none:N.filter(function(p){return !/(^|, )[A-Z][A-Za-z/]+$/.test(p.tag);}).length,"
        "dup:dup,bc:N.filter(function(p){return !/^ca/.test(p.key)&&p.tag!=='BC';}).length,"
        "gar:by['Garibaldi Park'],banff:by['Banff National Park'],"
        "jeff:by['Jefferson Forest'].sort(),"
        "kind:N.filter(function(p){return p.name==='Garibaldi Park';})[0].kind};",
        [],
    )
    assert got == {
        "none": 0,
        "dup": 0,
        "bc": 0,
        "gar": ["BC"],
        "banff": ["AB"],
        "jeff": ["Conservation Area, ON", "Municipal Heritage/Natural Area, ON"],
        "kind": "Park, BC",
    }


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_national_search_finds_a_french_name_in_either_word_order(tmp_path):
    (tmp_path / "ca.gz").write_bytes(parks_blob(False))
    got = node(
        NATIONAL
        % json.dumps(str(tmp_path / "ca.gz"))
        + "return ['Parc national de Forillon','parc national banff',"
        "'PARC NATIONAL DU MONT TREMBLANT','forillon parc','iles mille','parc national de zzz']"
        ".map(function(t){return N.filter(function(p){return MapArea.match(p,t);})"
        ".map(function(p){return p.name;});});",
        [],
    )
    assert got[:2] == [["Forillon National Park"], ["Banff National Park"]]
    assert got[2] == ["Mont-Tremblant National Park (Québec)"]
    assert got[3] == ["Forillon National Park"]
    assert "Thousand Islands National Park" in got[4]
    assert got[5] == []


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_bc_rows_keep_their_tags_and_their_search_on_bcs_own_page():
    rows = [_row("5", "Tweedsmuir Park", alt="Kluskoil Lake Park"), _row("6", "Naikoon Park", 4)]
    got = node(
        "var C=R.map(function(r){return MapArea.entry(r,K,true);});"
        "function hit(p,t){var r=MapArea.match(p,t);return r&&r.rank;}"
        "return [P[0].tag,P[1].tag,P[0].kind,C[0].tag,C[1].tag,"
        "['kluskoil','lake kluskoil','tweedsmuir kluskoil']"
        ".map(function(t){return [hit(P[0],t),hit(C[0],t)];})];",
        rows,
    )
    assert got[:5] == ["PP", "Conservancy", "Park", "BC", "BC"]
    # the other name matches the query without its designation words; a BC page matches no more
    assert got[5] == [[2, 2], [None, 2], [None, 2]]


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_the_credit_gives_the_licences_statement_and_names_cpcad_in_either_language():
    en, fr = node(
        "var a=MapArea.credit();globalThis.I18N={lang:'fr'};return [a,MapArea.credit()];", []
    )
    assert (
        "Contains information licensed under the "
        '<a href="https://open.canada.ca/en/open-government-licence-canada" target="_blank" '
        'rel="noopener">Open Government Licence – Canada</a>' in en
    )
    assert 'Conserved Areas Database">CPCAD</abbr>, Environment and Climate Change Canada' in en
    assert ">Open Government Licence – British Columbia</a>" in en
    assert (
        "Contient de l’information visée par la "
        '<a href="https://ouvert.canada.ca/fr/licence-du-gouvernement-ouvert-canada" '
        'target="_blank" rel="noopener">Licence du gouvernement ouvert – Canada</a>' in fr
    )
    assert 'de conservation">BDCAPC</abbr>, Environnement et Changement climatique Canada' in fr
    assert ">Licence du gouvernement ouvert – Colombie-Britannique</a>" in fr
