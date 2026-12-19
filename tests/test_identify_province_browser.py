"""The national Identify page's Where lists the provinces and territories the pool names."""

import numpy as np
import pytest

from what_to_id import page_identify

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from .embeddings_fixture import pool_frame

browser = eb.browser
NAMES = np.repeat(["Quebec", "Manitoba", "British Columbia", None], [10, 10, 30, 10])


@pytest.fixture(scope="module")
def national(tmp_path_factory):
    pytest.importorskip("pyarrow")
    frame = pool_frame(np.arange(1000, 1060))
    frame["admin1"] = NAMES
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(page_identify, "PLACE_ID", 6712)
        score = np.zeros(len(frame), dtype="float32")
        server, _ = ib.serve(tmp_path_factory.mktemp("province-site"), frame, score)
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def _where(page):
    """Opens Where with its live map left empty: the map's libraries come from the CDN."""
    page.route(
        "**/map.html*",
        lambda r: r.fulfill(body="") if r.request.resource_type == "document" else r.continue_(),
    )
    page.click("#bwhere")


def _ids(page):
    page.wait_for_function("window.__identify && __identify.total()[6] > 0")
    return sorted(page.evaluate("__identify.view()[6]"))


def test_a_province_filters_the_cards_and_stays_in_the_address(browser, national):
    page = ib.open_identify(browser, national, "#lvl=all")
    assert _ids(page) == list(range(1000, 1060))
    _where(page)
    options = page.locator("#prov option").all_inner_texts()
    assert options == ["All of Canada", "British Columbia", "Manitoba", "Quebec", "Unknown"]
    page.select_option("#prov", label="Quebec")
    page.wait_for_function("__identify.view()[6].length === 10")
    assert _ids(page) == list(range(1000, 1010))
    assert "prov=Quebec" in page.evaluate("location.hash")
    assert page.inner_text("#bwhere b") == "Quebec"

    page.reload()  # the address restores the province
    assert _ids(page) == list(range(1000, 1010))
    assert page.input_value("#prov") == "2" and page.inner_text("#bwhere b") == "Quebec"

    _where(page)
    page.select_option("#prov", label="British Columbia")
    page.wait_for_function("__identify.view()[6].length === 30")
    assert "prov=British%20Columbia" in page.evaluate("location.hash")
    page.select_option("#prov", label="Unknown")  # the records with no province are not dropped
    page.wait_for_function("__identify.view()[6].length === 10")
    assert _ids(page) == list(range(1050, 1060))
    page.select_option("#prov", label="All of Canada")
    page.wait_for_function("__identify.view()[6].length === 60")
    assert "prov=" not in page.evaluate("location.hash")
    assert page.inner_text("#bwhere b") == "Anywhere" and page.errors == []


def test_clear_filters_drops_the_province(browser, national):
    page = ib.open_identify(browser, national, "#lvl=all&prov=Manitoba")
    assert _ids(page) == list(range(1010, 1020))
    page.click("#fclear")
    page.wait_for_function("__identify.view()[6].length === 60")
    assert page.input_value("#prov") == "-1" and page.errors == []


def test_french_names_the_provinces(browser, national):
    page = ib.open_identify(browser, national, "#lvl=all&prov=British%20Columbia")
    assert len(_ids(page)) == 30
    with page.expect_event("load"):
        page.click('.lng a[lang="fr"]')
    assert len(_ids(page)) == 30 and page.evaluate("document.documentElement.lang") == "fr"
    _where(page)
    assert page.locator("#prov option").all_inner_texts() == [
        "Tout le Canada",
        "Colombie-Britannique",
        "Manitoba",
        "Québec",
        "Inconnu",
    ]
    assert page.inner_text('label[for="prov"]') == "Province ou territoire"
    assert page.inner_text("#bwhere b") == "Colombie-Britannique"
    assert "prov=British%20Columbia" in page.evaluate("location.hash")  # the address stays English
    assert page.errors == []


def test_a_pool_without_provinces_shows_no_list(browser, tmp_path):
    frame = pool_frame(np.arange(1000, 1020))
    server, _ = ib.serve(tmp_path, frame, np.zeros(len(frame), dtype="float32"))
    try:
        page = ib.open_identify(browser, f"http://127.0.0.1:{server.server_port}", "#prov=Quebec")
        page.wait_for_function("__identify.total().some(Boolean)")
        _where(page)
        assert page.locator("#prow").is_hidden() and page.errors == []
        assert page.evaluate("__identify.ids().length") > 0  # an unknown prov= filters nothing
    finally:
        server.shutdown()
