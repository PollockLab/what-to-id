"""The photo space's chip for a park the map filters by: "BC park" on BC's site, "Park" on
Canada's, whose list holds every province's. The site is test_embeddings_browser.py's (BC's)."""

import requests

from what_to_id.site_files import read_meta

from . import test_embeddings_browser as eb

browser, site = eb.browser, eb.site


def chip(browser, site, place_id):
    base = site[0]
    meta = {**read_meta(requests.get(f"{base}/map.html", timeout=30).text), "place_id": place_id}
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    eb.stub_inat(page, None)
    page.route("**/map-meta.json", lambda r: r.fulfill(json=meta))
    page.goto(f"{base}/embeddings.html?standalone=1#bcpark=ca710300000")
    eb.ready(page)
    label = page.locator("#selbar li", has_text="ca710300000").inner_text()
    page.close()
    return label


def test_a_park_chip_says_bc_only_on_bcs_site(browser, site):
    assert chip(browser, site, 7085).startswith("BC park: ca710300000")
    assert chip(browser, site, 6712).startswith("Park: ca710300000")
