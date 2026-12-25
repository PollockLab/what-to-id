"""Confirmed look-alikes strip: an observation query also searches a reference index, only when the
main manifest names one."""

import functools
import gzip
import http.server
import shutil
import threading

import numpy as np
import pytest

from what_to_id import atlas_index, atlas_reference, page_nav
from what_to_id.atlas_index_io import read_manifest, write_manifest
from what_to_id.atlas_search_page import build

from .atlas_index_fixture import (
    FIXTURE_DIMS,
    FIXTURE_NLIST,
    FIXTURE_ROWS,
    clustered_unit,
    write_fixture,
)
from .test_atlas_search_browser import SMALL, RangeHandler, stub_inat
from .test_atlas_search_browser import browser as browser_fixture

browser = browser_fixture  # the module-scoped Chromium, shared with the photo-search tests

OBSERVER = 777
SPECIES = {
    101: "Amanita muscaria",
    102: "Amanita pantherina",
    103: "Mycena haematopus",
    104: "Hygrophorus singleton",
    105: "Reuploaded duplicate",
}


def uuid_of(row):
    return f"00000000-0000-4000-8000-{row:012d}"


def write_reference(out, query):
    """A close copy of the query as the lone H. singleton record, a near-identical re-upload
    of it by another observer (cosine above 0.995, must be left out), 8 near copies of it (two
    by its observer, so exactly 12 others are near) as A. muscaria, 5 as A. pantherina, 40 more
    by its observer (more than a fixed 24-row overfetch), and unrelated clustered rows as
    M. haematopus, as many rows as the main fixture so OPQ trains."""
    rng = np.random.default_rng(5)
    near = query + 0.01 * rng.standard_normal((53, FIXTURE_DIMS))
    near /= np.linalg.norm(near, axis=1, keepdims=True)
    E = np.vstack(
        [
            near,
            (query + 0.005 * rng.standard_normal(FIXTURE_DIMS))[None],  # cosine about 0.99
            (query + 0.001 * rng.standard_normal(FIXTURE_DIMS))[None],  # cosine about 0.9995
            clustered_unit(FIXTURE_ROWS - 55, FIXTURE_DIMS, 24, seed=7),
        ]
    )
    E = E.astype(np.float32)
    atlas_index.build(
        E, np.arange(len(E)), out, nlist=FIXTURE_NLIST, m=64, train_size=len(E), opq_iter=4
    )
    taxa = [101] * 8 + [102] * 5 + [101] * 40 + [104] + [105] + [103] * (len(E) - 55)
    observers = [OBSERVER] * 2 + [1] * 11 + [OBSERVER] * 40 + [1] * (len(E) - 53)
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
    variants = {  # same index, the rows-taxa lines rewritten
        "old": lambda c: c[:2],  # an index written before the count column
        "deep": lambda c: [*c[:2], "2" if c[0] == "104" else c[2]],  # singleton not at depth 1
    }
    for name, rewrite in variants.items():
        shutil.copytree(root / "atlas", root / name / "atlas")
        shutil.copytree(root / "reference", root / name / "reference")
        rdir = root / name / "reference"
        taxa = rdir / read_manifest(rdir)["rows"]["taxa"]
        lines = gzip.decompress(taxa.read_bytes()).decode().splitlines()
        text = "".join("\t".join(rewrite(ln.split("\t"))) + "\n" for ln in lines)
        taxa.write_bytes(gzip.compress(text.encode(), mtime=0))
    for d in (root, root / "plain", *(root / n for n in variants)):
        build(d, data_url="atlas/")
        for page in ("explore.html", *page_nav.OPTIONAL):  # the header menu probes these
            (d / page).write_text("")
    handler = functools.partial(RangeHandler, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", ref
    server.shutdown()


def open_search(browser, site, path, width=1280, **touch):
    base, ref = site
    obs = ref["lookups"][0]["id"]  # the observation whose vector is fixture query 0
    page = browser.new_page(viewport={"width": width, "height": 900}, **touch)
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
    # the nearest row's species has 1 record so it leads; then 5/sqrt(5) > 6/sqrt(48)
    assert groups == [
        "1 of 12 identified as Hygrophorus singleton",
        "5 of 12 identified as Amanita pantherina",
        "6 of 12 identified as Amanita muscaria",
    ]
    links = page.locator("#cgroups li").last.get_by_role("link")
    hrefs = links.evaluate_all("a => a.map(x => x.href)")
    want = {f"https://www.inaturalist.ca/observations/{uuid_of(i)}" for i in range(2, 8)}
    assert len(hrefs) == 3 and set(hrefs) <= want  # rows 0 and 1 are the query's own observer
    assert "Reuploaded duplicate" not in strip.inner_text()
    assert links.first.get_attribute("aria-label") == "Example 1 identified as Amanita muscaria"
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert page.errors == []
    page.close()


def test_the_strip_s_example_links_are_44px_to_a_finger(browser, site):
    page = open_search(browser, site, "search.html", width=390, has_touch=True, is_mobile=True)
    page.wait_for_selector("#cgroups li a")
    assert page.evaluate(SMALL, ".groups a") == []
    assert page.errors == []
    page.close()


def test_show_confirmed_focuses_the_strip_heading_once_drawn(browser, site):
    base, ref = site
    obs = ref["lookups"][0]["id"]
    page = open_search(browser, site, "search.html")
    page.evaluate(f"location.hash = '#id={obs}&show=confirmed'")  # same query: a hash-only change
    page.reload()
    page.wait_for_selector("#cgroups li")
    page.wait_for_function("document.activeElement && document.activeElement.id === 'ch'")
    assert page.locator("#ch").get_attribute("tabindex") == "-1"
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


def groups_of(browser, site, path):
    page = open_search(browser, site, path)
    page.wait_for_selector("#cgroups li")
    groups = page.locator("#cgroups li .count").all_inner_texts()
    page.close()
    return [g.split(" identified as ")[1] for g in groups]


def test_depth_beats_count_without_the_singleton_fallback(browser, site):
    # 5/sqrt(5) > 6/sqrt(48) > 1/sqrt(2): the rarer species wins on fewer votes than the count order
    assert groups_of(browser, site, "deep/search.html") == [
        "Amanita pantherina",
        "Amanita muscaria",
        "Hygrophorus singleton",
    ]


def test_index_without_counts_keeps_count_order(browser, site):
    assert groups_of(browser, site, "old/search.html") == [
        "Amanita muscaria",
        "Amanita pantherina",
        "Hygrophorus singleton",
    ]


def test_write_rows_lists_each_taxon_count(tmp_path):
    write_manifest(tmp_path, {"version": 2, "count": 3})
    atlas_reference.write_rows(tmp_path, [uuid_of(i) for i in range(3)], [5, 7, 5], list("aba"))
    taxa = tmp_path / read_manifest(tmp_path)["rows"]["taxa"]
    assert gzip.decompress(taxa.read_bytes()).decode() == "5\ta\t2\n7\tb\t1\n"
