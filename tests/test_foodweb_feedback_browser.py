"""The study card after the first try-out: zoom in the card, folded options, compare links."""

import json

from . import foodweb_page
from . import test_embeddings_browser as eb
from .foodweb_page import build_site

browser = eb.browser
PHOTOS = "https://inaturalist-open-data.s3.amazonaws.com/photos/"
SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600">'
    '<rect width="800" height="600" fill="#789"/></svg>'
)
ZOOM = "document.querySelector('#cards li.cur .ph img').style.transform"


def _page(browser, tmp_path, monkeypatch, **context):
    """Three owl photos from the frozen list, taken in San Francisco; the photo host is stubbed."""
    obs = json.loads(json.dumps(foodweb_page.OBS))
    owl = {k: v for k, v in obs["obs"][0].items() if k != "f"}
    owl = {**owl, "k": "model", "ll": [37.77, -122.47], "at": "San Francisco, CA, US"}
    obs["obs"] = [{**owl, "id": i} for i in (1, 2, 3)]
    monkeypatch.setattr(foodweb_page, "OBS", obs)
    monkeypatch.setattr(foodweb_page, "TEXT", {"fetched": "2026-11-13", "n": 0, "obs": []})
    photos = {
        str(900 + i): {"o": i, "u": f"{PHOTOS}{900 + i}/medium.jpg", "i": 0, "r": 1, "x": 1,
                       "c": "Aves", "od": "Strigiformes", "s": [["census", 1]]}
        for i in (1, 2, 3)
    }  # fmt: skip
    study = {"version": "v-test", "photos": photos}
    page = browser.new_context(**context).new_page()
    page.errors, page.asked = [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.route("https://script.google.com/**", lambda r: r.abort())

    def photo(route):
        page.asked.append(route.request.url.removeprefix(PHOTOS))
        route.fulfill(body=SVG, content_type="image/svg+xml")

    page.route(PHOTOS + "**", photo)
    page.add_init_script(foodweb_page.NAMED)
    page.goto(next(build_site(tmp_path, vlm=False, study=study)))
    page.wait_for_selector("#cards li.cur .ph img")
    return page


def test_a_click_zooms_the_photo_in_the_card_and_escape_or_an_answer_puts_it_back(
    browser, tmp_path, monkeypatch
):
    page = _page(browser, tmp_path, monkeypatch)
    img = page.locator("#cards li.cur .ph img")
    assert "zoom" in img.get_attribute("title")  # the pointer learns the photo zooms in place
    first = img.get_attribute("src")
    img.click(position={"x": 30, "y": 30})
    assert page.evaluate(ZOOM) == "scale(3)"
    page.wait_for_function(
        "document.querySelector('#cards li.cur .ph img').src.includes('/original.')"
    )
    assert first.replace(PHOTOS, "").replace("medium", "original") in page.asked
    page.keyboard.press(
        "Escape"
    )  # the clicked photo has no keyboard focus: the page still hears it
    assert page.evaluate(ZOOM) == ""
    img.click(position={"x": 30, "y": 30})
    for _ in range(12):
        page.mouse.wheel(0, -200)
    assert page.evaluate(ZOOM) == "scale(8)"
    page.keyboard.press("2")  # the answer moves on; the photo left behind is whole again
    page.wait_for_function("Object.keys(FoodLoop.S.ann).length === 1")
    assert page.locator("#cards li .ph img").evaluate_all("l => l.map(i => i.style.transform)") == [
        "",
        "",
        "",
    ]
    assert page.errors == []


def test_a_finger_zooms_with_a_tap_and_pans_with_a_drag(browser, tmp_path, monkeypatch):
    page = _page(
        browser, tmp_path, monkeypatch, has_touch=True, is_mobile=True,
        viewport={"width": 390, "height": 800},
    )  # fmt: skip
    img = page.locator("#cards li.cur .ph img")
    hint = "getComputedStyle(document.querySelector('#cards li.cur .ph a'), '::after').content"
    assert "Tap photo to zoom" in page.evaluate(hint)  # a finger has no hover title to read
    img.tap(position={"x": 30, "y": 30})
    assert page.evaluate(ZOOM) == "scale(3)"
    page.wait_for_function(f"!{hint}.includes('Tap')")  # said once, then out of the way
    # the drag reaches the photo instead of scrolling the page
    assert img.evaluate("i => getComputedStyle(i).touchAction") == "none"
    before = img.evaluate("i => i.style.transformOrigin")
    box = img.evaluate(
        "i => { const r = i.parentNode.getBoundingClientRect(); return [r.x, r.y]; }"
    )
    img.dispatch_event(
        "pointermove", {"clientX": box[0] + 200, "clientY": box[1] + 150, "pointerType": "touch"}
    )
    assert img.evaluate("i => i.style.transformOrigin") != before
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.keyboard.press("Escape")
    page.keyboard.press("4")
    page.locator("#cards li.cur .which input").fill("Mus musculus")
    page.locator("#cards li.cur .which input").press("Enter")
    links = page.locator("#cards li.cur .cmp")  # a finger hits either compare link
    assert links.evaluate_all("l => l.map(a => a.getBoundingClientRect().height >= 44)") == [
        True,
        True,
    ]
    assert page.errors == []


def test_the_picked_prey_links_to_its_photos_and_its_relatives_near_the_photo(
    browser, tmp_path, monkeypatch
):
    page = _page(browser, tmp_path, monkeypatch)
    card = page.locator("#cards li.cur")
    assert card.locator(".pre").is_visible()  # says the iNaturalist link comes with the answer
    page.keyboard.press("4")
    assert card.locator(".cmp").evaluate_all("l => l.map(a => a.hidden)") == [True, True]
    card.locator(".which input").fill("Mus musculus")
    card.locator(".which input").press("Enter")
    one, kin = card.locator(".cmp").all()
    near = "&lat=37.77&lng=-122.47&radius=50"
    assert one.inner_text() == "Compare photos of House Mouse near here"
    assert one.get_attribute("href").endswith("taxon_name=Mus%20musculus" + near)
    assert kin.inner_text().startswith("Its relatives (") and kin.inner_text().endswith("near here")
    assert "&view=species" + near in kin.get_attribute("href")  # the look-alikes side by side
    assert "taxon_name=Mus%20musculus" not in kin.get_attribute("href")
    assert all(a.bounding_box()["height"] >= 24 for a in (one, kin))
    assert page.errors == []


def test_the_folded_page_keeps_the_place_note_and_names_the_pick_it_hides(
    browser, tmp_path, monkeypatch
):
    page = _page(browser, tmp_path, monkeypatch)
    assert "outside BC" in page.locator(".slead").inner_text()  # read without unfolding
    assert page.locator("#preds").is_hidden() and page.locator(".about").is_hidden()
    assert page.locator("#focusb").get_attribute("aria-expanded") == "false"
    page.click("#focusb")
    page.locator("#preds .pc", has_text="Barred Owl").click()
    page.click("#focusb")  # folded again: the status line still says whose photos these are
    assert page.locator("#preds").is_hidden()
    assert page.locator("#cand").inner_text() == "3 photos left for Barred Owl."
    assert (
        page.locator("#legend").get_attribute("open") is not None
    )  # a first visit reads the answers
    page.keyboard.press("2")
    page.wait_for_function("Object.keys(FoodLoop.S.ann).length === 1")
    page.reload()
    page.wait_for_selector("#cards li.cur .ph img")
    assert (
        page.locator("#legend").get_attribute("open") is None
    )  # a return visit starts on the photo
    assert page.locator("#legend > summary").is_visible()
    assert page.errors == []
