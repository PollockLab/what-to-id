"""Level 3's first cards in Chromium where suggestions and runner-ups are listed species: the
at-risk part of the order, and no frame of other cards when the records land.
iNaturalist is stubbed."""

import re

import pytest

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from .test_identify_first_browser import cards, first_lists

browser = eb.browser
CARDS = (
    "[...document.querySelectorAll('#grid .card')].slice(0, %d)"
    ".map(e => e.dataset.id + e.querySelector('.title').textContent).join()"
)


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    with pytest.MonkeyPatch.context() as m:  # 1003 is at risk in serve's table, by name here too
        m.setattr(ib, "LOOKS", ["Taxon 3", "Taxon 1", "Taxon 2"])
        yield from ib.site.__wrapped__(tmp_path_factory)


def test_the_first_order_weighs_the_at_risk_suggestions_as_the_page_does(browser, site):
    base, _ = site
    want = first_lists(base)[""]
    page = ib.open_identify(browser, base, "#mix=off&lvl=3")
    page.wait_for_load_state("networkidle")
    assert page.evaluate("__identify.view()")[3][:200] == [r[0] for r in want["rows"][3]]
    assert page.locator("#grid .card", has_text="at risk").count() > 0
    assert page.errors == []


def test_the_cards_hold_every_frame_when_the_suggestions_land_late(browser, site):
    base, _ = site
    page = browser.new_page(viewport={"width": 1000, "height": 800})
    page.errors, records, names = [], [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    page.route(eb.POOL_FILE, lambda r: records.append(r))
    page.route(re.compile(r"/pool-levels-(looks|why)\."), lambda r: names.append(r))
    page.goto(f"{base}/identify.html#lvl=3&mix=off")
    page.wait_for_selector("#grid .card .ph img")
    early = cards(page)
    snap = CARDS % len(early)
    page.evaluate("document.dispatchEvent(new Event('wtid-pool'))")
    page.wait_for_timeout(3500)  # past the 3 s the page gives them once the records are in
    assert records and len(names) == 2
    for r in names:
        r.continue_()
    page.wait_for_timeout(500)
    page.evaluate(
        "() => { window.seen = new Set();"
        f"(function f() {{ seen.add({snap}); requestAnimationFrame(f); }})(); }}"
    )
    eb.land(page, records)
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(500)
    assert page.evaluate("window.__identify != null") and cards(page)[: len(early)] == early
    assert page.evaluate("seen.size") == 1
    assert page.errors == []
