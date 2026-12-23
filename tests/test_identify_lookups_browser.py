"""The compare panel over a batch of ten species asks iNaturalist for each species' look-alikes
once, for their details in shared requests, and for no look-alikes of a record above genus."""

import json
from urllib.parse import parse_qs, urlparse

import numpy as np
import pytest

from what_to_id import page_identify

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
    yield f"http://127.0.0.1:{server.server_port}", batch
    server.shutdown()


def test_a_batch_shares_its_look_alike_requests(browser, site):
    base, batch = site
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    errors, similar, details = [], [], []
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
            t = int(query["taxon_id"][0])
            similar.append(t)
            body = [{"taxon": {"id": t * 10 + k, "name": f"Like {t * 10 + k}"}} for k in range(2)]
        else:
            ids = [int(i) for i in path.split("/")[1].split(",")]
            details.append(ids)
            body = [{"id": i, "name": f"Taxon {i}", "taxon_photos": []} for i in ids]
        route.fulfill(json={"results": body}, headers={"access-control-allow-origin": "*"})

    page.route("https://api.inaturalist.org/v1/**", api)
    page.goto(f"{base}/identify.html#lvl=b")
    page.wait_for_function("document.querySelectorAll('#sgroup option').length>1")
    page.select_option("#sgroup", "Aves")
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
    assert sorted(similar) == [100 + i for i in range(10) if 100 + i != COARSE]
    asked = [t for ids in details for t in ids]
    assert len(asked) == len(set(asked)) and len(details) <= 4  # not one for each record
    assert errors == []
