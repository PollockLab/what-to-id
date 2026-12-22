"""The national Leaderboard's province or territory pick, in Chromium on stub tallies."""

import pytest

from what_to_id import page_leaderboard

from . import foodweb_page
from . import test_leaderboard_browser as lb

browser = lb.browser
open_page = lb.open_page

READY = "document.querySelectorAll('#rows tr').length==4 && !/…/.test(rows.textContent)"


@pytest.fixture(scope="module")
def national(tmp_path_factory):
    root = tmp_path_factory.mktemp("leaderboard-national")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(page_leaderboard, "PLACE_ID", 6712)
        (root / page_leaderboard.PAGE_NAME).write_text(page_leaderboard.render(gap=0))
    yield from foodweb_page.serve(root, page_leaderboard.PAGE_NAME)


def caption(page):
    return page.locator("table caption").inner_text()


def test_a_province_narrows_the_queries_the_words_and_the_address(browser, national):
    page = open_page(browser, national)
    page.wait_for_function(READY)
    assert caption(page).startswith("Top 50 identifiers in Canada")
    assert {q["place_id"] for _, q in page.calls} == {"6712"}
    n = len(page.calls)
    page.select_option("#prov", label="British Columbia")
    page.wait_for_function(
        "document.querySelector('#cap').textContent.includes('British Columbia')"
    )
    page.wait_for_function("!/…/.test(rows.textContent)")
    assert {q["place_id"] for _, q in page.calls[n:]} == {"7085"}
    assert page.evaluate("location.hash") == "#prov=British%20Columbia"
    assert page.locator(".lead").first.inner_text().startswith("British Columbia, ranked")
    page.select_option("#prov", label="All of Canada")
    page.wait_for_function("document.querySelector('#cap').textContent.includes('in Canada')")
    assert page.evaluate("location.hash") == ""
    page.close()


def test_the_address_brings_the_province_back(browser, national):
    page = open_page(browser, national, query="#prov=Qu%C3%A9bec")  # iNat's name, not META's
    page.wait_for_function(READY)
    assert page.input_value("#prov") == "" and caption(page).startswith(
        "Top 50 identifiers in Canada"
    )
    page.close()
    page = open_page(browser, national, query="#prov=Yukon")
    page.wait_for_function(READY)
    assert page.input_value("#prov") == "Yukon" and "in Yukon" in caption(page)
    assert {q["place_id"] for _, q in page.calls} == {"13337"}
    page.close()
