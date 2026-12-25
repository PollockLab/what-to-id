"""A national Identify address that names a province reads that province's files (`pool_prov`),
and shows what the whole pool shows for it. iNaturalist is stubbed."""

import json
import re
from urllib.parse import quote
from urllib.request import urlopen

import pytest

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_identify_province_browser as pb

browser = eb.browser
levelled = pb.levelled


def _pressed(browser, base, hash_):
    """A page at a lone province's address after a filter press, and every pool file it asks."""
    page = browser.new_page(viewport={"width": 1000, "height": 900})
    page.errors, page.asked = [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.on("request", lambda r: page.asked.append(r.url.rsplit("/", 1)[1]))
    page.route(re.compile(r"https://[\w.-]*inaturalist\.org/.*"), lambda r: r.abort())
    eb.stub_inat(page, None)
    page.route(ib.WTB, lambda r: r.abort())
    page.goto(f"{base}/identify.html{hash_}")
    _press(page)
    return page


def _press(page):
    page.wait_for_selector("#grid .card .ph img")
    page.click("#bwhat")
    page.wait_for_function("window.__identify")
    page.keyboard.press("Escape")


def _tabs(page, where):
    """What each level's tab shows, the province in Where, on a second visit: the files a tab
    reads late (the margins) are in by then."""
    out = []
    shown = page.eval_on_selector_all("#tabs [data-lv]", "t => t.map(x => x.dataset.lv)")
    assert {"1", "3"} <= set(shown)
    levels = sorted(set(shown) & set("12345"))
    for lv in 2 * levels:
        page.click(f"#tabs [data-lv='{lv}']")
        page.wait_for_load_state("networkidle")
        page.wait_for_function(f"document.querySelector('#bwhere b').textContent === '{where}'")
        page.wait_for_function(
            "[...document.querySelectorAll('#grid .card')].slice(0, 12)"
            ".every(c => c.querySelector('.ph img'))"
        )
        out.append(page.evaluate(pb.SHOWN) + page.evaluate("JSON.stringify(__identify.view())"))
    return out[len(levels) :]


@pytest.mark.parametrize("name", ["Ontario", "Prince Edward Island"])
def test_a_province_reads_its_own_files_and_shows_what_the_pool_shows(browser, levelled, name):
    files = json.loads(urlopen(f"{levelled}/map-meta.json").read())["files"]
    end = "_prov=" + quote(name)
    pool = {files[k] for k in files if "prov=" not in k and k not in ("taxa_fr", "first")}
    own = {files[k] for k in files if k.endswith(end) and not k.startswith("first")}
    assert len(own) >= 8 and not own & pool
    page = _pressed(browser, levelled, f"#prov={quote(name)}&lvl=1&mix=7")
    got = _tabs(page, name)
    asked = {a for a in page.asked if a.startswith("pool-")}
    heads = {files[k] for k in files if k.endswith("_head")}
    assert (
        asked & own
        and not asked & (pool - heads)
        and not any(pb.ROWS.search("/" + a) for a in asked - own)
    )
    want = ib.open_identify(browser, levelled, "#lvl=1&mix=7")  # the whole pool, then the province
    want.evaluate(f"location.hash = '#prov={quote(name)}&lvl=1&mix=7'")
    want.wait_for_function(f"document.querySelector('#bwhere b').textContent === '{name}'")
    assert got == _tabs(want, name)
    assert page.errors == [] and want.errors == []


def test_another_province_or_none_starts_over_with_its_files(browser, levelled):
    files = json.loads(urlopen(f"{levelled}/map-meta.json").read())["files"]
    page = _pressed(browser, levelled, "#prov=Ontario&lvl=1&mix=7")
    del page.asked[:]
    page.click("#grid .card .ph")  # an open card: its address alone would ask for the whole pool
    page.wait_for_function("location.hash.includes('record=')")
    with page.expect_event("load"):
        page.evaluate("location.hash = location.hash.replace('Ontario', 'Quebec')")
    assert "record=" not in page.url
    _press(page)
    assert files["rows_prov=Quebec"] in page.asked and files["rows"] not in page.asked
    assert not [a for a in page.asked if eb.POOL_FILE.search("/" + a)]
    assert files["rows_prov=Ontario"] not in page.asked and page.inner_text("#bwhere b") == "Quebec"
    want = ib.open_identify(browser, levelled, "#lvl=1&mix=7")
    want.evaluate("location.hash = '#prov=Quebec&lvl=1&mix=7'")
    want.wait_for_function("document.querySelector('#bwhere b').textContent === 'Quebec'")
    for p in (page, want):
        p.wait_for_load_state("networkidle")
    assert page.evaluate(pb.SHOWN) == want.evaluate(pb.SHOWN)
    del page.asked[:]
    pb._where(page)
    with page.expect_navigation():
        page.select_option("#prov", "-1")  # All of Canada
    page.wait_for_function(eb.POOL)
    assert files["rows"] in page.asked and "prov=" not in page.url and page.errors == []
