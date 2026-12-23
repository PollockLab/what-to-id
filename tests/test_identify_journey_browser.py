"""The way through the batches: keyboard, Previous batch, Back, a batch file that fails."""

import pytest

from . import test_embeddings_browser as eb
from .test_identify_batches_browser import browser, cards, open_batches, served, site

__all__ = ["browser", "site"]


def test_a_group_is_done_by_keyboard_alone(browser, site):
    """From the group to its last batch and out to another group, the focus is never lost."""
    page = open_batches(browser, site[0], size=(390, 844))
    page.focus(".gpick[data-g=Aves]")
    page.keyboard.press("Enter")
    shown = []
    for k in (1, 2, 3):
        shown.append(cards(page))
        assert page.evaluate("document.activeElement.matches('#sgrid .card')")
        page.keyboard.press("Enter")
        page.wait_for_selector("#cpanel:not([hidden])")
        for _ in shown[-1]:
            page.keyboard.press("j")
        assert not page.is_visible("#cpanel")
        assert page.text_content("#sprog") == f"End of batch {k}"
        assert page.evaluate("document.activeElement.id") == ("snext" if k < 3 else "sover")
        if k < 3:
            fills = "[snext, sall].map(b => getComputedStyle(b).backgroundColor)"
            ended = page.evaluate(fills)
            page.keyboard.press("Enter")
            assert page.evaluate(fills) == ended[::-1]  # Next batch leads only at the end
    page.keyboard.press("Enter")  # Start over
    cards(page)
    assert page.text_content("#sprog") == "Batch 1"
    assert page.evaluate("document.activeElement.matches('#sgrid .card')")
    page.keyboard.press("n")
    page.keyboard.press("n")
    page.click("#sother")
    assert page.evaluate("document.activeElement.matches('.gpick')")
    assert page.errors == []


def test_next_batch_shuts_the_panel_and_previous_batch_logs_nothing(browser, site):
    page = open_batches(browser, site[0], size=(390, 844))
    page.click(".gpick[data-g=Aves]")
    first = cards(page)
    assert not page.is_visible("#sprev")
    page.locator("#sgrid .card .ph").first.click()
    page.wait_for_selector("#cpanel:not([hidden])")
    page.keyboard.press("n")
    second = cards(page)
    assert second != first and not page.is_visible("#cpanel") and "record=" not in page.url
    log = served(page)
    page.click("#sprev")
    assert cards(page) == first and page.text_content("#sprog") == "Batch 1"
    assert not page.is_visible("#sprev") and page.is_enabled("#snext")
    link = page.get_attribute("#sall", "href")
    assert all(str(i) in link for i in first)
    page.click("#snext")  # back to the batch it came from, not a new one
    assert cards(page) == second and page.text_content("#sprog") == "Batch 2"
    assert served(page) == log and page.errors == []


def test_back_closes_the_panel_and_keeps_the_batch(browser, site):
    page = open_batches(browser, site[0], size=(390, 844))
    page.click(".gpick[data-g=Aves]")
    first = cards(page)
    page.locator("#sgrid .card .ph").first.click()
    page.wait_for_selector("#cpanel:not([hidden])")
    page.go_back()
    page.wait_for_selector("#cpanel", state="hidden")
    assert cards(page) == first and "record=" not in page.url
    page.go_forward()
    page.wait_for_selector("#cpanel:not([hidden])")
    assert "record=" in page.url and page.errors == []


@pytest.mark.parametrize("lang,said", [("en", "Could not load"), ("fr", "Impossible de charger")])
def test_a_failed_batch_file_is_asked_again(browser, site, lang, said):
    page = browser.new_page()
    eb.stub_inat(page, None)
    page.route("**/study*.json", lambda r: r.fulfill(status=500))
    page.goto(f"{site[0]}/identify.html?lang={lang}#lvl=b")
    page.wait_for_selector("#serr button")
    assert said in page.inner_text("#serr") and not page.is_visible(".snote")
    page.click("#serr button")  # still down: it says so again, with the focus on Retry
    page.wait_for_function("document.activeElement.matches('#serr button')")
    page.unroute("**/study*.json")
    page.click("#serr button")
    page.wait_for_function("document.activeElement.matches('.gpick')")
    assert page.inner_text("#serr") == "" and page.is_visible(".snote")
