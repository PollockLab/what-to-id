"""The Canada build of the Pollination data and page (WHAT_TO_ID_PLACE_ID=6712)."""

import copy
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from what_to_id import foodweb, foodweb_obs, map_points, metaweb, page_eating

from . import test_embeddings_browser as eb
from .foodweb_page import META, OBS, open_page, serve
from .test_pollination_page import POLLEN, POLLEN_OBS

browser = eb.browser
CHECK = Path(__file__).parents[1] / "scripts" / "live_pollination_check.py"


@pytest.fixture
def canada(monkeypatch):
    monkeypatch.setattr(foodweb, "PLACE_ID", 6712)
    monkeypatch.setattr(foodweb_obs, "PLACE_ID", 6712)


def test_tiled_quarters_only_capped_boxes(monkeypatch):
    asked = []

    def fetch(bbox, pause, **kw):  # the west half of any box is full
        asked.append(bbox)
        w, s, e, n = map(float, bbox.split(","))
        return [{}] * (foodweb.CAP if e <= -100 or len(asked) == 1 else 3)

    monkeypatch.setattr(foodweb, "fetch", fetch)
    monkeypatch.setattr(foodweb.time, "sleep", lambda s: None)
    rows, capped = foodweb.tiled("-140,40,-60,80", 2, pause=0)
    # the box, its 4 quarters, then the 2 western ones' 4 each, all 8 still full at the last level
    assert len(asked) == 1 + 4 + 8
    assert capped == 8 and len(rows) == 8 * foodweb.CAP + 2 * 3
    asked.clear()
    assert foodweb.tiled("-140,40,-60,80", 0, pause=0) == ([{}] * foodweb.CAP, 1)
    assert len(asked) == 1  # no split: one question, as the BC build asks


def test_tiled_box_under_the_cap_is_not_split(monkeypatch):
    monkeypatch.setattr(foodweb, "fetch", lambda bbox, pause, **kw: [])
    assert foodweb.tiled(foodweb.BC_BBOX, 6, pause=0) == ([], 0)


def test_metaweb_source_names_the_region(monkeypatch):
    web = {"eats": {"Strix varia": [["Mus musculus", 1]]}, "n": 1}
    assert metaweb.build(web)["source"] == "GloBI, British Columbia (stand-in)"
    monkeypatch.setattr(foodweb, "PLACE_ID", 6712)
    src = metaweb.build(web | {"capped": 3})["source"]
    assert src.startswith("GloBI, a box around Canada that takes in the northern US (stand-in)")
    assert "3 areas hold more records than GloBI returns" in src
    assert (
        "capped" not in metaweb.build(web)["source"] and "areas" not in metaweb.build(web)["source"]
    )


def test_metaweb_skips_a_taxon_with_no_rank():
    # name, common, id, rank index, parent row; the national tree has ranks iNaturalist leaves blank
    taxa = [
        ["Animalia", None, 1, 0, -1],
        ["Strigiformes", None, 2, 255, 0],
        ["Strix", None, 3, 1, 1],
    ]
    m = metaweb.build({"eats": {"Strix": [["Mus", 1]]}}, taxa=taxa, ranks=["kingdom", "genus"])
    assert m["parent"] == {"Strix": "Strigiformes", "Strigiformes": "Animalia"}
    assert m["rank"] == {"Animalia": "kingdom", "Strix": "genus"}


def test_provinces_are_the_map_names():
    # two tables: foodweb_obs runs without numpy and pandas, which map_points imports
    assert [(n, i) for i, n in foodweb_obs.PROVINCES.items()] == list(map_points.PROVINCES.items())
    assert foodweb_obs.PROVINCES[foodweb.BC_PLACE_ID] == "British Columbia"


OB = {
    "id": 5,
    "taxon": {"id": 1, "name": "Strix varia", "ancestor_ids": [1]},
    "photos": [{"url": "https://x/square.jpg"}],
    "place_ids": [97394, 6712, 6883, 1],
}


def test_slim_keeps_the_province_in_canada_only(canada, monkeypatch):
    assert foodweb_obs.slim(OB, "eating")["pv"] == "Ontario"
    assert "pv" not in foodweb_obs.slim(OB | {"place_ids": [6712]}, "eating")  # offshore
    assert "pv" not in foodweb_obs.slim(OB | {"place_ids": None}, "eating")
    monkeypatch.setattr(foodweb_obs, "PLACE_ID", foodweb.BC_PLACE_ID)
    assert "pv" not in foodweb_obs.slim(OB, "eating")  # the BC file is as it was


class Pages:
    """iNaturalist's observations as `total` records with ids 1..total, by page or by id."""

    def __init__(self, total):
        self.total, self.calls = total, []

    def __call__(self, p):
        self.calls.append(dict(p))
        if "id_above" in p:
            ids = range(p["id_above"] + 1, min(p["id_above"] + p["per_page"], self.total) + 1)
        else:
            start = (p["page"] - 1) * p["per_page"]
            ids = range(self.total - start, max(self.total - start - p["per_page"], 0), -1)
        res = [OB | {"id": i} for i in ids]
        return type("R", (), {"json": lambda _: {"total_results": self.total, "results": res}})()


@pytest.mark.parametrize("total", [0, 1, foodweb_obs.PER_PAGE, 2 * foodweb_obs.PER_PAGE + 1])
def test_fetch_pages_under_the_limit(monkeypatch, total):
    pages = Pages(total)
    monkeypatch.setattr(foodweb_obs, "_get", pages)
    monkeypatch.setattr(foodweb_obs.time, "sleep", lambda s: None)
    got = foodweb_obs.fetch("eating", pause=0)
    assert sorted(r["id"] for r in got) == list(range(1, total + 1))
    assert all("page" in c and "id_above" not in c for c in pages.calls)
    assert pages.calls[0]["place_id"] == foodweb_obs.PLACE_ID


@pytest.mark.parametrize("total", [foodweb_obs.LIMIT + 1, foodweb_obs.LIMIT + foodweb_obs.PER_PAGE])
def test_fetch_past_the_limit_reads_by_id(canada, monkeypatch, total):
    pages = Pages(total)
    monkeypatch.setattr(foodweb_obs, "_get", pages)
    monkeypatch.setattr(foodweb_obs.time, "sleep", lambda s: None)
    got = foodweb_obs.fetch("eating", pause=0)
    assert [r["id"] for r in got] == list(range(1, total + 1))  # every record once, none lost
    assert pages.calls[0]["page"] == 1 and pages.calls[1]["id_above"] == 0
    assert all(c["order_by"] == "id" and c["place_id"] == 6712 for c in pages.calls[1:])


def test_national_build_is_pollination_only(canada, tmp_path):
    (tmp_path / page_eating.OBS_FILE).write_text(json.dumps(OBS))
    (tmp_path / page_eating.METAWEB_FILE).write_text(json.dumps(META))
    assert page_eating.build(tmp_path) is None  # Predation is the BC study's page: never Canada's
    (tmp_path / page_eating.POLLINATION_OBS).write_text(json.dumps(POLLEN_OBS))
    (tmp_path / page_eating.POLLINATION_METAWEB).write_text(json.dumps(POLLEN))
    assert page_eating.build(tmp_path).name == "pollination.html"
    assert sorted(f.name for f in tmp_path.glob("*.html")) == ["pollination.html"]


def test_national_pollination_page_says_canada(canada):
    html = page_eating.render(kind="pollination")
    main = html[html.index("<main") : html.index("</main>")]
    assert "<h1>Pollination in Canada</h1>" in main and not re.search(r"\bBC\b", main)
    assert "British Columbia" not in main.replace('"British Columbia">British Columbia<', "")
    assert 'class="about"' not in main and "in a box around Canada" in main
    assert "\u00a0· Canada</span>" in html and "· BC" not in html
    cfg = json.loads(re.search(r"var EATING_CONFIG=(.*?);</script>", html).group(1))
    assert cfg["provinces"] == list(map_points.ADMIN1)
    assert main.count("<option") == 14 and '<option value="">All of Canada</option>' in main
    # the predation page keeps its BC study page whatever the place
    bc = page_eating.render()
    assert "<h1>Food web in BC</h1>" in bc and 'id="prov"' not in bc


def test_national_pollination_page_sends_bcs_pages_to_bc(canada, monkeypatch):
    monkeypatch.setenv("ROOT_IS_CANADA", "true")
    html = page_eating.render(kind="pollination")
    assert 'href="bc/predation.html"' in html and ">Predation (BC)</a>" in html
    assert 'href="bc/confusion.html"' in html and ">Confused pairs (BC)</a>" in html
    assert html.count(" (BC)</a>") == 2 and "\u00a0· Canada</span>" in html
    for page in ("identify.html", "pollination.html", "leaderboard.html", "terms.html"):
        assert f'href="{page}"' in html and f'"bc/{page}' not in html


def test_bc_pages_have_no_province_select():
    for kind in ("predation", "pollination"):
        html = page_eating.render(kind=kind)
        assert " in BC</h1>" in html and 'id="prov"' not in html and '"provinces"' not in html


def provinced(obs, by):
    out = copy.deepcopy(obs)
    for o in out["obs"]:
        if by(o):
            o["pv"] = by(o)
    return out


@pytest.fixture
def site(tmp_path, canada):
    pollen = provinced(POLLEN_OBS, lambda o: o["id"] == 1 and "Alberta")
    (tmp_path / page_eating.POLLINATION_OBS).write_text(json.dumps(pollen))
    (tmp_path / page_eating.POLLINATION_METAWEB).write_text(json.dumps(POLLEN))
    assert page_eating.build(tmp_path).name == "pollination.html"
    yield from serve(tmp_path, "")


def src(page):
    return page.text_content("#src")


def test_province_select_narrows_the_observations(browser, site):
    page = open_page(browser, site + "pollination.html")
    assert page.text_content("h1") == "Pollination in Canada"
    full = src(page)
    page.select_option("#prov", "Alberta")
    page.wait_for_function("location.hash.indexOf('prov=Alberta')>=0")
    assert src(page) != full and "1 observation" in src(page)
    page.select_option("#prov", "Yukon")  # none there: an empty page, no error
    page.wait_for_function("location.hash.indexOf('prov=Yukon')>=0")
    assert "0 observations" in src(page)
    page.select_option("#prov", "")
    page.wait_for_function("location.hash.indexOf('prov=')<0")
    assert src(page) == full
    # a question keeps the province, and the province keeps the question
    page.evaluate("location.hash='q=eats&x=Apis%20mellifera&prov=Alberta'")
    page.wait_for_function("document.getElementById('prov').value==='Alberta'")
    assert "1 observation" in src(page) and "q=eats" in page.evaluate("location.hash")
    page.set_viewport_size({"width": 390, "height": 800})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert page.errors == []


def test_province_from_a_link_and_an_unknown_one(browser, site):
    page = open_page(browser, site + "pollination.html#prov=Alberta")
    assert page.input_value("#prov") == "Alberta" and "1 observation" in src(page)
    page.close()
    page = open_page(browser, site + "pollination.html#prov=Atlantis")
    assert page.input_value("#prov") == "" and "prov=" not in page.evaluate("location.hash")
    assert page.errors == []


def test_page_without_provinces_ignores_prov(browser, tmp_path):
    pollen = provinced(POLLEN_OBS, lambda o: o["id"] == 1 and "Alberta")
    (tmp_path / page_eating.POLLINATION_OBS).write_text(json.dumps(pollen))
    (tmp_path / page_eating.POLLINATION_METAWEB).write_text(json.dumps(POLLEN))
    (tmp_path / page_eating.OBS_FILE).write_text(json.dumps(OBS))
    (tmp_path / page_eating.METAWEB_FILE).write_text(json.dumps(META))
    page_eating.build(tmp_path)  # BC: the config lists no provinces
    for site in serve(tmp_path, ""):
        full = open_page(browser, site + "pollination.html")
        n = src(full)
        page = open_page(browser, site + "pollination.html#prov=Alberta")
        assert page.query_selector("#prov") is None and src(page) == n
        assert "prov=" not in page.evaluate("location.hash") and page.errors == []


def check(url):
    run = [sys.executable, str(CHECK), url, "--timeout", "10"]
    return subprocess.run(run, capture_output=True, text=True, timeout=120)


def test_live_check_passes_a_good_page_and_skips_a_missing_one(browser, site, tmp_path):
    good = check(site)
    assert good.returncode == 0 and "FAIL" not in good.stderr and "SKIP" not in good.stdout
    (tmp_path / "none").mkdir()
    for url in serve(tmp_path / "none", ""):  # the step that builds the page did not run
        gone = check(url)
        assert gone.returncode == 0 and "SKIP: pollination.html is not on the site" in gone.stdout
    (tmp_path / "flip" / "bc").mkdir(parents=True)  # no national page: the root's leads to BC's
    (tmp_path / "flip" / "bc" / "pollination.html").write_text("<h1>Pollination in BC</h1>")
    subprocess.run([str(CHECK.parent / "site_flip.sh"), "redirects", tmp_path / "flip"], check=True)
    for url in serve(tmp_path / "flip", ""):
        sent = check(url)
        assert sent.returncode == 0 and "SKIP: pollination.html is not on the site" in sent.stdout


def test_live_check_fails_a_broken_page(browser, tmp_path):
    (tmp_path / "pollination.html").write_text("<h1>Pollination in BC</h1>")  # no data, no select
    for url in serve(tmp_path, ""):
        bad = check(url)
        assert bad.returncode == 1 and "FAIL: no data within" in bad.stderr


def test_export_names_the_province_and_a_switch_repicks_the_species(browser, site):
    page = open_page(browser, site + "pollination.html#q=eats&x=Apis%20mellifera")
    page.select_option("#prov", "Alberta")  # Alberta's one observation is of Bombus, none of Apis
    page.wait_for_function("location.hash.indexOf('prov=Alberta')>=0")
    h = page.evaluate("location.hash")
    assert "q=eats&x=" in h and "x=Apis" not in h
    page.wait_for_selector("#net line.e.before", state="attached")
    with page.expect_download() as d:
        page.click("#exportnet")
    head = [r for r in Path(d.value.path()).read_text().splitlines() if r.startswith("# ")]
    assert head[1] == "# province: Alberta" and page.errors == []


LEAK_CHECK = Path(__file__).parents[1] / "scripts" / "pollination_leak_check.sh"
WEB = {"eats": {"Bombus": [["Rosa", 2, "visits"]]}, "eatenBy": {"Rosa": [["Bombus", 2]]}, "n": 2}


def leak_check(tmp_path, web=WEB, meta=POLLEN, obs=POLLEN_OBS):
    files = (page_eating.POLLINATION_METAWEB, meta), (page_eating.POLLINATION_OBS, obs)
    for name, doc in (("pollination.json", web), *files):
        (tmp_path / name).write_text(json.dumps(doc))
    return subprocess.run([LEAK_CHECK, tmp_path], capture_output=True, text=True).returncode


def test_leak_check_passes_other_peoples_words(tmp_path):
    obs, meta = copy.deepcopy(POLLEN_OBS), copy.deepcopy(POLLEN)
    obs["obs"][0] |= {"at": "Surprise Valley No. 9, SK, CA", "ph": "https://x/novelty.jpg"}
    obs["obs"][0]["t"] = ["Lycoris squamigera", 1, "Surprise Lily"]
    obs["obs"][2]["x"] = "a surprise visitor"
    meta["common"]["Lycoris squamigera"] = "Surprise Lily"
    web = {**WEB, "eats": {"Novelty bee": [["Surprise lily", 1, "visits"]]}}
    assert leak_check(tmp_path, web, meta, obs) == 0


@pytest.mark.parametrize(
    "file,leak",
    [
        ("obs", lambda d: d["obs"][0].update(arm="gap_first")),
        ("obs", lambda d: d["obs"][0].update(novelty=0.4)),
        ("obs", lambda d: d["n"].update(similarity=3)),
        ("meta", lambda d: d.update(source="GloBI, ranked by Recency")),
        ("meta", lambda d: d["pairs"][0].append("surprise")),
        ("web", lambda d: d.update(order="gap first")),
        ("web", lambda d: d.pop("eats")),  # not the builder's shape: nothing was checked
    ],
)
def test_leak_check_fails_a_list_name_outside_them(tmp_path, file, leak):
    docs = {
        "web": copy.deepcopy(WEB),
        "meta": copy.deepcopy(POLLEN),
        "obs": copy.deepcopy(POLLEN_OBS),
    }
    leak(docs[file])
    assert leak_check(tmp_path, **docs) == 1


def test_leak_check_fails_an_empty_file(tmp_path):
    leak_check(tmp_path)
    (tmp_path / page_eating.POLLINATION_OBS).write_text("")
    assert subprocess.run([LEAK_CHECK, tmp_path], capture_output=True).returncode == 1


def test_fetch_asks_again_after_a_dropped_connection(monkeypatch):
    import requests

    class R:
        raise_for_status = staticmethod(lambda: None)
        json = staticmethod(lambda: [{"interaction_type": "pollinates"}])

    calls = []

    def get(*a, **k):
        calls.append(1)
        if len(calls) < 3:
            raise requests.ConnectionError("reset by peer")
        return R()

    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(foodweb, "RETRY_PAUSE", 0)
    assert len(foodweb.fetch("0,0,1,1")) == 1 and len(calls) == 3
    calls.clear()
    monkeypatch.setattr(
        requests, "get", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError())
    )
    with pytest.raises(requests.ConnectionError):
        foodweb.fetch("0,0,1,1")
