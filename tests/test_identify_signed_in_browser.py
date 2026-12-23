"""Signed in with iNaturalist: the Add ID box speaks the page's language, and the account
button keeps its size under touch."""

import json

from . import test_identify_batches_browser as bb

browser = bb.browser
keyed_site = bb.keyed_site
CORS = {"access-control-allow-origin": "*"}


def test_the_add_id_box_is_french_on_a_french_page(browser, keyed_site):
    page = bb.open_batches(browser, keyed_site, hash_="?lang=fr", signed_in=True, size=(1300, 900))
    asked = []

    def answer(body):
        def fulfill(route):
            asked.append(route.request.url)
            route.fulfill(json=body, headers=CORS)

        return fulfill

    birds = {"id": 3, "name": "Aves", "rank": "class", "preferred_common_name": "Oiseaux"}
    gull = {"id": 4, "name": "Larus", "preferred_common_name": "Goélands", "ancestor_ids": [3, 4]}
    api = "https://api.inaturalist.org/v1/"
    page.route(api + "taxa/autocomplete*", answer({"results": [birds]}))
    page.route(api + "computervision/score_observation/*", answer({"results": []}))
    page.route(api + "observations/*?fields=*", answer({"results": [{"taxon": gull}]}))
    page.wait_for_function("document.querySelectorAll('#grid .card .acts').length>0")
    page.click("#grid .card:has(.acts) .ph")
    page.wait_for_selector("#cpid input")
    page.fill("#cpid input[type=search]", "oiseaux")
    page.wait_for_selector("#cpid li[aria-selected=true]")
    page.keyboard.press("Enter")
    page.wait_for_selector("#cpid .iddq:not([hidden])")
    question = page.inner_text("#cpid .iddq")
    assert "Goélands" in question and "Oiseaux" in question
    assert page.get_attribute("#cpid textarea", "placeholder") == "Dites-nous pourquoi (facultatif)"
    # every lookup that answers with a common name asks for the French one
    assert len({u.split("?")[0].split("/v1/")[1].split("/")[0] for u in asked}) == 3
    assert all("locale=fr" in u for u in asked) and page.errors == []


def test_the_account_button_keeps_its_height_under_touch(browser, keyed_site):
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True
    )
    user = json.dumps({"jwt": "test-token", "user": {"id": 7, "login": "me"}})
    ctx.add_init_script(f"localStorage.setItem('wtid-inat', {json.dumps(user)})")
    page = ctx.new_page()
    bb.eb.stub_inat(page, None)
    page.goto(f"{keyed_site}/identify.html#lvl=b")
    page.wait_for_selector("#acct summary")
    assert 44 <= page.locator("#acct summary").bounding_box()["height"] <= 48
    ctx.close()


def test_a_sign_in_that_ends_mid_id_keeps_the_id_for_the_next_one(browser, keyed_site):
    page = bb.open_batches(browser, keyed_site, hash_="", signed_in=True, size=(1300, 900))
    birds = {"id": 3, "name": "Aves", "rank": "class", "preferred_common_name": "Birds"}
    api = "https://api.inaturalist.org/v1/"
    page.route(
        api + "taxa/autocomplete*", lambda r: r.fulfill(json={"results": [birds]}, headers=CORS)
    )
    page.route(
        api + "computervision/score_observation/*",
        lambda r: r.fulfill(json={"results": []}, headers=CORS),
    )
    page.route(
        api + "observations/*?fields=*",
        lambda r: r.fulfill(json={"results": [{"taxon": None}]}, headers=CORS),
    )
    page.wait_for_function("document.querySelectorAll('#grid .card .acts').length>0")
    page.click("#grid .card:has(.acts) .ph")
    page.wait_for_selector("#cpid input")
    page.fill("#cpid input[type=search]", "birds")
    page.wait_for_selector("#cpid li[aria-selected=true]")
    page.keyboard.press("Enter")
    page.fill("#cpid textarea", "Feather")
    page.evaluate("localStorage.removeItem('wtid-inat')")  # as when the token's day is over
    page.click("#cpid .idgo")
    page.wait_for_selector("#acct .acctn")
    assert (
        page.inner_text("#acct .acctn")
        == "iNaturalist signed you out. Sign in again to post your ID"
    )
    assert page.inner_text("#cpa") == "Sign in to agree" and page.posts == []
    page.reload()  # the init script signs in again, on the same record
    page.wait_for_selector("#cpid .idch li")
    assert "Birds" in page.inner_text("#cpid .idch")
    assert page.input_value("#cpid textarea") == "Feather" and page.posts == []
    page.click("#cpid .idgo")
    page.wait_for_function(
        "document.querySelector('#cpid .idpm').textContent.startsWith('Posted Birds')"
    )
    assert page.posts[0]["identification"]["body"] == "Feather"
    page.reload()  # posted, so nothing is kept
    page.wait_for_selector("#cpid input")
    assert not page.is_visible("#cpid .idch") and page.errors == []
