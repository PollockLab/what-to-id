"""The national Identify page with an identify table: the level tabs beside All needing ID, whose
first cards stay in the first file, and Batches cards that are the unlevelled page's. iNaturalist
is stubbed."""

import json

import numpy as np
import pytest

from what_to_id import page_identify, pool_levels

from . import test_embeddings_browser as eb
from . import test_identify_batches_browser as bb
from . import test_identify_browser as ib
from . import test_identify_first_browser as fb
from .embeddings_fixture import pool_frame

browser = eb.browser
N = 300


@pytest.fixture(scope="module")
def sites(tmp_path_factory):
    """(base, pts) of two national sites over the same pool and study: one with the mix of levels,
    one with none (the identify-ca release missing). The batch holds close calls and the mislabel,
    the records a level card gives a look-alike."""
    pytest.importorskip("pyarrow")
    ids = np.random.default_rng(3).choice(2**31 - 2, N, replace=False) + 1
    out, servers, batch = [], [], None
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(page_identify, "PLACE_ID", 6712)
        for name, levels in (("levelled", None), ("unlevelled", np.zeros(N, "int8"))):
            root = tmp_path_factory.mktemp(f"national-{name}")
            server, pts = ib.serve(root, pool_frame(ids), np.zeros(N, "float32"), levels=levels)
            if batch is None:
                batch = [int(i) for i in pts["id"][pts["level"].isin([2, 5])][:4]]
            study = {"build": "b1", "day": "2026-09-01", "names": {"Aves": "Birds"}}
            study["lists"] = {"A": {"Aves": [batch]}}
            (root / "study.json").write_text(json.dumps(study))
            page_identify.build(root, study=root / "study.json")
            servers.append(server)
            out.append((f"http://127.0.0.1:{server.server_port}", pts))
    yield out
    for server in servers:
        server.shutdown()


def tabs(page):
    return [t.get_attribute("id") for t in page.locator("#tabs [data-lv]").all()]


def test_a_national_identify_table_brings_the_level_tabs_and_keeps_all_needing_id(browser, sites):
    base, pts = sites[0]
    state = fb.first_lists(base)[""]
    assert any(state["total"][1:6]) and state["total"][6] == state["n"][6] == len(pts)
    rows = [r[0] for r in state["rows"][6]]
    assert len(rows) == min(pool_levels.FIRST_ROWS, len(pts))
    assert {r[2] for r in state["rows"][6]} == {pool_levels.NO_LOOK}
    page = ib.open_identify(browser, base)
    want = (*page_identify.LEVELS, page_identify.ALL_TAB)  # BC's tabs, and All needing ID
    assert len(want) > 2 and tabs(page) == [f"tab{lv}" for lv, *_ in want]
    assert page.evaluate("__identify.level()") == 1
    page.click("#tab6")  # starts the page over: its first cards, then the records on demand
    page.wait_for_function("!window.__identify")
    page.wait_for_function(ib.eb.POOL)
    page.wait_for_function(f"window.__identify && (__identify.view()[6]||[]).length === {len(pts)}")
    assert page.evaluate("__identify.view()[6]")[: len(rows)] == rows  # levelled or not
    assert page.errors == []


def test_without_the_table_the_national_page_shows_all_needing_id_alone(browser, sites):
    base, pts = sites[1]
    state = fb.first_lists(base)[""]
    assert not any(state["total"][1:6]) and state["total"][6] == len(pts)
    page = ib.open_identify(browser, base)
    assert tabs(page) == ["tab6"] and page.evaluate("__identify.level()") == 6
    assert page.errors == []


def test_the_batch_cards_are_the_unlevelled_pages_and_name_no_look_alike(browser, sites):
    html = []
    for base, _ in sites:
        page = bb.open_batches(browser, base, signed_in=True)
        asked = []
        page.on("request", lambda r, asked=asked: asked.append(r.url))
        page.click(".gpick[data-g=Aves]")
        assert len(bb.cards(page)) == 4
        page.wait_for_function("document.querySelectorAll('#sgrid .card .acts').length === 4")
        page.wait_for_timeout(2500)  # the levels start the bulk 2 s in at the latest
        assert not [u for u in asked if "/pool-" in u]  # no levels, no look-alikes
        assert page.locator("#sgrid .cmp").count() == 0
        assert "Looks" not in page.inner_text("#sgrid") and "ID as" not in page.inner_text("#sgrid")
        html.append(page.eval_on_selector_all("#sgrid .card", "l=>l.map(c=>c.outerHTML)"))
        page.click("#sgrid .card .ph")
        page.wait_for_selector("#cpanel .cpref h3")
        assert "→" not in page.inner_text("#cphead")
        assert page.errors == []
    assert html[0] == html[1]
