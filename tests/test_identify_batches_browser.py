"""The study batches: #lvl=b opens them (Identify opens on Easy confirms), Next batch serves
them in turn, each served batch and posted ID lands in the browser's trace, and #record=
opens the levels."""

import functools
import http.server
import json
import threading
from pathlib import Path

import numpy as np
import pytest

from what_to_id import page_identify

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from .embeddings_fixture import pool_frame
from .test_identify_browser import serve

browser = eb.browser
N = 300
# the group list in Batches, which reads no pool; the whole pool elsewhere
READY = (
    "document.body.classList.contains('bt')"
    "?document.querySelectorAll('#sgroup option').length>1:" + eb.POOL
)
WORDS = ("recency", "gap first", "gap_first", "similarity", "novelty", "surprise")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    pytest.importorskip("pyarrow")
    root = tmp_path_factory.mktemp("batches-site")
    ids = np.random.default_rng(3).choice(2**32 - 2, N, replace=False) + 1
    server, pts = serve(root, pool_frame(ids), np.zeros(N, "float32"))
    pool = [int(i) for i in pts["id"][:4]]
    lists = {"A": {"Aves": [pool[:2], [pool[2]]]}, "B": {"Aves": [[pool[3]]]}}
    study = {"build": "b1", "day": "2026-09-01", "names": {"Aves": "Birds"}, "lists": lists}
    (root / "study.json").write_text(json.dumps(study))
    page_identify.build(root, study=root / "study.json")
    yield f"http://127.0.0.1:{server.server_port}", lists
    server.shutdown()


@pytest.fixture(scope="module")
def keyed_site(tmp_path_factory):
    """The same site built with an OAuth client id, so the sign in line draws."""
    pytest.importorskip("pyarrow")
    root = tmp_path_factory.mktemp("keyed-site")
    ids = np.random.default_rng(3).choice(2**32 - 2, N, replace=False) + 1
    server, pts = serve(root, pool_frame(ids), np.zeros(N, "float32"))
    study = {
        "build": "b1",
        "day": "2026-09-01",
        "names": {"Aves": "Birds"},
        "lists": {"A": {"Aves": [[int(pts["id"][0])]]}},
    }
    (root / "study.json").write_text(json.dumps(study))
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(page_identify, "INAT_CLIENT_ID", "test-client")
        page_identify.build(root, study=root / "study.json")
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(scope="module")
def project_site(tmp_path_factory):
    """The same site built with a project named, so an identified observation is added to it."""
    pytest.importorskip("pyarrow")
    root = tmp_path_factory.mktemp("project-site")
    ids = np.random.default_rng(3).choice(2**32 - 2, N, replace=False) + 1
    server, pts = serve(root, pool_frame(ids), np.zeros(N, "float32"))
    study = {
        "build": "b1",
        "day": "2026-09-01",
        "names": {"Aves": "Birds"},
        "lists": {"A": {"Aves": [[int(pts["id"][0])]]}},
    }
    (root / "study.json").write_text(json.dumps(study))
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(page_identify, "INAT_PROJECT", {"id": "via", "title": "Open Biodiversity IDs"})
        page_identify.build(root, study=root / "study.json")
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def open_batches(browser, base, hash_="#lvl=b", signed_in=False, size=(600, 900)):
    page = browser.new_page(viewport={"width": size[0], "height": size[1]})
    page.errors, page.posts = [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)

    def observations(route):
        ids = route.request.url.split("id=")[1].split("&")[0].split(",")
        results = [
            {
                "id": int(i),
                "quality_grade": "needs_id",
                "photos": [{"url": f"https://static.inaturalist.org/photos/{i}/square.jpg"}],
                "taxon": {"id": 3, "name": "Aves", "preferred_common_name": "Birds"},
            }
            for i in ids
        ]
        route.fulfill(json={"results": results}, headers={"access-control-allow-origin": "*"})

    def identifications(route):
        cors = {
            "access-control-allow-origin": "*",
            "access-control-allow-headers": "*",
            "access-control-allow-methods": "*",
        }
        if route.request.method == "POST":
            page.posts.append(json.loads(route.request.post_data))
        route.fulfill(json={"id": 555}, headers=cors)

    page.route("https://api.inaturalist.org/v1/observations*", observations)
    page.route("https://api.inaturalist.org/v1/identifications", identifications)
    if signed_in:
        user = json.dumps({"jwt": "test-token", "user": {"id": 7, "login": "me"}})
        page.add_init_script(f"localStorage.setItem('wtid-inat', {json.dumps(user)})")
    page.goto(f"{base}/identify.html{hash_}")
    page.wait_for_function(READY)
    return page


def served(page):
    return page.evaluate("JSON.parse(localStorage.getItem('wtid-study-log')||'[]')")


def cards(page):
    page.wait_for_function("document.querySelectorAll('#sgrid .card img').length>0")
    return sorted(
        int(i) for i in page.eval_on_selector_all("#sgrid .card", "l=>l.map(c=>c.dataset.id)")
    )


def test_lvl_b_opens_the_batches_and_next_batch_serves_each_in_turn(browser, site):
    base, lists = site
    page = open_batches(browser, base)
    assert page.evaluate("document.body.classList.contains('bt')")
    assert page.is_visible("#study") and not page.is_visible("#panel")
    assert page.is_disabled("#snext") and served(page) == []
    page.click(".gpick[data-g=Aves]")
    batches = [b for label in lists.values() for b in label["Aves"]]
    seen = []
    for k in range(1, 4):
        if k > 1:
            page.click("#snext")
        got = cards(page)
        assert got in [sorted(b) for b in batches] and got not in seen
        seen.append(got)
        assert page.text_content("#sprog") == f"Batch {k}"
        log = served(page)
        assert len(log) == k and sorted(log[-1]["ids"]) == got
        assert {log[-1]["group"], log[-1]["day"], log[-1]["build"]} == {"Aves", "2026-09-01", "b1"}
    assert page.is_disabled("#snext") and page.is_visible("#sdone")
    assert page.get_attribute("a[href='terms.html#study']", "target") == "_blank"
    text = page.inner_text("body").lower()
    assert not [w for w in WORDS if w in text]
    assert page.errors == []


def test_download_my_batches_leaves_out_which_list_a_batch_came_from(browser, site):
    page = open_batches(browser, site[0])
    page.click(".gpick[data-g=Aves]")
    ids = cards(page)
    assert "label" in served(page)[0]
    with page.expect_download() as got:
        page.evaluate("document.getElementById('sexport').click()")
    [batch] = json.loads(Path(got.value.path()).read_text())
    assert sorted(batch["ids"]) == ids and batch["group"] == "Aves" and batch["build"] == "b1"
    assert "label" not in batch
    assert page.errors == []


def test_the_batches_never_read_the_pool(browser, site):
    """The pool is 68 MB for Canada: a phone on a trail opens Batches without it."""
    base, _ = site
    page = browser.new_page()
    asked = []
    page.on("request", lambda r: asked.append(r.url))
    eb.stub_inat(page, None)
    page.goto(f"{base}/identify.html#lvl=b")
    page.wait_for_function("document.querySelectorAll('#sgroup option').length>1")
    page.click(".gpick[data-g=Aves]")
    page.wait_for_selector("#sgrid .card .ph img")
    page.wait_for_timeout(2500)  # the levels start the bulk 2 s in at the latest
    assert not [u for u in asked if eb.POOL_FILE.search(u) or "taxa." in u.split("/")[-1]]
    assert not page.evaluate("!!window.__identify")
    # the panel still sets the record beside its taxon's reference photos, asked of iNaturalist
    page.click("#sgrid .card .ph")
    page.wait_for_selector("#cpanel .cpref h3")
    assert page.locator("#cpanel .cpref").first.inner_text().startswith("Label")
    assert "→" not in page.inner_text("#cphead")
    assert not page.is_visible(".cplike") and not page.is_visible(".cpmap")
    # the open record is in the address: a reload stays in Batches and opens it again
    assert "record=" in page.url
    page.reload()
    page.wait_for_selector("#cpanel:not([hidden]) #cpobs img")
    assert page.evaluate("document.body.classList.contains('bt')")


def test_a_new_build_says_so_in_french(browser, site):
    base, _ = site
    page = open_batches(browser, base)
    page.click(".gpick[data-g=Aves]")
    cards(page)
    page.evaluate(
        "(()=>{const k='what-to-id-rotation',s=JSON.parse(localStorage[k]);"
        "s.build='older';localStorage[k]=JSON.stringify(s)})()"
    )
    page.goto(f"{base}/identify.html?lang=fr#lvl=b")
    cards(page)
    assert page.text_content("#sprog") == "Nouveaux lots aujourd'hui. Lot 1"
    assert page.errors == []


def test_the_default_is_easy_confirms_and_the_mode_control_has_no_batches(browser, site):
    base, _ = site
    page = open_batches(browser, base, "")
    assert not page.evaluate("document.body.classList.contains('bt')")
    assert page.evaluate("__identify.level()") == 1
    page.wait_for_selector("#grid .card")  # cards at once, no group to pick
    assert [t.get_attribute("id") for t in page.get_by_role("tab").all()][0] == "tab1"
    assert page.locator("#tabb").count() == 0
    assert served(page) == []
    assert page.errors == []


def test_the_batches_hide_all_needing_id(browser, site):
    base, _ = site
    page = open_batches(browser, base)
    assert page.evaluate("document.body.classList.contains('bt')")
    assert page.is_hidden("#tab6")
    assert "All needing ID" not in page.inner_text("body")
    assert page.errors == []


def test_a_card_that_failed_to_load_does_not_also_say_loading(browser, site):
    page = open_batches(browser, site[0])
    fail = {"on": True}
    page.route(
        "https://api.inaturalist.org/v1/observations*",
        lambda r: (
            r.fulfill(status=503, headers={"access-control-allow-origin": "*"})
            if fail["on"]
            else r.fallback()
        ),
    )
    page.click(".gpick[data-g=Aves]")
    page.wait_for_selector("#sgrid .card .ph.bad button")
    assert "Photo unavailable" in page.inner_text("#sgrid")
    assert "Loading" not in page.inner_text("#sgrid")
    fail["on"] = False
    page.locator("#sgrid .card .ph.bad button").first.click()
    cards(page)
    assert "Aves" in page.inner_text("#sgrid .card .face") and page.errors == []


def test_a_record_link_opens_the_levels_not_the_batches(browser, site):
    base, lists = site
    page = open_batches(browser, base, f"#record={lists['A']['Aves'][0][0]}")
    assert not page.evaluate("document.body.classList.contains('bt')")
    assert page.is_visible("#panel") and not page.is_visible("#study")
    assert page.errors == []


def test_signed_in_agree_posts_the_id_and_lands_in_the_trace(browser, site):
    base, _ = site
    page = open_batches(browser, base, signed_in=True)
    page.click(".gpick[data-g=Aves]")
    first = cards(page)[0]
    ib.panel(page, page.locator(f"#sgrid .card[data-id='{first}']"))
    page.locator("#cpdet .act", has_text="Agree").click()
    page.wait_for_function(
        "[...document.querySelectorAll('.act')].some(b=>b.textContent==='Posted')"
    )
    assert page.posts == [{"identification": {"observation_id": first, "taxon_id": 3}}]
    posts = [p for entry in served(page) for p in entry.get("posts", [])]
    assert [(p["id"], p["taxon"], p["user"]) for p in posts] == [(first, 3, 7)]
    assert "test-token" not in page.evaluate("localStorage.getItem('wtid-study-log')")
    assert page.errors == []


def test_signed_in_agree_adds_the_observation_to_the_project(browser, project_site):
    page = open_batches(browser, project_site, signed_in=True)
    adds = []

    def add(route):
        if route.request.method == "POST":
            adds.append(json.loads(route.request.post_data))
        cors = {
            "access-control-allow-origin": "*",
            "access-control-allow-headers": "*",
            "access-control-allow-methods": "*",
        }
        route.fulfill(json={}, headers=cors)

    page.route("https://api.inaturalist.org/v1/projects/via/add", add)
    page.click(".gpick[data-g=Aves]")
    first = cards(page)[0]
    ib.panel(page, page.locator(f"#sgrid .card[data-id='{first}']"))
    page.locator("#cpdet .act", has_text="Agree").click()
    page.wait_for_function("(sessionStorage.getItem('wtid-inat-filed')||'').includes('\"in\":1')")
    assert page.posts == [{"identification": {"observation_id": first, "taxon_id": 3}}]
    assert adds == [{"observation_id": first}]
    assert page.errors == []


def test_the_search_suggestions_are_hidden_in_the_batches(browser, site):
    base, _ = site
    page = open_batches(browser, base)
    urls = []
    page.route(
        "https://api.inaturalist.org/v1/observations/identifiers*",
        lambda r: (urls.append(r.request.url), r.abort()),
    )
    page.wait_for_selector("body.bt")
    page.wait_for_timeout(300)
    assert page.locator(".sg:visible").count() == 0 and urls == []  # no top identifiers either


def test_batches_show_no_clear_filters(browser, site):
    base, _ = site
    page = open_batches(browser, base, "#lvl=b&months=6")
    assert page.locator("#fclear").count() == 1 and page.locator("#fclear").is_hidden()


def test_the_batches_line_says_who_ids_post_as_and_the_header_signs_in(browser, keyed_site):
    page = open_batches(browser, keyed_site)
    assert page.inner_text("#study .sin") == "Sign in to add IDs from here."
    assert page.text_content(".appbar #acct button") == "Sign in with iNaturalist"
    assert page.locator("button", has_text="Sign in").count() == 1
    page = open_batches(browser, keyed_site, signed_in=True)
    line = page.inner_text("#study .sin")
    assert line.startswith("IDs you add here are posted as me on iNaturalist.")
    assert line.endswith("See replies to your IDs")
    assert page.inner_text("#acct summary") == "me"


def test_a_long_login_fits_a_phone_header_and_its_menu_stays_on_screen(browser, project_site):
    login = "a_very_long_login_name_indeed"
    page = open_batches(browser, project_site, size=(320, 700))
    user = json.dumps({"jwt": "t", "user": {"id": 7, "login": login}})
    page.add_init_script(
        f"localStorage.setItem('wtid-inat', {json.dumps(user)});"
        "sessionStorage.setItem('wtid-inat-n', '12')"
    )
    page.reload()
    page.wait_for_function(READY)
    assert page.inner_text("#acct summary").startswith(login)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click("#acct summary")
    box = page.locator("#acct .acctp").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 320 and page.errors == []


def test_the_sign_in_line_counts_unseen_replies_and_drops_them_at_sign_out(browser, keyed_site):
    page = open_batches(browser, keyed_site, signed_in=True)
    reply = {
        "id": 5,
        "user": {"id": 8, "login": "them"},
        "identifications": [
            {
                "user": {"id": 7, "login": "me"},
                "created_at": "2026-05-01T00:00:00Z",
                "current": True,
            }
        ],
        "comments": [
            {"user": {"id": 9, "login": "bob"}, "created_at": "2026-05-02T00:00:00Z", "body": "hi"}
        ],
    }
    page.route(
        "https://api.inaturalist.org/v2/observations?*",
        lambda r: r.fulfill(
            json={"results": [reply]}, headers={"access-control-allow-origin": "*"}
        ),
    )
    page.evaluate("sessionStorage.clear()")  # the first load's answer: no replies
    page.reload()
    page.wait_for_selector("#study .sin a.new")
    assert page.inner_text("#study .sin a.new") == "1 new reply to your IDs"
    assert page.locator("#rep").is_hidden()  # its button opens the Who panel, which Batches hides
    page.route("https://www.inaturalist.org/**", lambda r: r.fulfill(body="home"))
    page.click("#study .sin a.new")  # seen once opened
    page.wait_for_function("!document.querySelector('#study .sin a.new')")
    assert page.inner_text("#study .sin a") == "See replies to your IDs"
    page.click("#acct summary")
    page.click("#acct .acctp button")
    page.wait_for_function("!document.querySelector('#study .sin a')")
    assert "Sign in to add IDs" in page.inner_text("#study .sin")
    assert page.locator("#rep").is_hidden()


def test_the_main_view_offers_sign_in_and_the_panel_asks_to_sign_in(browser, keyed_site):
    page = open_batches(browser, keyed_site, hash_="", size=(1300, 900))
    assert page.text_content("#acct button") == "Sign in with iNaturalist"
    page.wait_for_function("document.querySelectorAll('#grid .card img').length>0")
    page.click("#grid .card .ph")
    page.wait_for_selector("#cpa:not([hidden])")
    assert page.inner_text("#cpa") == "Sign in to agree" and page.errors == []


def test_a_framed_page_keeps_only_the_account_of_its_header(browser, keyed_site):
    page = open_batches(browser, keyed_site, hash_="?embed=1", size=(1300, 900))
    page.wait_for_selector("#acct summary")
    assert page.is_visible("#acct summary") and not page.is_visible(".appbar .site-brand")
    assert not page.is_visible(".appbar .hm") and page.errors == []


def test_a_signed_in_panel_agrees_with_a(browser, keyed_site):
    page = open_batches(browser, keyed_site, hash_="", signed_in=True, size=(1300, 900))
    assert page.inner_text("#acct summary") == "me"
    page.wait_for_function("document.querySelectorAll('#grid .card .acts').length>0")
    page.click("#grid .card:has(.acts) .ph")
    page.wait_for_function("(document.querySelector('#cpa')||{}).textContent==='Agree (a)'")
    page.keyboard.press("a")
    page.wait_for_function("document.querySelector('#cpa').textContent==='Posted'")
    assert page.is_disabled("#cpa") and len(page.posts) == 1
    page.focus("#cpo")
    seen = set()
    for _ in range(40):  # Tab passes the disabled Agree both ways
        page.keyboard.press("Shift+Tab")
        seen.add(page.evaluate("document.activeElement.id"))
    assert {"cps", "cpx", "cpo"} <= seen
    assert page.posts[0]["identification"]["taxon_id"] == 3 and page.errors == []


def test_typing_in_add_id_keeps_the_look_alikes_in_place(browser, keyed_site):
    page = open_batches(browser, keyed_site, hash_="", signed_in=True, size=(820, 560))
    hit = {"id": 12716, "name": "Turdus", "rank": "genus"}
    page.route(
        "https://api.inaturalist.org/v1/taxa/autocomplete*",
        lambda r: r.fulfill(json={"results": [hit]}, headers={"access-control-allow-origin": "*"}),
    )
    page.wait_for_function("document.querySelectorAll('#grid .card .acts').length>0")
    page.click("#grid .card:has(.acts) .ph")
    page.wait_for_selector("#cpid input")
    top = "document.querySelector('#cpanel').scrollTop"
    page.wait_for_function(f"({top} = 200, {top} === 200)")  # long enough to scroll
    page.keyboard.press("/")
    page.keyboard.type("turdus")
    page.wait_for_selector("#cpid li[role=option]")
    assert page.evaluate(top) == 200
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    page.evaluate("document.querySelector('#cpid textarea').focus({preventScroll: true})")
    page.keyboard.type("bill shape")
    assert page.input_value("#cpid textarea") == "bill shape"
    page.wait_for_timeout(100)
    assert page.evaluate(top) == 200


def test_the_panel_posts_any_taxon_typed_in_add_id(browser, keyed_site):
    page = open_batches(browser, keyed_site, hash_="", signed_in=True, size=(1300, 900))
    cors = {"access-control-allow-origin": "*"}
    hits = [
        {
            "id": 12727,
            "name": "Turdus migratorius",
            "rank": "species",
            "preferred_common_name": "American Robin",
        },
        {"id": 12716, "name": "Turdus", "rank": "genus"},
    ]
    page.route(
        "https://api.inaturalist.org/v1/taxa/autocomplete*",
        lambda r: r.fulfill(json={"results": hits}, headers=cors),
    )
    page.wait_for_function("document.querySelectorAll('#grid .card .acts').length>0")
    page.click("#grid .card:has(.acts) .ph")
    cv = {
        "common_ancestor": {"taxon": {"id": 7823, "name": "Turdidae", "rank": "family"}},
        "results": [
            {
                "vision_score": 90,
                "frequency_score": 1,
                "taxon": hits[0] | {"default_photo": {"square_url": "data:,"}},
            }
        ],
    }
    page.route(
        "https://api.inaturalist.org/v1/computervision/score_observation/*",
        lambda r: r.fulfill(json=cv, headers=cors),
    )
    robin = {"id": 12727, "name": "Turdus migratorius", "preferred_common_name": "American Robin"}
    page.route(
        "https://api.inaturalist.org/v1/observations/*?fields=*",
        lambda r: r.fulfill(
            json={"results": [{"taxon": robin | {"ancestor_ids": [1, 12716, 12727]}}]}, headers=cors
        ),
    )
    page.wait_for_selector("#cpid input")
    assert not page.is_visible("#cpid .idgo") and not page.is_visible("#cpid .iddq")  # until a pick
    page.keyboard.press("/")
    assert page.evaluate("document.activeElement.matches('#cpid input')")
    page.wait_for_selector("#cpid li.idhd")
    assert page.inner_text("#cpid li.idhd") == "Pretty sure this is in the family:"
    assert "Visually similar / Expected nearby" in page.inner_text("#cpid ul")
    page.keyboard.type("turdus")
    page.wait_for_selector("#cpid li[role=option]")
    assert page.get_attribute("#cpid input", "aria-expanded") == "true"
    page.keyboard.press("ArrowDown")
    page.keyboard.press("j")  # a letter goes to the box, not to the panel's next card
    with page.expect_response(
        "**/taxa/autocomplete*q=turdus"
    ):  # the relist resets the choice, so wait for it
        page.keyboard.press("Backspace")
    page.wait_for_selector("#cpid li[aria-selected=true]")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")  # chooses, as on iNaturalist: nothing posts before Suggest ID
    page.wait_for_selector("#cpid .idch li")
    assert "Turdus" in page.inner_text("#cpid .idch") and not page.posts
    page.keyboard.press("Escape")  # back to the search, still nothing posted
    assert page.is_visible("#cpid input") and not page.posts
    page.keyboard.press("Enter")
    # Turdus is coarser than the observation's American Robin, so iNaturalist's question shows
    page.wait_for_selector("#cpid .iddq:not([hidden])")
    assert (
        page.inner_text("#cpid .iddq legend")
        == "Is the evidence enough to confirm this is American Robin?"
    )
    page.click("#cpid .iddq label:nth-of-type(2)")
    page.fill("#cpid textarea", "Spotted breast")
    page.click("#cpid .idgo")
    page.wait_for_function(
        "document.querySelector('#cpid .idpm').textContent.startsWith('Posted Turdus')"
    )
    ident = page.posts[-1]["identification"]
    assert (
        ident["taxon_id"] == 12716
        and ident["body"] == "Spotted breast"
        and ident["disagreement"] is True
    )
    withdrawn = []
    page.route(
        "https://api.inaturalist.org/v1/identifications/555",
        lambda r: (
            withdrawn.append(json.loads(r.request.post_data)),
            r.fulfill(json={}, headers=cors),
        ),
    )
    page.click("#cpid .idpm button")
    page.wait_for_function("document.querySelector('#cpid .idpm').textContent==='Withdrew Turdus'")
    assert withdrawn == [{"identification": {"current": False}}] and page.errors == []


def test_a_cancelled_sign_in_returns_and_says_so_once(browser, keyed_site):
    page = open_batches(browser, keyed_site, hash_="")
    back = f"{keyed_site}/identify.html#tab=all"
    flow = json.dumps({"verifier": "v", "state": "s", "back": back})
    page.evaluate(f"sessionStorage.setItem('wtid-inat-flow', {json.dumps(flow)})")
    page.goto(f"{keyed_site}/identify.html?error=access_denied&state=s")
    page.wait_for_selector("#acct .acctn")
    assert page.url == back and page.inner_text("#acct .acctn") == "Sign in cancelled."
    page.reload()
    page.wait_for_selector("#acct summary")
    assert page.locator("#acct .acctn").count() == 0 and page.errors == []


def test_a_card_the_viewer_already_identified_says_so_instead_of_agree(browser, keyed_site):
    page = open_batches(browser, keyed_site, hash_="", signed_in=True, size=(1300, 900))

    def observations(route):
        ids = route.request.url.split("id=")[1].split("&")[0].split(",")
        mine = {"current": True, "user": {"id": 7}, "taxon": {"id": 3}}
        results = [
            {
                "id": int(i),
                "quality_grade": "needs_id",
                "photos": [{"url": f"https://static.inaturalist.org/photos/{i}/square.jpg"}],
                "taxon": {"id": 3, "name": "Aves"},
                "identifications": [mine],
            }
            for i in ids
        ]
        route.fulfill(json={"results": results}, headers={"access-control-allow-origin": "*"})

    page.route("https://api.inaturalist.org/v1/observations*", observations)
    page.reload()
    page.wait_for_function("document.querySelectorAll('#grid .card .acts .act').length>0")
    assert page.text_content("#grid .card .acts .act") == "Your ID"
    assert page.is_disabled("#grid .card .acts .act") and not page.posts


def test_the_account_stays_in_view_beside_the_open_panel(browser, keyed_site):
    page = open_batches(browser, keyed_site, hash_="", signed_in=True, size=(1300, 900))
    page.wait_for_selector("#grid .card")
    page.click("#grid .card .ph")
    page.wait_for_selector("body.cpon")
    page.evaluate("scrollTo(0, 0)")
    acct, panel = (page.locator(s).bounding_box() for s in ("#acct", "#cpanel"))
    assert acct["x"] + acct["width"] <= panel["x"]
    # the page links fold into Menu beside it, and open inside the page's column
    assert page.is_visible("#hmbtn") and not page.is_visible("#hmenu")
    page.click("#hmbtn")
    menu = page.locator("#hmenu").bounding_box()
    assert menu["x"] >= 0 and menu["x"] + menu["width"] <= panel["x"]
    page.keyboard.press("Escape")
    page.set_viewport_size({"width": 2020, "height": 1000})  # room for the row again
    assert page.is_visible("#hmenu") and not page.is_visible("#hmbtn")
    row, panel = (page.locator(s).bounding_box() for s in ("#hmenu", "#cpanel"))
    assert row["x"] + row["width"] <= panel["x"]


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_the_page_links_never_squeeze_the_site_name(browser, keyed_site, lang):
    page = browser.new_page()
    eb.stub_inat(page, None)
    page.goto(f"{keyed_site}/identify.html?lang={lang}#lvl=b")
    page.wait_for_selector("#acct .acctb")
    for width in (390, 900, 1000, 1099, 1100, 1280, 1440, 1920):
        page.set_viewport_size({"width": width, "height": 700})
        name, acct = (page.locator(s).bounding_box() for s in (".site-brand", "#acct"))
        assert name["x"] + name["width"] <= acct["x"], width
        assert page.locator(".appbar").bounding_box()["height"] < 100, width
        assert page.is_visible("#hmbtn") == (width < 1100), width


def test_names_stay_hidden_until_asked_for_and_agree_waits_too(browser, keyed_site):
    page = open_batches(browser, keyed_site, hash_="", signed_in=True, size=(1300, 900))
    page.wait_for_selector("#grid .card:has(.acts)")
    page.click("#setb")
    page.check("#blind")
    page.keyboard.press("Escape")
    assert not page.is_visible("#grid .card .title")
    alt = "#grid .card:has(.acts) .ph img"
    page.wait_for_selector(alt)
    assert page.get_attribute(alt, "alt") == "Photo of this record"  # nor in the alt text
    shown = "[...document.querySelectorAll('#grid .card .car :is(.cmp figure, .run, .cap, .tag)')]"
    assert page.evaluate(shown + ".filter(e => e.getClientRects().length).length") == 0
    page.click("#grid .card:has(.acts) .ph")
    page.wait_for_selector("#cprev", state="visible")
    assert not page.is_visible("#cphead") and not page.is_visible("#cpa")
    page.keyboard.press("a")  # the Agree key posts nothing while the name is hidden
    page.wait_for_timeout(300)
    assert not page.posts
    page.keyboard.press("r")
    page.wait_for_selector("#cpa", state="visible")
    assert page.is_visible("#cphead") and page.is_visible("#grid .card.cur .title")
    assert not page.is_visible("#cprev")
    assert page.get_attribute("#grid .card.cur .ph img", "alt") != "Photo of this record"
    page.reload()
    page.wait_for_selector("#grid .card .ph img")
    assert page.get_attribute("#grid .card .ph img", "alt") == "Photo of this record"
    assert page.is_checked("#blind") and not page.is_visible("#grid .card .title")


def test_a_copy_on_another_site_does_not_send_the_viewer_away_to_sign_in(browser, keyed_site):
    page = open_batches(browser, keyed_site, hash_="")
    here = page.url
    page.click("#acct summary")
    page.click("#acct button")
    page.wait_for_selector("#acct .acctn")
    said = "Sign in works on id.openbiodiversity.ca only. This is a preview copy."
    assert page.inner_text("#acct .acctn") == said and page.url == here and page.errors == []


@pytest.fixture(scope="module")
def nomap_site(tmp_path_factory, monkeypatch_module):
    """The Canada build: a study and the page, no map, pool shards or levels."""
    root = tmp_path_factory.mktemp("nomap-site")
    study = {"build": "b1", "day": "2026-09-01", "names": {"Aves": "Birds (Aves)"}}
    study["lists"] = {"A": {"Aves": [[11, 12], [13]]}}
    (root / "study.json").write_text(json.dumps(study))
    monkeypatch_module.setattr(page_identify, "PLACE_ID", 6712)
    page_identify.build(root, study=root / "study.json")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(scope="module")
def monkeypatch_module():
    with pytest.MonkeyPatch.context() as mp:
        yield mp


def test_without_a_map_the_page_opens_on_batches_with_no_level_tabs(browser, nomap_site):
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    eb.stub_inat(page, None)
    page.goto(f"{nomap_site}/identify.html")
    page.wait_for_function("document.querySelectorAll('#sgroup option').length>1")
    assert page.evaluate("document.body.classList.contains('bt')")
    assert page.is_visible("#study") and not page.is_visible("#tabs")
    assert not page.locator("#intro").count() and "Batches only" not in page.inner_text("main")
    assert "Could not" not in page.inner_text("#status")
    page.click(".gpick[data-g=Aves]")
    page.wait_for_function("document.querySelectorAll('#sgrid .card').length>0")
    assert page.evaluate("Object.keys(localStorage).some(k=>k==='what-to-id-rotation-ca')")
    assert not page.evaluate("localStorage.getItem('what-to-id-rotation')")
    assert errors == []


def test_without_a_map_a_card_opens_the_panel_and_a_record_link_opens_its_card(browser, nomap_site):
    page = browser.new_page()
    eb.stub_inat(page, None)
    page.goto(f"{nomap_site}/identify.html?lang=fr")
    page.wait_for_function("document.querySelectorAll('#sgroup option').length>1")
    page.click(".gpick[data-g=Aves]")
    page.wait_for_selector("#sgrid .card .ph img")
    assert page.get_attribute("#sgrid .card .wshare", "title") == "Copier le lien"
    label = page.get_attribute("#sgrid .card .wshare", "aria-label")
    assert label == "Copier un lien vers cette observation"
    page.focus("#sgrid .card")
    page.keyboard.press("Enter")
    page.wait_for_selector("#cpanel:not([hidden]) #cpobs img")
    # the way to iNaturalist and the look-alikes, and no link to the photo search
    assert page.is_visible("#cpo") and page.is_visible(".cpr") and not page.is_visible(".cplike")
    assert page.inner_text("#cphead").startswith("Taxon 1")
    # the address keeps the open record (#record=<id>): a reload opens on it, in its batch
    head, n = page.inner_text("#cphead"), page.locator("#sgrid .card").count()
    page.reload()
    page.wait_for_selector("#cpanel:not([hidden]) #cpobs img")
    assert page.inner_text("#cphead") == head and page.locator("#sgrid .card").count() == n
    # and a copied link opens a record no batch of that browser holds
    other = browser.new_page()
    eb.stub_inat(other, None)
    other.goto(f"{nomap_site}/identify.html?lang=en#record=99")
    other.wait_for_selector("#cpanel:not([hidden]) #cpobs img")
    assert other.inner_text("#cphead") == "Taxon 99"
    assert other.locator("#sgrid .card").count() == 1 and other.is_visible("#spick")


def test_empty_batches_screen_hints_and_the_group_list_follows_the_language(browser, nomap_site):
    page = browser.new_page()
    eb.stub_inat(page, None)
    page.goto(f"{nomap_site}/identify.html?lang=en")
    page.wait_for_function("document.querySelectorAll('#sgroup option').length>1")
    assert page.inner_text("#sgroup option >> nth=0") == "Pick a group"
    page.goto(f"{nomap_site}/identify.html?lang=fr")
    page.wait_for_function("document.querySelectorAll('#sgroup option').length>1")
    assert page.eval_on_selector_all("#sgroup option", "o=>o.map(x=>x.textContent)") == [
        "Choisir un groupe",
        "Oiseaux (Aves)",
    ]
    assert page.inner_text("#spick .gpick") == "Oiseaux (Aves)" and not page.is_visible("#sgroup")
    page.click(
        "#spick .gpick"
    )  # the buttons give way to the list, which holds the pick and the focus
    page.wait_for_selector("#sgrid .card")
    assert not page.is_visible("#spick") and page.input_value("#sgroup") == "Aves"
    assert page.evaluate("document.activeElement.matches('#sgrid .card')")
    page.select_option("#sgroup", "")  # and come back when it is cleared
    assert page.is_visible("#spick") and page.locator("#sgrid .card").count() == 0


def test_batches_shows_only_its_own_controls_and_keeps_them_in_reach(browser, site):
    page = open_batches(browser, site[0], size=(390, 844))
    page.click(".gpick[data-g=Aves]")
    page.wait_for_selector("#sgrid .card")
    for sel in ("#cats", "#mix", "#bar", "#tabs"):  # the level filters do nothing to a batch
        assert not page.is_visible(sel), sel
    first = page.locator("#sgrid .card").first.bounding_box()
    assert page.locator("#sall").bounding_box()["y"] < first["y"]
    page.add_style_tag(content="#sgrid{padding-bottom:3000px}")
    page.evaluate("scrollTo(0, 2000)")
    for sel in ("#sall", "#snext"):
        assert 0 <= page.locator(sel).bounding_box()["y"] < 200, sel
    assert page.errors == []


def test_a_busy_inaturalist_is_said_once_and_asked_again_for_all_cards(browser, site):
    page = open_batches(browser, site[0])
    page.click(".gpick[data-g=Aves]")
    cards(page)
    asked = []

    def busy(route):
        asked.append(route.request.url)
        if len(asked) == 1:
            route.fulfill(status=429, headers={"access-control-allow-origin": "*"})
        else:
            route.fallback()

    page.route("https://api.inaturalist.org/v1/observations*", busy)
    page.add_init_script("var T0=setTimeout;setTimeout=(f,ms)=>T0(f,ms>=1e4&&ms<=2e4?1500:ms)")
    page.reload()
    page.wait_for_selector("#sgrid .ph.bad")
    assert page.inner_text("#serr").startswith("Could not load the photos. Trying again in ")
    assert (
        page.locator("#sgrid .hl i").count() == 0
    )  # italics are species names, which stay untranslated
    cards(page)
    page.wait_for_function("!document.querySelector('#sgrid .ph.bad')")
    assert len(asked) == 2 and page.inner_text("#serr") == "" and page.errors == []


@pytest.mark.parametrize("filters", ["", "&groups=Aves"])
def test_the_site_name_leads_from_the_batches_to_the_levels(browser, site, filters):
    page = open_batches(browser, site[0], "#lvl=b" + filters)
    page.route(
        "**/index.html*", lambda r: r.fulfill(response=page.request.get(f"{site[0]}/identify.html"))
    )
    for _ in range(2):  # from identify.html, then from index.html itself
        page.wait_for_function("document.body.classList.contains('bt')")
        page.wait_for_function(
            "!document.querySelector('.site-brand').getAttribute('href').includes('lvl=b')"
        )
        page.locator(".site-brand").click()
        page.wait_for_function(f"!document.body.classList.contains('bt') && {eb.POOL}")
        assert page.is_visible("#panel") and filters[1:] in page.url
        page.go_back()
        page.wait_for_function("document.body.classList.contains('bt')")
        page.goto(f"{site[0]}/index.html#lvl=b{filters}")
    assert page.errors == []
