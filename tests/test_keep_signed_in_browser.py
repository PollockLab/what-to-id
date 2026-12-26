"""Keep me signed in on this device: off, nothing lasts past iNaturalist's day; on, the kept key
renews the sign in until Sign out or 30 days without a visit, and is then revoked there."""

import base64
import json
from urllib.parse import parse_qs

import pytest

from . import test_pollination_post_ids as pp
from . import test_site_flip_browser as sf
from .foodweb_page import open_page

browser = pp.browser
site = pp.site
base = sf.base
WWW = "https://www.inaturalist.org/"
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*"}
IDENTIFY = """IdentifyInat(EATING_CONFIG.oauth).identify(5,3)
  .then(function(){return 'posted'},function(e){return e.message})"""
STORED = "JSON.parse(localStorage.getItem('wtid-inat'))"
SIGNED_IN = "document.querySelector('#acct summary').textContent.startsWith('tester')"
OUT = "document.documentElement.dataset.acct==='out'"
DAY = 864e5


def jwt(exp):
    return "h." + base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).decode() + ".s"


UNSURE = (
    "Signed out here, but iNaturalist did not confirm it."
    " To be sure, remove the app in your iNaturalist account settings."
)
OVER, GOOD = jwt(1), jwt(9999999999)


def kept(page, days=0, token=OVER):
    """The page, opened again with a kept sign in last used `days` ago."""
    here = page.url  # stored from an empty page, which reads nothing on its way out
    page.route("**/blank", lambda r: r.fulfill(body="", content_type="text/html"))
    page.goto(here.rsplit("/", 1)[0] + "/blank")
    s = {"jwt": token, "user": {"id": 9, "login": "tester"}, "key": "long"}
    page.evaluate(
        "([s,d])=>{s.seen=Date.now()-d*864e5;localStorage.setItem('wtid-inat',JSON.stringify(s))}",
        [s, days],
    )
    page.goto(here)
    page.wait_for_function("document.documentElement.dataset.acct")


def open_mocked(browser, site, renew=None, revoke=None):
    """A food web page; `asked` holds the key of each renewal, each revoke and each ID's JWT."""
    page = open_page(browser, site)
    pp.mock_inat(page, [])
    page.asked = []

    def ask(kind, answer):
        def handle(route):
            sent = route.request.headers.get("authorization") or parse_qs(route.request.post_data)
            page.asked.append((kind, sent))
            if answer is None:
                return route.abort()
            status, body = answer(sent) if callable(answer) else answer
            return route.fulfill(status=status, json=body, headers=CORS)

        return handle

    renew = (200, {"api_token": GOOD}) if renew is None else renew
    page.route(WWW + "users/api_token", ask("renew", renew if renew != "down" else None))
    revoke = (200, {}) if revoke is None else revoke
    page.route(WWW + "oauth/revoke", ask("revoke", revoke if revoke != "down" else None))
    page.route(
        "https://api.inaturalist.org/v1/identifications",
        ask("id", lambda sent: (200, {"id": 1}) if sent == GOOD else (401, {"error": "Expired"})),
    )
    return page


REVOKED = ("revoke", {"client_id": ["test-client"], "token": ["long"]})
RENEWED = ("renew", "Bearer long")


@pytest.mark.parametrize("tick", [False, True])
def test_the_key_is_kept_only_when_the_box_is_ticked(browser, base, tick):
    page, _ = sf.fake_sign_in(browser)
    page.goto(f"{base}/bc/identify.html")
    page.wait_for_function(sf.READY)
    page.click("#acct summary")
    assert not page.is_checked("#acct input")
    if tick:
        page.check("#acct input")
    page.click("#acct button")
    page.wait_for_function("localStorage.getItem('wtid-inat')&&!/code=/.test(location.search)")
    stored = page.evaluate(STORED)
    assert stored["user"]["login"] == "me" and stored["jwt"] == "jwt1"
    assert (stored.get("key"), "seen" in stored) == (("t", True) if tick else (None, False))
    page.wait_for_function(sf.READY)
    assert page.revoked == ([] if tick else ["t"])  # a key that is not kept is cancelled


def test_a_sign_in_that_fails_half_way_cancels_its_key(browser, base):
    page, _ = sf.fake_sign_in(browser)
    page.route(WWW + "users/api_token", lambda r: r.fulfill(status=500, json={}, headers=CORS))
    page.goto(f"{base}/bc/identify.html")
    page.wait_for_function(sf.READY)
    page.click("#acct summary")
    page.check("#acct input")
    page.click("#acct button")
    page.wait_for_selector("#acct .acctn")
    assert page.revoked == ["t"] and page.evaluate(STORED) is None


def test_a_new_sign_in_revokes_the_key_it_replaces(browser, base):
    page, _ = sf.fake_sign_in(browser)
    page.goto(f"{base}/bc/identify.html")
    page.wait_for_function(sf.READY)
    page.click("#acct summary")
    page.evaluate("""localStorage.setItem('wtid-inat',JSON.stringify(
      {jwt:'j',key:'old',seen:Date.now(),user:{id:1,login:'before'}}))""")
    page.click("#acct button")
    page.wait_for_function("(localStorage.getItem('wtid-inat')||'').includes('\"me\"')")
    page.wait_for_function(sf.READY)
    assert sorted(page.revoked) == ["old", "t"] and "key" not in page.evaluate(STORED)


def test_a_kept_sign_in_outlives_the_day_and_renews_once(browser, site):
    page = open_mocked(browser, site)
    kept(page)
    assert page.evaluate(SIGNED_IN) and page.asked == []  # nothing asked until it is needed
    assert page.evaluate(IDENTIFY) == "posted" and page.evaluate(IDENTIFY) == "posted"
    assert page.asked == [RENEWED, ("id", GOOD), ("id", GOOD)]
    assert page.evaluate(STORED)["jwt"] == GOOD and page.errors == []


def test_a_refused_jwt_is_renewed_and_the_id_sent_again(browser, site):
    page = open_mocked(browser, site)
    early = jwt(9999999998)  # good by this device's clock, refused by iNaturalist
    kept(page, token=early)
    assert page.evaluate(IDENTIFY) == "posted"
    assert page.asked == [("id", early), RENEWED, ("id", GOOD)]


def test_a_key_iNaturalist_no_longer_takes_signs_out(browser, site):
    page = open_mocked(browser, site, renew=(401, {"error": "revoked"}))
    kept(page)
    page.evaluate(IDENTIFY)
    page.wait_for_selector("#acct .acctn")
    assert page.inner_text("#acct .acctn") == "iNaturalist signed you out. Sign in again."
    assert page.evaluate(STORED) is None and not [a for a in page.asked if a[0] == "id"]


def test_a_renewal_that_gets_no_answer_keeps_the_sign_in(browser, site):
    page = open_mocked(browser, site, renew="down")
    kept(page)
    assert page.evaluate(IDENTIFY) != "posted"
    assert page.evaluate(STORED)["key"] == "long" and page.evaluate(SIGNED_IN)


@pytest.mark.parametrize("days", [29, 31])
def test_thirty_days_without_a_visit_end_it(browser, site, days):
    page = open_mocked(browser, site)
    kept(page, days)
    if days < 30:  # this visit starts the 30 days again
        assert page.evaluate(SIGNED_IN) and page.asked == []
        assert page.evaluate(f"Date.now()-{STORED}.seen") < DAY
    else:
        assert page.evaluate(OUT) and page.evaluate(STORED) is None
        page.wait_for_timeout(200)
        assert page.asked == [REVOKED]


@pytest.mark.parametrize("answer", [None, "down"])
def test_sign_out_revokes_the_key_and_says_when_it_could_not(browser, site, answer):
    page = open_mocked(browser, site, revoke=answer)
    kept(page)
    page.click("#acct summary")
    page.click("#acct .acctp button")
    page.wait_for_function(OUT)
    assert page.evaluate(STORED) is None
    page.wait_for_timeout(200)
    assert page.asked == [REVOKED]
    said = page.locator("#acct .acctn").all_inner_texts()
    assert said == ([UNSURE] if answer else [])
    # the sign in panel does not open by itself, and the keyboard stays on the control
    assert not page.is_visible("#acct .acctp")
    assert page.evaluate("document.activeElement.matches('#acct summary')")


def test_a_redraw_leaves_the_open_panel_alone(browser, site):
    page = open_mocked(browser, site, revoke="down")
    kept(page)
    page.click("#acct summary")
    page.click("#acct .acctp button")
    page.wait_for_selector("#acct .acctn")
    page.set_viewport_size({"width": 320, "height": 640})
    assert page.locator("#acct .acctn").bounding_box()["x"] >= 0  # a long note wraps on a phone
    page.click("#acct summary")
    page.check("#acct input")
    page.evaluate("document.dispatchEvent(new Event('wtid-account'))")
    assert page.is_checked("#acct input") and page.is_visible("#acct .acctp")


def test_the_box_fits_a_phone_and_a_thumb(browser, site):
    page = open_page(browser, site)
    page.set_viewport_size({"width": 320, "height": 640})
    page.click("#acct summary")
    box = page.locator("#acct .acctp").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 320
    note = page.get_by_role("checkbox", description="Not for a shared computer", checked=False)
    assert note.count() == 1
    for part in ("label", "button"):
        assert page.locator(f"#acct .acctp {part}").bounding_box()["height"] >= 44
    page.keyboard.press("Escape")
    assert not page.is_visible("#acct .acctp")
