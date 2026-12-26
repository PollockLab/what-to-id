"""The moved site in a browser: old BC links to the root's Identify page go on to bc/, redirect
pages keep the query (French) and the hash, each region keeps its own Batches state, and the
iNaturalist sign in, which always returns to the root's identify.html, ends where it began."""

import json
import re
import shutil
from urllib.parse import parse_qs

import numpy as np
import pytest

from what_to_id import page_identify

from . import test_embeddings_browser as eb
from .embeddings_fixture import pool_frame
from .test_identify_browser import serve
from .test_site_flip import flip

browser = eb.browser
N = 60
# BC has drawn its records, or the Canada page (no pool) its groups
READY = "(document.querySelectorAll('#sgroup option').length>1||" + eb.POOL + ")"


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    """BC built and moved under bc/, the Canada page at the root, the redirects written."""
    pytest.importorskip("pyarrow")
    root = tmp_path_factory.mktemp("flip") / "_site"
    root.mkdir()
    ids = np.random.default_rng(3).choice(2**32 - 2, N, replace=False) + 1
    server, pts = serve(root, pool_frame(ids), np.zeros(N, "float32"))
    url = f"http://127.0.0.1:{server.server_port}"
    study = {"build": "b1", "day": "2026-09-01", "names": {"Aves": "Birds"}}
    study["lists"] = {"A": {"Aves": [[int(i) for i in pts["id"][:2]]]}}
    (root.parent / "study.json").write_text(json.dumps(study))
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("ROOT_IS_CANADA", "true")
        mp.setattr(page_identify, "INAT_CLIENT_ID", "test-client")
        mp.setattr(page_identify, "INAT_REDIRECT", f"{url}/identify.html")
        page_identify.build(root, study=root.parent / "study.json")
        shutil.copy(root / "identify.html", root / "index.html")
        (root / "terms.html").write_text("<title>BC terms</title>")
        flip("move", root)  # the server reads the folder by name, so it serves the new one
        mp.setattr(page_identify, "PLACE_ID", 6712)
        page_identify.build(root, study=root.parent / "study.json")
        shutil.copy(root / "identify.html", root / "index.html")
        flip("redirects", root)
    yield url
    server.shutdown()


def visit(browser, url, wait=READY):
    page = browser.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    page.goto(url)
    page.wait_for_function(wait)
    return page


def region(page):
    return page.evaluate("IDENTIFY_CONFIG.bc?'BC':'Canada'")


@pytest.mark.parametrize(
    "old", ["identify.html#lvl=5", "identify.html?lang=fr#taxa=3&lvl=1", "#area=1"]
)
def test_an_old_bc_link_to_the_roots_identify_page_goes_on_to_bc(browser, base, old):
    page = visit(browser, f"{base}/{old}")
    assert page.url == f"{base}/bc/identify.html" + old.replace("identify.html", "")
    assert region(page) == "BC"


@pytest.mark.parametrize("stays", ["", "identify.html", "identify.html?lang=fr#lvl=b", "#record=7"])
def test_a_bare_link_and_batches_stay_on_the_canada_page(browser, base, stays):
    page = visit(browser, f"{base}/{stays}")
    assert page.url == f"{base}/{stays}" and region(page) == "Canada" and page.errors == []
    assert page.inner_text(".site-brand").replace(" ", " ") == "What to ID · Canada"
    menu = page.eval_on_selector_all("#hmenu a", "l=>l.map(a=>[a.getAttribute('href'),a.text])")
    # the pages this small site lacks have dropped out of the menu
    assert [href.split("#")[0] for href, _ in menu] == ["explore.html", "terms.html"]
    fr = "lang=fr" in stays
    assert [text for _, text in menu] == (
        ["Explorer", "Comment ça marche"] if fr else ["Explore", "How it works"]
    )


@pytest.mark.parametrize(
    ("hash_", "goes"),
    [
        *(("lvl=5", True), ("taxa=3&lvl=1", True), ("lvl=all", False), ("lvl=all&record=7", False)),
        *(("taxa=3", False), ("area=1", False), ("lvl=b", False)),
    ],
)
def test_with_a_map_the_canada_page_keeps_its_own_links(browser, base, hash_, goes):
    old = page_identify.old_links(True, False)
    page = browser.new_page()
    page.route(re.compile(r"/own\.html"), lambda r: r.fulfill(body=old, content_type="text/html"))
    page.goto(f"{base}/own.html#{hash_}")
    page.wait_for_url(f"{base}/{'bc/identify' if goes else 'own'}.html#{hash_}")
    assert ("/bc/" in page.url) == goes


def test_redirect_pages_keep_french_and_the_hash(browser, base):
    page = visit(browser, f"{base}/terms.html?lang=fr#study", "document.title==='BC terms'")
    assert page.url == f"{base}/bc/terms.html?lang=fr#study"
    page = visit(browser, f"{base}/canada/?lang=fr#lvl=b")
    assert page.url == f"{base}/?lang=fr#lvl=b" and region(page) == "Canada"
    assert page.evaluate("document.documentElement.lang") == "fr"
    page = visit(browser, f"{base}/canada/identify.html#lvl=b")
    assert page.url == f"{base}/identify.html#lvl=b" and region(page) == "Canada"
    page = visit(browser, f"{base}/canada/#record=7")  # a shared Canada link keeps its record
    assert page.url == f"{base}/#record=7" and region(page) == "Canada"


def test_each_region_keeps_its_own_batches_state_across_the_move(browser, base):
    page = visit(browser, f"{base}/#lvl=b")  # Canada's keys end in -ca, as they did under canada/
    page.click(".gpick[data-g=Aves]")
    page.wait_for_function("document.querySelectorAll('#sgrid .card').length>0")
    keys = (
        "JSON.stringify(Object.keys(localStorage).filter(k=>/rotation|study-log/.test(k)).sort()"
        ".map(k=>[k,localStorage[k]]))"
    )
    canada = page.evaluate(keys)
    assert "what-to-id-rotation-ca" in canada and '"what-to-id-rotation"' not in canada
    page.goto(f"{base}/bc/identify.html#lvl=b")
    page.wait_for_function(READY)
    page.click(".gpick[data-g=Aves]")
    page.wait_for_function("document.querySelectorAll('#sgrid .card').length>0")
    both = json.loads(page.evaluate(keys))
    assert [k for k, _ in both if not k.endswith("-ca")] and region(page) == "BC"
    assert [kv for kv in both if kv[0].endswith("-ca")] == json.loads(canada)  # BC leaves them be
    page.goto(f"{base}/canada/#lvl=b")
    page.wait_for_function(READY + "&&!IDENTIFY_CONFIG.bc")
    assert page.evaluate(keys) == json.dumps(both, separators=(",", ":"))


def fake_sign_in(browser):
    """A page where iNaturalist signs `me` in at once; every address and token request it makes."""
    page = browser.new_page()
    eb.stub_inat(page, None)
    cors = {"access-control-allow-origin": "*", "access-control-allow-headers": "*"}
    back = (  # iNaturalist's answer: back to the redirect URI with a code and our state
        "<script>var q=new URLSearchParams(location.search);"
        "location.replace(q.get('redirect_uri')+'?code=c1&state='+q.get('state'))</script>"
    )
    seen = []
    page.on("framenavigated", lambda f: seen.append(f.url))
    page.route(
        "https://www.inaturalist.org/oauth/authorize*",
        lambda r: r.fulfill(body=back, content_type="text/html"),
    )

    def token(route):
        seen.append(parse_qs(route.request.post_data))
        route.fulfill(json={"access_token": "t"}, headers=cors)

    page.route("https://www.inaturalist.org/oauth/token", token)
    page.revoked = []  # the keys the page cancels

    def revoke(route):
        page.revoked += parse_qs(route.request.post_data)["token"]
        route.fulfill(json={}, headers=cors)

    page.route("https://www.inaturalist.org/oauth/revoke", revoke)
    page.route(
        "https://www.inaturalist.org/users/api_token",
        lambda r: r.fulfill(json={"api_token": "jwt1"}, headers=cors),
    )
    page.route(
        "https://api.inaturalist.org/v1/users/me*",
        lambda r: r.fulfill(json={"results": [{"id": 7, "login": "me"}]}, headers=cors),
    )
    return page, seen


@pytest.mark.parametrize("start", ["bc/identify.html#lvl=5", "#lvl=b", "identify.html"])
def test_the_inaturalist_sign_in_returns_through_the_root_to_where_it_began(browser, base, start):
    page, seen = fake_sign_in(browser)
    page.goto(f"{base}/{start}")
    page.wait_for_function(READY)
    page.click("#acct summary")
    page.click("#acct button")
    page.wait_for_function(
        READY + "&&localStorage.getItem('wtid-inat')&&!/code=/.test(location.search)"
    )
    assert page.url == f"{base}/{start}"
    assert json.loads(page.evaluate("localStorage.getItem('wtid-inat')"))["user"]["login"] == "me"
    sent = next(s for s in seen if isinstance(s, dict))
    assert sent["redirect_uri"] == [f"{base}/identify.html"] and sent["code"] == ["c1"]
    assert any(
        u.startswith(f"{base}/identify.html?code=c1&state=") for u in seen if isinstance(u, str)
    )


def test_a_sign_in_from_a_card_in_a_framed_page_opens_that_card_again(browser, base):
    """The host's address says nothing of the card, so the sign in carries it."""
    page, _ = fake_sign_in(browser)
    page.route(
        f"{base}/host.html",
        lambda r: r.fulfill(
            body='<iframe src="bc/identify.html" width="390" height="600"></iframe>',
            content_type="text/html",
        ),
    )
    page.goto(f"{base}/host.html")
    frame = page.frame_locator("iframe")
    card = frame.locator("#grid .card").nth(1)
    rec = card.get_attribute("data-id")
    page.frames[1].wait_for_function(eb.POOL)
    frame.locator(f'#grid .card[data-id="{rec}"] .ph').click()
    frame.locator("#cpa", has_text="Sign in to agree").click()
    page.wait_for_function("localStorage.getItem('wtid-inat')&&!/code=/.test(location.search)")
    frame.locator(f'body.cpon #cpobs[data-id="{rec}"]').wait_for(timeout=10000)
    assert page.url == f"{base}/host.html"
    page.reload()  # once only: a later visit starts plain
    page.frames[1].wait_for_function(eb.POOL)
    page.wait_for_load_state("networkidle")
    assert not frame.locator("body.cpon").count()
