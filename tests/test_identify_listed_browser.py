"""The Identify page over pool-rows.bin and pool-places.bin, the pool's rows that have a level: the
same cards in the same order as over the shards, and the shards for All needing ID and a shared
record without a level."""

import re

import numpy as np
import pandas as pd
import pytest

from what_to_id import map_points, page_identify, pool_levels

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from .embeddings_fixture import pool_frame

browser = eb.browser
N = 900
VIEW = "[1, 2, 3, 4, 5].map(k => __identify.view()[k] || [])"
SHARD = re.compile(r"/pool-\d+\.\w+\.bin")


@pytest.fixture(scope="module", params=[7085, 6712], ids=["bc", "national"])
def sites(request, tmp_path_factory):
    """(base with the file, base without it, pts) over one pool in several shards."""
    pytest.importorskip("pyarrow")
    ids = np.random.default_rng(5).choice(2**32 - 2, N, replace=False) + 1
    score = np.random.default_rng(6).normal(size=N).astype("float32")
    frame = pool_frame(ids)
    old = pd.Series(range(N)) % 4 > 0  # past the recent shard, so the pool takes several
    frame.loc[old, "observed_on"] = frame["observed_on"].str.replace("2026", "2025")
    bases, servers, pts = [], [], None
    for name in ("listed", "shards"):
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(page_identify, "PLACE_ID", request.param)
            mp.setattr(map_points, "SHARD_MAX", 200)
            if name == "shards":
                mp.setattr(pool_levels, "pack_listed", lambda *a: (None, None))
            root = tmp_path_factory.mktemp(name)
            server, pts = ib.serve(root, frame, score)
        servers.append(server)
        bases.append(f"http://127.0.0.1:{server.server_port}")
    assert len(list(root.glob("pool-[0-9]*.bin"))) > 2
    yield (*bases, pts)
    for server in servers:
        server.shutdown()


def opened(browser, base, hash_):
    page = ib.open_identify(browser, base, hash_)
    page.wait_for_function("__identify.looked()")
    page.wait_for_load_state("networkidle")
    return page


@pytest.mark.parametrize(
    "hash_",
    [
        "#lvl=1",
        "#lvl=3",
        "#lvl=3&conf=all",
        "#lvl=5&mix=off",
        "#lvl=1&sort=conf&conf=all",
        "#lvl=3&conf=all&pri=gap:100,risk:60,conf:40",
        "#lvl=1&groups=Aves",
        "#lvl=1&groups=-Aves&taxa=900",
        "#lvl=3&conf=all&only=introduced&acc=100",
        "#lvl=1&from=2026-08-10&to=2026-09-10",
        "#lvl=1&look=nobody",
    ],
)
def test_the_listed_file_shows_the_cards_the_shards_show(browser, sites, hash_):
    pages = [opened(browser, base, hash_) for base in sites[:2]]
    got, want = (p.evaluate(VIEW) for p in pages)
    assert any(want) and got == want
    totals = [p.evaluate("__identify.total()") for p in pages]
    assert totals[0][1:6] == totals[1][1:6]
    assert totals[0][6] in (None, totals[1][6])  # every record's count, or none shown
    for p in pages:
        assert p.errors == []


def test_an_area_keeps_the_records_the_shards_keep(browser, sites):
    page = opened(browser, sites[0], "#lvl=1")
    total = page.evaluate("__identify.total()[1]")
    west = [-124, 48, -123, 48, -123, 50, -124, 50]
    area = page.evaluate("r => MapArea.encode([r])", west)
    got, want = (opened(browser, b, f"#lvl=1&area={area}") for b in sites[:2])
    assert got.evaluate(VIEW) == want.evaluate(VIEW)
    assert 0 < got.evaluate("__identify.total()[1]") < total
    assert got.evaluate("__identify.total()[1]") == want.evaluate("__identify.total()[1]")


def test_only_all_needing_id_and_an_unlisted_record_read_the_shards(browser, sites):
    base, _, pts = sites
    page = opened(browser, base, "#lvl=1&groups=Aves")
    names = "performance.getEntriesByType('resource').map(e => e.name)"
    assert not [n for n in page.evaluate(names) if SHARD.search(n)]
    birds = pts[pts["iconic_taxon"] == "Aves"]
    tab = ib.tab(page, 6).locator("b")
    assert tab.get_attribute("title") == f"{len(birds):,}"  # counted without the shards
    ib.tab(page, 6).click()
    page.wait_for_function(
        f"(window.__identify && __identify.view()[6]||[]).length === {len(birds)}"
    )
    assert sorted(page.evaluate("__identify.view()[6]")) == sorted(birds["id"])
    assert "groups=Aves" in page.evaluate("location.hash") and page.errors == []
    assert [n for n in page.evaluate(names) if SHARD.search(n)]
    ib.tab(page, 1).click()  # back to a level, no reload: the shards serve it too
    page.wait_for_selector("#grid .card")
    lone = int(pts.loc[pts["level"] == 0, "id"].iloc[0])
    page = opened(browser, base, f"#lvl=1&record={lone}")
    page.wait_for_selector(f'.card[data-id="{lone}"]')
    assert page.errors == []


def test_a_count_the_file_does_not_hold_stays_blank(browser, sites):
    page = opened(browser, sites[0], "#lvl=1&months=9")
    assert page.evaluate("__identify.total()[6]") is None
    tab = ib.tab(page, 6)
    assert tab.locator("b").text_content() == "" and "zero" not in tab.get_attribute("class")
    listed = page.evaluate("__identify.ids().length")
    assert page.inner_text("#status").startswith(f"{listed:,} in a level")


def test_all_needing_id_opens_with_a_cards_panel_open(browser, sites):
    page = opened(browser, sites[0], "#lvl=1&groups=Aves")
    page.click("#grid .card .ph")
    page.wait_for_function("/record=/.test(location.hash)")
    ib.tab(page, 6).click()
    page.wait_for_function("window.__identify && (__identify.view()[6]||[]).length")
    assert page.evaluate("__identify.level()") == 6
    assert "record=" not in page.evaluate("location.hash") and page.errors == []


@pytest.mark.parametrize("pri", ["risk:100", "inv:100", "gap:100", "out:100"])
def test_the_what_rows_count_what_the_shards_count_or_nothing(browser, sites, pri):
    rows = []
    for base in sites[:2]:
        page = opened(browser, base, f"#lvl=1&groups=Aves&pri={pri}")
        page.click("#bwhat")
        page.wait_for_selector("#sgwhat button")
        rows.append([t.split("·") for t in page.locator("#sgwhat button").all_inner_texts()])
    listed, shards = rows
    assert [r[0].split() for r in listed] == [r[0].split() for r in shards]
    assert all(len(a) == 1 or a == b for a, b in zip(listed, shards, strict=True))
