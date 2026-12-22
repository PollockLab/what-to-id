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


def test_the_maps_province_beside_it_filters_the_cards_and_clears(browser, national):
    page = ib.open_identify(browser, national, "#lvl=all")
    assert len(_ids(page)) == 60
    send = "n => postMessage({type: 'wtid-prov', prov: n}, location.origin)"
    for name, n in (("Quebec", 10), ("Atlantis", 60), ("British Columbia", 30), ("", 60)):
        page.evaluate(send, name)
        page.wait_for_function(f"__identify.view()[6].length === {n}")
    assert page.errors == []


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


# the province file is read when a province is picked (or in the address), not on every load
SEEN = """
window.__cards = new Set();
const note = n => n.querySelectorAll && [n, ...n.querySelectorAll('.card')].forEach(
  c => c.dataset && c.dataset.id && __cards.add(+c.dataset.id));
new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(note)))
  .observe(document, {childList: true, subtree: true});
"""


class _Spy:
    """A browser whose pages record the pool-admin1 requests and every card id drawn."""

    def __init__(self, browser):
        self.browser = browser

    def new_page(self, **kw):
        page = self.browser.new_page(**kw)
        page.asked = []
        page.on("request", lambda r: page.asked.append(r.url) if "pool-admin1" in r.url else None)
        page.add_init_script(SEEN)
        return page


def test_a_default_load_does_not_read_the_province_file(browser, national):
    page = ib.open_identify(_Spy(browser), national, "#lvl=all")
    asked = page.asked
    assert _ids(page) == list(range(1000, 1060))
    assert asked == [] and page.errors == []


def test_a_province_in_the_address_waits_for_the_file_and_never_draws_another(browser, national):
    page = ib.open_identify(_Spy(browser), national, "#lvl=all&prov=Quebec")
    asked = page.asked
    assert _ids(page) == list(range(1000, 1010))
    assert len(asked) == 1, asked
    assert set(page.evaluate("[...__cards]")) <= set(range(1000, 1010))
    assert page.errors == []


def test_a_province_picked_later_reads_the_file_once_and_clearing_does_not_again(browser, national):
    page = ib.open_identify(_Spy(browser), national, "#lvl=all")
    asked = page.asked
    assert _ids(page) == list(range(1000, 1060))
    assert asked == []
    _where(page)
    page.select_option("#prov", label="Quebec")
    page.wait_for_function("__identify.view()[6].length === 10")
    assert _ids(page) == list(range(1000, 1010)) and len(asked) == 1
    assert page.evaluate("__identify.view()[6]") == ib.open_identify(
        browser, national, "#lvl=all&prov=Quebec"
    ).evaluate("__identify.view()[6]")  # the order of a cold load with the province in the address
    page.select_option("#prov", label="All of Canada")
    page.wait_for_function("__identify.view()[6].length === 60")
    page.select_option("#prov", label="Quebec")
    page.wait_for_function("__identify.view()[6].length === 10")
    assert len(asked) == 1 and page.errors == []


def test_a_failed_province_file_leaves_the_default_list(browser, national):
    page = ib.open_identify(browser, national, "#lvl=all")
    page.route("**/pool-admin1*", lambda r: r.abort())
    assert _ids(page) == list(range(1000, 1060))
    _where(page)
    page.select_option("#prov", label="Quebec")
    page.wait_for_function("document.getElementById('prov').value === '-1'")
    page.wait_for_function("__identify.view()[6].length === 60")
    assert "prov=" not in page.evaluate("location.hash") and page.errors == []


def test_another_filter_while_the_province_file_is_held_never_draws_another_province(
    browser, national
):
    page = ib.open_identify(_Spy(browser), national, "#lvl=all")
    asked, held = page.asked, []
    assert _ids(page) == list(range(1000, 1060))
    page.route("**/pool-admin1*", lambda r: held.append(r))  # the file is slow, not failed
    page.evaluate("__cards.clear()")
    _where(page)
    page.select_option("#prov", label="Quebec")
    page.wait_for_function("document.getElementById('grid').getAttribute('aria-busy') === 'true'")
    page.evaluate("document.querySelectorAll('#cats .cat')[1].click()")  # a group: put() refreshes
    group = page.evaluate("location.hash").split("groups=")[1].split("&")[0]
    assert page.evaluate("document.getElementById('grid').getAttribute('aria-busy')") == "true"
    assert not set(page.evaluate("[...__cards]")) & set(range(1010, 1060))
    for _ in range(50):  # the route handler runs after the page has gone busy
        if held:
            break
        page.wait_for_timeout(100)
    assert len(held) == 1 and len(asked) == 1
    held[0].continue_()
    page.wait_for_function("__identify.view()[6].length > 0 && __identify.view()[6].length < 10")
    cold = ib.open_identify(browser, national, f"#lvl=all&groups={group}&prov=Quebec")
    assert _ids(cold) and _ids(page) == _ids(cold)
    assert page.evaluate("__identify.view()[6]") == cold.evaluate("__identify.view()[6]")
    assert not set(page.evaluate("[...__cards]")) & set(range(1010, 1060))
    assert len(asked) == 1 and page.errors == []


def test_a_province_arriving_by_the_address_after_load_and_back(browser, national):
    page = ib.open_identify(_Spy(browser), national, "#lvl=all")
    asked = page.asked
    assert _ids(page) == list(range(1000, 1060))
    default = page.evaluate("__identify.view()[6]")
    page.evaluate("location.hash = '#lvl=all&prov=Quebec'")
    page.wait_for_function("__identify.view()[6].length === 10")
    assert page.evaluate("__identify.view()[6]") == ib.open_identify(
        browser, national, "#lvl=all&prov=Quebec"
    ).evaluate("__identify.view()[6]")
    assert len(asked) == 1 and page.input_value("#prov") == "2"
    page.go_back()
    page.wait_for_function("__identify.view()[6].length === 60")
    assert page.evaluate("__identify.view()[6]") == default
    assert page.input_value("#prov") == "-1" and len(asked) == 1 and page.errors == []
