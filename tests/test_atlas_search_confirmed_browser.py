"""Confirmed look-alikes strip: an observation query also searches a reference index, only when the
main manifest names one."""

import functools
import http.server
import shutil
import threading

import numpy as np
import pytest

from what_to_id import atlas_index, atlas_reference, page_nav
from what_to_id.atlas_search_page import build

from .atlas_index_fixture import (
    FIXTURE_DIMS,
    FIXTURE_NLIST,
    FIXTURE_ROWS,
    clustered_unit,
    write_fixture,
)
from .test_atlas_search_browser import RangeHandler, stub_inat
from .test_atlas_search_browser import browser as browser_fixture

browser = browser_fixture  # the module-scoped Chromium, shared with the photo-search tests

OBSERVER = 777
SPECIES = {101: "Amanita muscaria", 102: "Amanita pantherina", 103: "Mycena haematopus"}


def uuid_of(row):
    return f"00000000-0000-4000-8000-{row:012d}"


def write_reference(out, query):
    """8 near copies of the query (one by its observer) as A. muscaria, 5 as A. pantherina,
    40 more by its observer (more than a fixed 24-row overfetch), and unrelated clustered rows
    as M. haematopus, as many rows as the main fixture so OPQ trains."""
    rng = np.random.default_rng(5)
    near = query + 0.01 * rng.standard_normal((53, FIXTURE_DIMS))
    near /= np.linalg.norm(near, axis=1, keepdims=True)
    E = np.vstack([near, clustered_unit(FIXTURE_ROWS - 53, FIXTURE_DIMS, 24, seed=7)])
    E = E.astype(np.float32)
    atlas_index.build(
        E, np.arange(len(E)), out, nlist=FIXTURE_NLIST, m=64, train_size=len(E), opq_iter=4
    )
    taxa = [101] * 8 + [102] * 5 + [101] * 40 + [103] * (len(E) - 53)
    observers = [OBSERVER] + [1] * 12 + [OBSERVER] * 40 + [1] * (len(E) - 53)
    atlas_reference.write_rows(
        out, [uuid_of(i) for i in range(len(E))], taxa, [SPECIES[t] for t in taxa], observers
    )


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    pytest.importorskip("faiss")
    root = tmp_path_factory.mktemp("atlas-confirmed-site")
    ref = write_fixture(root / "atlas")
    write_reference(root / "reference", np.array(ref["queries"][0]))
    shutil.copytree(root / "atlas", root / "plain" / "atlas")  # same index, no reference key
    atlas_reference.register(root / "atlas", "../reference/")
    for d in (root, root / "plain"):
        build(d, data_url="atlas/")
        for page in ("explore.html", *page_nav.OPTIONAL):  # the header menu probes these
            (d / page).write_text("")
    handler = functools.partial(RangeHandler, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", ref
    server.shutdown()


def open_search(browser, site, path, width=1280):
    base, ref = site
    obs = ref["lookups"][0]["id"]  # the observation whose vector is fixture query 0
    page = browser.new_page(viewport={"width": width, "height": 900})
    page.errors, page.requested = [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.on("request", lambda r: page.requested.append(r.url))
    stub_inat(page, ref)
    page.route(  # registered last, so it answers the query observation's own lookup
        lambda url: f"observations?id={obs}&" in url,
        lambda route: route.fulfill(
            json={"results": [{"id": obs, "quality_grade": "needs_id", "user": {"id": OBSERVER}}]},
            headers={"access-control-allow-origin": "*"},
        ),
    )
    page.goto(f"{base}/{path}#id={obs}")
    return page


def test_observation_query_shows_confirmed_lookalikes_by_species(browser, site):
    page = open_search(browser, site, "search.html", width=375)
    page.wait_for_selector("#cgroups li")
    strip = page.get_by_role("region", name="Confirmed look-alikes")
    assert strip.get_by_role("heading", level=2).inner_text() == "Confirmed look-alikes"
    groups = page.locator("#cgroups li .count").all_inner_texts()
    assert groups == [
        "7 of 12 identified as Amanita muscaria",
        "5 of 12 identified as Amanita pantherina",
    ]
    links = page.locator("#cgroups li").first.get_by_role("link")
    hrefs = links.evaluate_all("a => a.map(x => x.href)")
    want = {f"https://www.inaturalist.ca/observations/{uuid_of(i)}" for i in range(1, 8)}
    assert set(hrefs) == want  # row 0 is the query's own observer
    assert links.first.get_attribute("aria-label") == "Example 1 identified as Amanita muscaria"
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert page.errors == []
    page.close()


def test_without_reference_key_the_strip_stays_out_and_fetches_nothing(browser, site):
    page = open_search(browser, site, "plain/search.html")
    page.wait_for_selector(".card")
    page.wait_for_load_state("networkidle")
    assert page.locator("#confirmed").is_hidden()
    assert not [u for u in page.requested if "/reference/" in u]
    assert page.errors == []
    page.close()
