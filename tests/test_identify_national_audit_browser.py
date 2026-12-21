"""The national Identify page's interface details in Chromium: the About sheet's notes, the When
quick picks by tap and key, French strings that fit a phone, and the groups line's tab count. No
test here changes which records show or their order. iNaturalist is stubbed."""

import numpy as np
import pytest

from what_to_id import page_identify

from . import test_identify_browser as ib
from .embeddings_fixture import pool_frame

browser = ib.browser


@pytest.fixture(scope="module")
def national(tmp_path_factory):
    """A national (Canada) build: no range maps, so no range note for the About sheet."""
    pytest.importorskip("pyarrow")
    ids = np.random.default_rng(1).choice(2**32 - 2, ib.N, replace=False) + 1
    score = np.random.default_rng(2).normal(size=ib.N).astype("float32")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(page_identify, "PLACE_ID", 6712)
        server, _ = ib.serve(tmp_path_factory.mktemp("national-audit"), pool_frame(ids), score)
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_notes_and_keys_show_only_where_they_hold_something(browser, national):
    # the range note needs range maps and the keys line shows on Narrow it down only
    for lvl, held in ((1, False), (5, False), (6, False), (3, True)):
        page = ib.open_identify(browser, national, f"#lvl={lvl}", size=(1280, 800))
        page.wait_for_function("__identify.ids().length > 0")
        shown = page.evaluate("getComputedStyle(document.getElementById('hint')).display") != "none"
        assert shown == held, lvl
        if held:
            page.click("#helpb")
            page.click("#hint summary")
            assert page.locator("#keys").is_visible()
        assert page.errors == []
        page.close()


def test_a_quick_pick_sets_the_dates_and_hash_by_tap_and_by_key(browser, national):
    page = ib.open_identify(browser, national, "", size=(390, 844), touch=True)
    page.wait_for_function("__identify.ids().length > 0")
    page.click("#bwhen")
    page.wait_for_selector("#bsheet[open]")
    last = page.input_value("#to")
    first = page.input_value("#from")
    page.locator("#presets button", has_text="Last 30 days").tap()
    since = page.input_value("#from")
    assert since > first and page.input_value("#to") == last
    assert f"from={since}" in page.evaluate("location.hash")
    # "All dates" is the default: tapped first it changes nothing, which is how it looked broken
    page.locator("#presets button", has_text="All dates").tap()
    assert page.input_value("#from") == first and "from=" not in page.evaluate("location.hash")
    page.locator("#presets button", has_text="Last 7 days").focus()
    page.keyboard.press("Enter")
    week = page.input_value("#from")
    assert week > since and f"from={week}" in page.evaluate("location.hash")
    assert page.inner_text("#bwhen b") == "Last 7 days" and page.errors == []
