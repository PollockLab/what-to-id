"""Posting an iNaturalist ID from the Pollination page's insect cards, with Identify's sign in"""

import base64
import json

import pytest

from what_to_id import page_eating, page_identify

from . import test_embeddings_browser as eb
from .foodweb_page import META, OBS, open_page, serve
from .test_pollination_page import POLLEN, POLLEN_OBS

browser = eb.browser
SESSION = {"jwt": "jwt", "user": {"id": 9, "login": "tester"}}
SIGNED_IN = f"localStorage.setItem('wtid-inat', '{json.dumps(SESSION)}')"


def config(html):
    return json.loads(html.split("var EATING_CONFIG=", 1)[1].split(";</script>", 1)[0])


def test_both_pages_carry_the_oauth_config_and_script():
    want = {"client": page_identify.INAT_CLIENT_ID, "redirect": page_identify.INAT_REDIRECT}
    want["project"] = page_identify.INAT_PROJECT
    for html in (page_eating.render(kind="pollination"), page_eating.render()):
        assert config(html)["oauth"] == want
        assert "var IdentifyInat=" in html


def built(tmp_path_factory, project):
    root = tmp_path_factory.mktemp("pollination-post")
    for name, data in (
        (page_eating.OBS_FILE, OBS),
        (page_eating.METAWEB_FILE, META),
        (page_eating.POLLINATION_OBS, POLLEN_OBS),
        (page_eating.POLLINATION_METAWEB, POLLEN),
    ):
        (root / name).write_text(json.dumps(data))
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(page_identify, "INAT_CLIENT_ID", "test-client")
        mp.setattr(page_identify, "INAT_PROJECT", project)
        assert page_eating.build(root)
    return next(serve(root, "pollination.html"))


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    return built(tmp_path_factory, {})


@pytest.fixture(scope="module")
def project_site(tmp_path_factory):
    return built(tmp_path_factory, {"id": "via", "title": "Open Biodiversity IDs"})


def mock_inat(page, posts):
    def ids(route):
        posts.append(json.loads(route.request.post_data))
        route.fulfill(json={"id": 1})

    page.route("https://api.inaturalist.org/v1/identifications", ids)
    # the Add ID box asks for these; unmocked, the test token would get iNaturalist's real 401
    for path in ("computervision/**", "observations/*"):
        page.route(
            f"https://api.inaturalist.org/v1/{path}", lambda r: r.fulfill(json={"results": []})
        )
    page.route(
        "https://api.inaturalist.org/v1/taxa?*",
        lambda r: r.fulfill(json={"results": [{"id": 52775, "name": "Bombus vosnesenskii"}]}),
    )


def test_signed_out_the_header_offers_sign_in_and_cards_keep_the_links(browser, site):
    page = open_page(browser, site + "#q=does&x=Bombus%20mixtus&y=Rosa")
    page.wait_for_function("document.querySelectorAll('#cards > li').length > 0")
    card = page.locator("#cards > li").first
    assert card.locator("a.open").inner_text() == "Open on iNaturalist"
    assert page.text_content("#acct button") == "Sign in with iNaturalist"
    assert card.locator("button.lnk", has_text="Sign in").count() == 0
    assert card.locator(".post").count() == 0 and page.errors == []


def test_a_narrow_card_posts_the_species_once(browser, site):
    page = open_page(browser, site, init=SIGNED_IN)
    posts = []
    mock_inat(page, posts)
    page.wait_for_function("document.querySelectorAll('#cards > li').length > 0")
    card = page.locator("#cards > li", has_text="Likely visitors of White Clover")
    assert card.get_by_role("button", name="Withdraw", exact=True).count() == 0
    b = card.locator(".lk li").first.locator(".post")
    assert b.inner_text() == "Post ID"
    b.click()  # the first click only arms; leaving the button disarms it
    assert b.inner_text() == "Confirm: post to iNaturalist" and posts == []
    b.blur()
    assert b.inner_text() == "Post ID" and posts == []
    b.click()
    b.click()
    page.wait_for_function(
        "[...document.querySelectorAll('.post')].some(b => b.textContent === 'Posted')"
    )
    assert b.is_disabled()
    b.click(force=True)
    page.wait_for_timeout(200)
    assert posts == [{"identification": {"observation_id": 1, "taxon_id": 52775}}]
    assert page.errors == []


def test_a_name_two_taxa_share_posts_nothing(browser, site):
    page = open_page(browser, site, init=SIGNED_IN)
    posts = []
    mock_inat(page, posts)
    twins = [{"id": 52775, "name": "Bombus vosnesenskii"}, {"id": 1, "name": "Bombus vosnesenskii"}]
    page.route(
        "https://api.inaturalist.org/v1/taxa?*", lambda r: r.fulfill(json={"results": twins})
    )
    page.wait_for_function("document.querySelectorAll('#cards > li').length > 0")
    card = page.locator("#cards > li", has_text="Likely visitors of White Clover")
    b = card.locator(".lk li").first.locator(".post")
    b.click()
    b.click()
    page.wait_for_function(
        "document.querySelector('.lk .post').textContent.startsWith('Not posted')"
    )
    assert posts == [] and not b.is_disabled() and page.errors == []


def test_a_confirm_card_agrees_with_its_taxon(browser, site):
    page = open_page(browser, site + "#q=does&x=Bombus%20mixtus&y=Rosa", init=SIGNED_IN)
    posts = []
    mock_inat(page, posts)
    page.wait_for_function("document.querySelectorAll('#cards > li').length > 0")
    card = page.locator("#cards > li").first
    assert card.locator("a.open").inner_text() == "Open on iNaturalist"
    card.locator(".post", has_text="Agree").click()
    card.locator(".post", has_text="Confirm").click()
    page.wait_for_function("document.querySelector('.post').textContent === 'Posted'")
    assert posts == [{"identification": {"observation_id": 4, "taxon_id": 4}}]


def food_web(browser, site, init=None):
    page = open_page(browser, site.replace("pollination.html", "predation.html"), init=init)
    page.wait_for_function("document.querySelectorAll('#cards > li').length > 0")
    return page


def test_food_web_signs_in_once_in_the_header_not_on_each_card(browser, site):
    page = food_web(browser, site)
    card = page.locator("#cards > li").first
    assert page.locator("button", has_text="Sign in").count() == 1
    assert page.text_content(".site-shell #acct button") == "Sign in with iNaturalist"
    assert not card.locator(".idpick").is_visible()
    assert card.locator(".post").count() == 0 and page.errors == []


def test_the_header_counts_ids_posted_in_this_tab_and_signs_out(browser, site):
    page = food_web(browser, site, init=SIGNED_IN)
    posts = []
    mock_inat(page, posts)
    assert page.inner_text("#acct summary") == "tester"
    page.evaluate("IdentifyInat(EATING_CONFIG.oauth).identify(5,3)")
    page.wait_for_selector("#acct .acctk")
    assert page.inner_text("#acct .acctk") == "1" and len(posts) == 1
    page.click("#acct summary")
    assert page.inner_text("#acct .acctp span") == "1 ID posted in this tab"
    assert page.get_attribute("#acct .acctp a", "href").endswith("/identifications?user_id=tester")
    page.click("#acct .acctp button")
    assert page.text_content("#acct button") == "Sign in with iNaturalist"
    assert page.evaluate("localStorage.getItem('wtid-inat')") is None
    assert not page.locator("#cards > li").first.locator(".idpick").is_visible()
    assert page.errors == []


def test_a_token_iNaturalist_rejects_signs_out_and_says_so(browser, site):
    page = food_web(browser, site, init=SIGNED_IN)
    page.route(
        "https://api.inaturalist.org/v1/identifications",
        lambda r: r.fulfill(status=401, json={"error": "Unauthorized"}),
    )
    page.evaluate("IdentifyInat(EATING_CONFIG.oauth).identify(5,3).catch(function(){})")
    page.wait_for_selector("#acct .acctn")
    assert page.inner_text("#acct .acctn") == "iNaturalist signed you out. Sign in again."
    assert page.text_content("#acct button") == "Sign in with iNaturalist" and page.errors == []


def test_a_needs_id_food_web_card_agrees_with_its_taxon(browser, site):
    page = food_web(browser, site, init=SIGNED_IN)
    posts = []
    mock_inat(page, posts)
    card = page.locator("#cards > li").first
    b = card.locator(".post")
    assert b.inner_text() == "Agree: Barred Owl"
    page.set_viewport_size({"width": 390, "height": 800})
    b.click()
    assert b.inner_text() == "Confirm: post to iNaturalist" and posts == []
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    b.click()
    page.wait_for_function("document.querySelector('#cards .post').textContent === 'Posted'")
    assert len(posts) == 1 and posts[0]["identification"]["taxon_id"] == 1
    puts = []
    page.route(
        "https://api.inaturalist.org/v1/identifications/1",
        lambda r: (puts.append(json.loads(r.request.post_data)), r.fulfill(json={})),
    )
    card.locator("button.lnk", has_text="Withdraw").click()
    page.wait_for_function("document.querySelector('#cards .post').textContent === 'Withdrawn'")
    assert puts == [{"identification": {"current": False}}]
    assert card.get_by_role("button", name="Withdraw", exact=True).count() == 0
    assert page.errors == []


def test_a_food_web_card_posts_any_taxon(browser, site):
    page = food_web(browser, site, init=SIGNED_IN)
    posts = []
    mock_inat(page, posts)
    page.route(
        "https://api.inaturalist.org/v1/taxa/autocomplete*",
        lambda r: r.fulfill(json={"results": [{"id": 19893, "name": "Strix", "rank": "genus"}]}),
    )
    box = page.locator("#cards > li").first.locator(".idpick input")
    assert not page.locator("#cards > li").first.locator(".idpick .idgo").is_visible()
    box.fill("strix")
    page.wait_for_selector(".idpick li[role=option]")
    box.press("Enter")
    page.wait_for_selector(".idpick .idgo")
    assert posts == []
    page.keyboard.press("Enter")  # Suggest ID has the focus
    page.wait_for_function("document.querySelector('.idpm').textContent.startsWith('Posted Strix')")
    assert posts == [
        {
            "identification": {
                "observation_id": posts[0]["identification"]["observation_id"],
                "taxon_id": 19893,
            }
        }
    ]
    assert page.errors == []


def test_an_id_posted_in_the_add_id_box_settles_the_cards_agree(browser, site):
    page = food_web(browser, site, init=SIGNED_IN)
    posts = []
    mock_inat(page, posts)
    card = page.locator("#cards > li").first
    b = card.locator(".post")
    assert b.inner_text() == "Agree: Barred Owl"
    obs = card.locator("a.open").get_attribute("href").rsplit("/", 1)[1]
    page.evaluate(
        "o => document.dispatchEvent(new CustomEvent('wtid-posted',"
        "{detail: {obs: +o, taxon: 1, on: true}}))",
        obs,
    )
    assert b.inner_text() == "Posted" and b.is_disabled() and posts == []


def project_page(browser, project_site, adds, status=200, inside=0):
    page = food_web(browser, project_site, init=SIGNED_IN)
    posts = []
    mock_inat(page, posts)

    def add(route):
        adds.append(json.loads(route.request.post_data))
        route.fulfill(status=status, json={"error": {"original": {"errors": ["refused"]}}})

    page.route("https://api.inaturalist.org/v1/projects/via/add", add)
    page.route(
        "https://api.inaturalist.org/v1/observations?per_page=0&id=5&project_id=via",
        lambda r: r.fulfill(json={"total_results": inside}),
    )
    return page, posts


def test_a_run_of_ids_posts_before_any_of_its_project_adds(browser, project_site):
    adds = []
    page, posts = project_page(browser, project_site, adds)
    sent = []
    page.on("request", lambda r: r.method == "POST" and sent.append(r.url.rsplit("/", 1)[-1]))
    page.evaluate("var i=IdentifyInat(EATING_CONFIG.oauth);[5,6,7].forEach(o=>i.identify(o,3))")
    page.wait_for_function("(sessionStorage.getItem('wtid-inat-filed')||'').includes('\"in\":3')")
    assert sent == ["identifications"] * 3 + ["add"] * 3
    assert [a["observation_id"] for a in adds] == [5, 6, 7] and page.errors == []


def test_a_closing_tab_sends_the_adds_still_waiting(browser, project_site):
    adds = []
    page, posts = project_page(browser, project_site, adds)
    page.evaluate("var i=IdentifyInat(EATING_CONFIG.oauth);[5,6,7].forEach(o=>i.identify(o,3))")
    while len(posts) < 3:
        page.wait_for_timeout(100)
    page.wait_for_timeout(300)  # the third answer lands and its add joins the wait
    assert adds == []
    page.evaluate("dispatchEvent(new Event('pagehide'))")
    page.wait_for_timeout(500)
    assert sorted(a["observation_id"] for a in adds) == [5, 6, 7]
    page.wait_for_timeout(3500)
    assert len(adds) == 3 and page.errors == []


def test_an_identified_observation_joins_the_project(browser, project_site):
    adds = []
    page, posts = project_page(browser, project_site, adds)
    page.evaluate("document.addEventListener('wtid-project',e=>window.filed=e.detail)")
    page.evaluate("IdentifyInat(EATING_CONFIG.oauth).identify(5,3)")
    page.wait_for_function("window.filed")
    assert page.evaluate("window.filed") == {"obs": 5, "on": True}
    assert len(posts) == 1 and adds == [{"observation_id": 5}]
    page.click("#acct summary")
    href = page.get_attribute("#acct .acctp a >> nth=1", "href")
    assert href.endswith("/observations?project_id=via&ident_user_id=tester&verifiable=any")
    assert page.inner_text("#acct .acctp a >> nth=1") == "Your IDs in Open Biodiversity IDs"
    assert "not added" not in page.inner_text("#acct .acctp") and page.errors == []


def test_a_refused_add_keeps_the_id_and_is_counted(browser, project_site):
    adds = []
    page, posts = project_page(browser, project_site, adds, status=422)
    page.evaluate("document.addEventListener('wtid-project',e=>window.filed=e.detail)")
    posted = page.evaluate("IdentifyInat(EATING_CONFIG.oauth).identify(5,3).then(j=>j.id)")
    page.wait_for_function("window.filed")
    assert posted == 1 and page.evaluate("window.filed") == {"obs": 5, "on": False}
    page.click("#acct summary")
    assert "1 not added: refused on iNaturalist" in page.inner_text("#acct .acctp")
    assert page.errors == []


def test_a_busy_inaturalist_is_not_counted_as_a_refusal(browser, project_site):
    adds = []
    page, posts = project_page(browser, project_site, adds, status=429)
    page.click("#acct summary")
    page.focus("#acct .acctp input")
    page.evaluate("IdentifyInat(EATING_CONFIG.oauth).identify(5,3)")
    page.wait_for_selector("#acct .acctk")
    page.wait_for_timeout(3500)
    assert len(adds) == 1 and page.evaluate("sessionStorage.getItem('wtid-inat-filed')") is None
    # the count's redraw left the open menu open, with the keyboard still in it
    assert page.evaluate("document.querySelector('#acct details').open")
    assert page.evaluate("document.querySelector('#acct').contains(document.activeElement)")
    assert page.errors == []


def test_an_add_inaturalist_was_too_busy_for_is_tried_again(browser, project_site):
    adds = []
    page, _ = project_page(browser, project_site, adds)
    page.clock.install()
    page.route(  # its 429 has no CORS headers, so the page sees a failed request
        "https://api.inaturalist.org/v1/projects/via/add",
        lambda r: (adds.append(1), r.abort() if len(adds) < 3 else r.fulfill(json={})),
    )
    page.evaluate("Math.random=()=>0;IdentifyInat(EATING_CONFIG.oauth).identify(5,3)")
    # tried at about 3 s, then held for 10 s, then for 20 s
    for seconds, tries in ((4, 1), (7, 1), (5, 2), (14, 2), (7, 3)):
        for _ in range(seconds):
            page.clock.run_for(1000)
            page.wait_for_timeout(30)
        assert len(adds) == tries
    page.wait_for_function("(sessionStorage.getItem('wtid-inat-filed')||'').includes('\"in\":1')")
    page.clock.run_for(600_000)
    assert len(adds) == 3 and page.errors == []


def test_a_waiting_add_is_dropped_for_another_login(browser, project_site):
    adds = []
    page, _ = project_page(browser, project_site, adds, status=503)
    page.clock.install()
    page.evaluate("IdentifyInat(EATING_CONFIG.oauth).identify(5,3)")
    for _ in range(4):
        page.clock.run_for(1000)
        page.wait_for_timeout(50)
    assert len(adds) == 1
    page.evaluate(
        "localStorage.setItem('wtid-inat', JSON.stringify({jwt: 'x', user: {login: 'again'}}))"
    )
    page.clock.run_for(600_000)
    page.evaluate("dispatchEvent(new Event('pagehide'))")
    page.wait_for_timeout(300)
    assert len(adds) == 1 and page.errors == []


def test_an_id_counts_as_posted_when_the_sign_in_ends_on_its_way(browser, project_site):
    adds = []
    page, posts = project_page(browser, project_site, adds)
    said = page.evaluate(
        """() => { const send = window.fetch;
        window.fetch = (u, o) => { const answer = send(u, o);
            if (String(u).includes('identifications')) localStorage.removeItem('wtid-inat');
            return answer; };
        return IdentifyInat(EATING_CONFIG.oauth).identify(5,3)
            .then(() => 'posted', e => e.message); }"""
    )
    assert page.evaluate("localStorage.getItem('wtid-inat')") is None
    page.wait_for_timeout(3500)
    # said as posted, so nobody signs in again to post the same ID twice
    assert said == "posted" and len(posts) == 1 and adds == [] and page.errors == []


def test_a_post_without_an_answer_says_so_in_words(browser, project_site):
    page, _ = project_page(browser, project_site, [])
    page.route("https://api.inaturalist.org/v1/identifications", lambda r: r.abort())
    said = page.evaluate(
        "IdentifyInat(EATING_CONFIG.oauth).identify(5,3).then(() => '', e => e.message)"
    )
    assert said == "iNaturalist did not answer" and page.errors == []


def test_a_refusal_for_an_observation_already_in_the_project_counts_as_added(browser, project_site):
    page, _ = project_page(browser, project_site, [], status=422, inside=1)
    page.evaluate("document.addEventListener('wtid-project',e=>window.filed=e.detail)")
    page.evaluate("IdentifyInat(EATING_CONFIG.oauth).identify(5,3)")
    page.wait_for_function("window.filed")
    assert page.evaluate("window.filed") == {"obs": 5, "on": True} and page.errors == []


def test_the_viewer_can_keep_observations_out_of_the_project(browser, project_site):
    adds = []
    page, posts = project_page(browser, project_site, adds)
    page.click("#acct summary")
    page.uncheck("#acct .acctp input")
    page.evaluate("IdentifyInat(EATING_CONFIG.oauth).identify(5,3)")
    page.wait_for_selector("#acct .acctk")
    page.wait_for_timeout(3500)
    assert len(posts) == 1 and adds == [] and page.errors == []


def test_with_no_project_named_nothing_is_added(browser, site):
    page = food_web(browser, site, init=SIGNED_IN)
    posts, adds = [], []
    mock_inat(page, posts)
    page.route("https://api.inaturalist.org/v1/projects/**", lambda r: adds.append(r.request.url))
    page.evaluate("IdentifyInat(EATING_CONFIG.oauth).identify(5,3)")
    page.wait_for_selector("#acct .acctk")
    page.wait_for_timeout(3500)
    page.click("#acct summary")
    assert len(posts) == 1 and adds == [] and page.locator("#acct .acctp input").count() == 0


def two_tabs(browser, site):
    """Two pages of one browser context, the first signed in (stored, so shared)"""
    ctx = browser.new_context()
    tabs = []
    for _ in range(2):
        tab = ctx.new_page()
        tab.goto(site.replace("pollination.html", "predation.html"))
        tab.wait_for_function("document.querySelectorAll('#cards > li').length > 0")
        tabs.append(tab)
        if len(tabs) == 1:
            tab.evaluate(f"localStorage.setItem('wtid-inat', '{json.dumps(SESSION)}')")
    return tabs


def test_a_sign_in_survives_a_new_tab(browser, site):
    _, tab = two_tabs(browser, site)
    assert tab.inner_text("#acct summary") == "tester"
    assert tab.evaluate("sessionStorage.getItem('wtid-inat')") is None


def test_signing_out_in_one_tab_signs_out_the_other(browser, site):
    page, tab = two_tabs(browser, site)
    page.reload()
    page.wait_for_selector("#acct summary")
    tab.wait_for_selector("#acct summary")
    page.click("#acct summary")
    page.click("#acct .acctp button")
    tab.wait_for_function(
        "document.querySelector('#acct button')?.textContent === 'Sign in with iNaturalist'"
    )
    assert tab.evaluate("localStorage.getItem('wtid-inat')") is None
    page.evaluate(
        "localStorage.setItem('wtid-inat', JSON.stringify({jwt: 'x', user: {login: 'again'}}))"
    )
    tab.wait_for_function("document.querySelector('#acct summary')?.textContent === 'again'")


def test_an_expired_stored_token_reads_as_signed_out_and_is_removed(browser, site):
    jwt = "h." + base64.urlsafe_b64encode(b'{"exp": 1}').decode().rstrip("=") + ".s"
    stale = json.dumps(json.dumps({"jwt": jwt, "user": SESSION["user"]}))
    page = food_web(browser, site, init=f"localStorage.setItem('wtid-inat', {stale})")
    assert page.text_content("#acct button") == "Sign in with iNaturalist"
    assert page.evaluate("localStorage.getItem('wtid-inat')") is None
    assert page.errors == []
