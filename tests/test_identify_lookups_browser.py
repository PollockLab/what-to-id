"""The compare panel over a batch of ten species asks iNaturalist for each species' look-alikes
once, for their details in shared requests, and for no look-alikes of a record above genus. With a
look-alikes file it asks only for the taxa the file lacks."""

import json
from urllib.parse import parse_qs, urlparse

import numpy as np
import pytest

from what_to_id import look_alikes, page_identify

from . import test_embeddings_browser as eb
from .embeddings_fixture import pool_frame
from .test_identify_browser import serve

browser = eb.browser
COARSE = 102  # the third record's taxon


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    pytest.importorskip("pyarrow")
    root = tmp_path_factory.mktemp("lookups-site")
    ids = np.random.default_rng(3).choice(2**32 - 2, 300, replace=False) + 1
    server, pts = serve(root, pool_frame(ids), np.zeros(300, "float32"))
    batch = [int(i) for i in pts["id"][:10]]
    study = {
        "build": "b1",
        "day": "2026-09-01",
        "names": {"Aves": "Birds"},
        "lists": {"A": {"Aves": [batch]}},
    }
    (root / "study.json").write_text(json.dumps(study))
    page_identify.build(root, study=root / "study.json")
    yield f"http://127.0.0.1:{server.server_port}", batch, root
    server.shutdown()


def test_a_batch_shares_its_look_alike_requests(browser, site):
    base, batch, _ = site
    similar, details, _ = work_through(browser, base, batch)
    assert sorted(similar) == [100 + i for i in range(10) if 100 + i != COARSE]
    asked = [t for ids in details for t in ids]
    assert len(asked) == len(set(asked)) and len(details) <= 4  # not one for each record


def test_the_look_alikes_file_spares_the_calls_for_the_taxa_it_holds(browser, site):
    base, batch, root = site
    held = {t: [[t * 10, 1234], [t * 10 + 1, 1]] for t in range(100, 110) if t != 105}
    held[107] = [1070, 1071]  # a line from before the counts
    path = look_alikes.publish(root, "similar", look_alikes.NAME, look_alikes.pack(held))
    page_identify.build(root, study=root / "study.json")
    similar, details, said = work_through(browser, base, batch)
    assert similar == [105]
    assert said[0] == [
        "People gave both names on 1,234 observations in Canada",
        "People gave both names on 1 observation in Canada",
    ]
    assert said[2] == ["Look-alikes are listed only for a genus or a species."]
    assert said[5] == ["People gave both names on 7 observations in Canada"] * 2
    assert said[7] == ["People gave both names on some observations in Canada"] * 2
    path.unlink()  # a file that does not load leaves the calls
    similar, *_ = work_through(browser, base, batch)
    assert sorted(similar) == [100 + i for i in range(10) if 100 + i != COARSE]


def test_a_batches_address_downloads_no_file_the_batches_do_not_read(browser, site):
    page = browser.new_page()
    eb.stub_inat(page, None)
    asked = []
    page.on("request", lambda r: asked.append(r.url.rsplit("/", 1)[-1]))
    page.goto(f"{site[0]}/identify.html#lvl=b")
    page.wait_for_function("document.querySelectorAll('#sgroup option').length>1")
    page.wait_for_load_state("networkidle")
    assert not [u for u in asked if u.startswith(("map-meta", "pool-"))]
    page.close()


def work_through(browser, base, batch):
    """Opens each card of the batch; the taxa asked of iNaturalist: look-alikes,
    then details; and the panel's lines on where they come from, by taxon."""
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    errors, similar, details, said = [], [], [], {}
    page.on("pageerror", lambda e: errors.append(str(e)))
    eb.stub_inat(page, None)

    def api(route):
        url = route.request.url
        path, query = urlparse(url).path.split("/v1/")[1], parse_qs(urlparse(url).query)
        if path == "observations":
            body = [
                {
                    "id": int(i),
                    "quality_grade": "needs_id",
                    "photos": [{"url": "https://static.inaturalist.org/photos/1/square.jpg"}],
                    "taxon": {
                        "id": 100 + batch.index(int(i)),
                        "name": f"Taxon {batch.index(int(i))}",
                        "rank_level": 40 if 100 + batch.index(int(i)) == COARSE else 10,
                    },
                }
                for i in query["id"][0].split(",")
            ]
        elif path.endswith("similar_species"):
            assert query["place_id"] == [str(look_alikes.PLACE)]
            t = int(query["taxon_id"][0])
            similar.append(t)
            body = [
                {"count": 7, "taxon": {"id": t * 10 + k, "name": f"Like {t * 10 + k}"}}
                for k in range(2)
            ]
        else:
            ids = [int(i) for i in path.split("/")[1].split(",")]
            details.append(ids)
            body = [{"id": i, "name": f"Taxon {i}", "taxon_photos": []} for i in ids]
        route.fulfill(json={"results": body}, headers={"access-control-allow-origin": "*"})

    page.route("https://api.inaturalist.org/v1/**", api)
    page.goto(f"{base}/identify.html#lvl=b")
    page.wait_for_function("document.querySelectorAll('#sgroup option').length>1")
    page.click(".gpick[data-g=Aves]")
    page.locator("#sgrid .card .title").first.click()
    shown = page.evaluate("[...document.querySelectorAll('#sgrid .card')].map(c => c.dataset.id)")
    for i, record in enumerate(shown):
        if i:
            page.keyboard.press("j")
        page.wait_for_function(
            "id => document.querySelector('.card.cur').dataset.id === id"
            " && document.querySelector('#cprefs .cpref')",
            arg=record,
        )
        rows = page.locator("#cprefs .cpref").count()
        assert rows == (
            1 if 100 + batch.index(int(record)) == COARSE else 3
        )  # itself, and its two look-alikes
        lines = page.locator("#cprefs .cpsrc, #cprefs > p").all_inner_texts()
        said[batch.index(int(record))] = lines
    assert errors == []
    page.close()
    return similar, details, said
