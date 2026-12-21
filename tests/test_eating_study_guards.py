"""The model study's guards in Chromium: no stray or duplicate answers, a blind photo."""

import base64
import json

import pytest

from . import foodweb_page
from . import test_embeddings_browser as eb
from .foodweb_page import build_site, open_page, sign
from .test_eating_vlm_page import _served, _study_page

browser = eb.browser
PHOTO = "figure a"  # the 1px test photo is never "visible", so ask for its href
ANSWERED = "FoodLoop.csv().trim().split('\\n').length - 1"


def test_a_held_number_key_answers_only_one_photo(browser, tmp_path, monkeypatch):
    page = _served(browser, tmp_path, monkeypatch)[2]  # one answer given
    page.keyboard.down("3")
    page.keyboard.down("3")  # auto-repeat
    page.keyboard.down("3")
    page.keyboard.up("3")
    assert page.evaluate(ANSWERED) == 2 and page.errors == []


@pytest.mark.parametrize("bad", ["#q=%", "#class=%E0"])
def test_a_malformed_hash_value_does_not_kill_the_page(browser, tmp_path, bad):
    page = open_page(browser, next(build_site(tmp_path)) + bad)
    page.wait_for_selector("#cards li")
    assert page.errors == []


def test_a_study_photo_that_failed_to_load_cannot_be_answered(browser, tmp_path, monkeypatch):
    page = _served(browser, tmp_path, monkeypatch)[2]
    page.evaluate("document.querySelector('#cards li.cur img').dispatchEvent(new Event('error'))")
    page.keyboard.press("2")
    page.locator("#cards li.cur .mk button").first.click()
    assert page.evaluate(ANSWERED) == 1 and page.errors == []


def test_an_unanswered_study_card_links_to_inaturalist_only_after_the_answer(
    browser, tmp_path, monkeypatch
):
    page = _study_page(browser, tmp_path, monkeypatch)
    card = page.locator("#cards li").first
    assert card.locator(PHOTO).get_attribute("href") is None
    assert card.locator("a.open").is_hidden() and card.locator(".wshare").is_hidden()
    page.keyboard.press("2")
    assert card.locator(PHOTO).get_attribute("href").endswith("/observations/1")
    assert card.locator("a.open").is_visible() and card.locator(".wshare").is_visible()
    assert page.errors == []


def test_a_storage_event_for_an_id_not_in_flight_replaces_the_local_copy(
    browser, tmp_path, monkeypatch
):
    page = _served(browser, tmp_path, monkeypatch)[2]
    page.down = True
    page.keyboard.press("3")  # fails: its row stays in a.out, not in flight
    page.wait_for_function("document.querySelector('#cand').textContent.includes('1 answer not')")
    page.down = False
    page.evaluate(
        """() => {  // another tab sent it
        const v = JSON.parse(localStorage.getItem('wtid-loop'));
        for (const a of Object.values(v.ann)) { delete a.out; a.sent = 1; }
        dispatchEvent(new StorageEvent('storage', {key: 'wtid-loop', newValue: JSON.stringify(v)}));
    }"""
    )
    page.keyboard.press("1")  # this tab saves again
    stored = "Object.values(JSON.parse(localStorage.getItem('wtid-loop')).ann)"
    page.wait_for_function(f"{stored}.length === 3 && {stored}.every(a => !a.out)")
    page.reload()
    page.wait_for_selector("#cards li")
    page.wait_for_load_state("networkidle")
    assert [r["label"] for r in page.rows] == [
        "not_eating",
        "no_predator",
    ]  # no second row for the 3
    assert page.errors == []


def test_unsent_answers_are_not_called_kept_when_the_browser_cannot_save(
    browser, tmp_path, monkeypatch
):
    monkeypatch.setattr(foodweb_page, "VLM", {"model": "t", "obs": {"1": {"p": 0.99, "prey": []}}})
    init = "Storage.prototype.setItem = function () { throw new Error('full'); }"
    page = open_page(browser, next(build_site(tmp_path)) + "#q=eats&x=Strix varia", init, True)
    page.down = True
    page.keyboard.press("2")
    page.wait_for_function("document.querySelector('#cand').textContent.includes('not sent yet')")
    assert page.inner_text("#cand").endswith("Not kept in this browser, so keep this tab open.")
    assert page.errors == []


@pytest.mark.parametrize("frag", ["class=Aves", "src=all&class=Aves"])
def test_a_link_that_names_a_class_or_source_loads_its_cards(browser, tmp_path, monkeypatch, frag):
    page = _served(browser, tmp_path, monkeypatch, part=frag)[2]  # waits for a card, answers it
    assert page.errors == []


def test_escape_leaves_the_prey_step_so_number_keys_answer_again(browser, tmp_path, monkeypatch):
    page = _study_page(browser, tmp_path, monkeypatch)
    page.keyboard.press("4")
    page.keyboard.press("Escape")  # closes the list
    page.keyboard.press("Escape")  # leaves the step
    assert page.locator("#cards li").first.locator(".which").is_hidden()
    page.keyboard.press("2")
    assert page.evaluate(ANSWERED) == 1 and page.errors == []


def test_the_prey_list_of_a_study_card_is_not_cut_off_by_the_card(browser, tmp_path, monkeypatch):
    page = _study_page(browser, tmp_path, monkeypatch)
    page.set_viewport_size({"width": 1280, "height": 900})
    page.keyboard.press("4")
    page.keyboard.press("ArrowDown")
    card, lst = (page.locator(s).first.bounding_box() for s in ("#cards li", "#cards li .cbp"))
    assert lst["height"] > 0 and lst["y"] + lst["height"] <= card["y"] + card["height"]
    assert page.errors == []


def test_the_study_says_how_to_go_back_and_change_an_answer(browser, tmp_path, monkeypatch):
    page = _study_page(browser, tmp_path, monkeypatch)
    assert page.locator(".back").inner_text() == "k or ← goes back. A number changes the answer."


@pytest.mark.parametrize("name", ["Ada", ""])
def test_a_returning_annotator_on_a_short_screen_starts_on_the_photo(
    browser, tmp_path, monkeypatch, name
):
    monkeypatch.setattr(foodweb_page, "VLM", {"model": "t", "obs": {"1": {"p": 0.99, "prey": []}}})
    init = f"localStorage.setItem('wtid-loop', JSON.stringify({{src: 'study', name: '{name}'}}))"
    page = browser.new_page(viewport={"width": 390, "height": 420})
    page.add_init_script(init)
    page.goto(next(build_site(tmp_path)) + "#q=eats&x=Strix varia")
    page.wait_for_selector("#cards li")
    page.wait_for_timeout(300)
    top = page.evaluate("document.querySelector('#cards li').getBoundingClientRect().top")
    assert (top < 100) == bool(name)  # a first visit keeps the name box in view


def test_a_study_answer_is_not_taken_until_the_annotator_has_a_name(browser, tmp_path, monkeypatch):
    monkeypatch.setattr(foodweb_page, "VLM", {"model": "t", "obs": {"1": {"p": 0.99, "prey": []}}})
    nameless = "localStorage.setItem('wtid-loop', '{}')"
    page = open_page(browser, next(build_site(tmp_path)) + "#q=eats&x=Strix varia", nameless, True)
    page.keyboard.press("2")
    assert page.evaluate(ANSWERED) == 0 and page.locator("#whon").is_visible()
    assert page.evaluate("document.activeElement.id") == "who"
    sign(page, "Ada")
    assert page.locator("#whon").is_hidden()
    page.keyboard.press("2")
    assert page.evaluate(ANSWERED) == 1 and page.errors == []


def test_a_signed_in_annotator_is_named_by_their_inaturalist_login(browser, tmp_path, monkeypatch):
    monkeypatch.setattr(foodweb_page, "VLM", {"model": "t", "obs": {"1": {"p": 0.99, "prey": []}}})
    init = (
        "localStorage.setItem('wtid-loop', '{}');"
        "localStorage.setItem('wtid-inat', "
        "JSON.stringify({jwt: 'x', user: {id: 7, login: 'ada_inat'}}))"
    )
    page = open_page(browser, next(build_site(tmp_path)) + "#q=eats&x=Strix varia", init, True)
    assert page.locator("#who").is_hidden()
    page.keyboard.press("2")
    page.wait_for_function("document.querySelector('#cards li .sum').textContent.endsWith('Sent')")
    assert page.rows[-1]["name"] == "ada_inat" and page.errors == []
    page.evaluate("localStorage.removeItem('wtid-inat')")  # a later visit, signed out
    page.reload()
    page.wait_for_selector("#cards li")
    assert page.input_value("#who") == "ada_inat"


def test_answering_the_last_photo_of_a_chosen_order_falls_back_to_the_whole_class(
    browser, tmp_path, monkeypatch
):
    obs = json.loads(json.dumps(foodweb_page.OBS))
    owl = {k: v for k, v in obs["obs"][0].items() if k != "f"}
    hawk = {**owl, "t": ["Buteo jamaicensis", 1, "Red-tailed Hawk"]}
    obs["obs"] = [{**o, "id": i, "k": "model"} for i, o in enumerate([owl, owl, hawk], 1)]
    monkeypatch.setattr(foodweb_page, "OBS", obs)
    monkeypatch.setattr(foodweb_page, "TEXT", {"fetched": "2026-11-13", "n": 0, "obs": []})
    monkeypatch.setattr(
        foodweb_page,
        "VLM",
        {"model": "t", "obs": {str(i): {"p": 0.9, "prey": []} for i in (1, 2, 3)}},
    )
    page = open_page(browser, next(build_site(tmp_path)), study=True)
    page.click("#focusb")  # the filters fold behind one button while labelling
    page.click("#classes [data-q=Aves]")
    page.click("#groups [data-q=Accipitriformes]")  # the hawk is the one photo of its order
    page.wait_for_function("document.querySelectorAll('#cards li').length === 1")
    page.keyboard.press("2")
    page.wait_for_function(f"{ANSWERED} === 1")
    assert (
        page.inner_text("#cand") == "2 photos left for Birds."
    )  # not "Pick All classes to widen it"
    assert page.locator("#groups [aria-checked=true]").get_attribute("data-q") == ""
    assert page.errors == []


def test_the_order_chips_are_a_keyboard_radiogroup_that_keeps_focus(browser, tmp_path, monkeypatch):
    obs = json.loads(json.dumps(foodweb_page.OBS))
    owl = {k: v for k, v in obs["obs"][0].items() if k != "f"}
    hawk = {**owl, "t": ["Buteo jamaicensis", 1, "Red-tailed Hawk"]}
    obs["obs"] = [{**o, "id": i, "k": "model"} for i, o in enumerate([owl, owl, hawk], 1)]
    monkeypatch.setattr(foodweb_page, "OBS", obs)
    monkeypatch.setattr(foodweb_page, "TEXT", {"fetched": "2026-11-13", "n": 0, "obs": []})
    monkeypatch.setattr(
        foodweb_page,
        "VLM",
        {"model": "t", "obs": {str(i): {"p": 0.9, "prey": []} for i in (1, 2, 3)}},
    )
    page = open_page(browser, next(build_site(tmp_path)), study=True)
    page.click("#focusb")  # the filters fold behind one button while labelling
    page.click("#classes [data-q=Aves]")
    page.wait_for_selector("#groups:not([hidden])")
    pick = "document.querySelector('#groups [aria-checked=true]').dataset.q"
    on = f"document.activeElement.dataset.q + '|' + {pick}"
    assert page.locator("#groups [tabindex='0']").count() == 1  # one tab stop, not every chip
    page.focus("#groups [aria-checked=true]")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    assert page.evaluate(on) == "Accipitriformes|Accipitriformes"  # moved, picked, focus kept
    page.focus("#groups [data-q='']")
    page.keyboard.press("Space")
    assert page.evaluate(on) == "|"
    assert page.locator("#groups [tabindex='0']").count() == 1 and page.errors == []


def test_the_next_photo_is_requested_while_the_current_one_shows(browser, tmp_path, monkeypatch):
    obs = json.loads(json.dumps(foodweb_page.OBS))
    obs["obs"] = [{**o, "k": "model", "ph": f"p{o['id']}.gif"} for o in obs["obs"][:6]]
    for o in obs["obs"]:
        (tmp_path / o["ph"]).write_bytes(base64.b64decode(foodweb_page.PH.split(",")[1]))
    monkeypatch.setattr(foodweb_page, "OBS", obs)
    monkeypatch.setattr(foodweb_page, "TEXT", {"fetched": "2026-11-13", "n": 0, "obs": []})
    vlm = {str(o["id"]): {"p": 0.9, "prey": []} for o in obs["obs"]}
    monkeypatch.setattr(foodweb_page, "VLM", {"model": "t", "obs": vlm})
    page = open_page(browser, next(build_site(tmp_path)), study=True)
    page.wait_for_selector("#cards li")
    page.wait_for_timeout(500)  # lazy images of the hidden cards load only when asked to
    got = (
        "performance.getEntriesByType('resource').filter(e => /\\/p\\d+\\.gif/.test(e.name)).length"
    )
    assert page.evaluate(got) == 2 and page.errors == []  # this photo and the next, no more


def test_previous_is_off_on_the_first_photo_and_k_stops_there(browser, tmp_path, monkeypatch):
    page = _served(browser, tmp_path, monkeypatch)[2]  # one answered, on the second photo
    assert page.locator("#prev").is_enabled() and page.inner_text("#pos") == "Photo 2"
    page.keyboard.press("k")
    page.keyboard.press("k")  # nothing before the first photo
    assert page.locator("#prev").is_disabled() and page.inner_text("#pos") == "Photo 1"
    assert page.errors == []


def test_the_legend_aligns_its_descriptions_and_folds_away_on_a_phone(
    browser, tmp_path, monkeypatch
):
    monkeypatch.setattr(foodweb_page, "VLM", {"model": "t", "obs": {"1": {"p": 0.99, "prey": []}}})
    page = open_page(browser, next(build_site(tmp_path)) + "#q=eats&x=Strix varia")
    for size in ({"width": 1400, "height": 900}, {"width": 390, "height": 844}):
        page.set_viewport_size(size)
        page.reload()
        page.wait_for_selector("#cards li.cur")
        got = page.evaluate(
            """() => ({open: legend.open,
              gap: [...document.querySelectorAll('#legend li')].map(
                li => li.lastChild.getBoundingClientRect().x - li.getBoundingClientRect().x),
              top: document.querySelector('.cards .cur').getBoundingClientRect().top + scrollY})"""
        )
        if size["width"] > 700:
            assert got["open"] and len(set(got["gap"])) == 1  # descriptions start at one x
        else:
            assert not got["open"] and got["top"] < 600  # the photo clears the fold (844)
            page.click("#legend summary")
            assert page.evaluate("legend.open") and page.errors == []


def test_how_this_is_made_does_not_describe_the_hidden_network_export(
    browser, tmp_path, monkeypatch
):
    monkeypatch.setattr(foodweb_page, "VLM", {"model": "t", "obs": {"1": {"p": 0.99, "prey": []}}})
    page = open_page(browser, next(build_site(tmp_path)))
    text = page.text_content(".how")
    assert "Export network" not in text and "confirmed network" not in text
    assert "Export annotations: one row per mark" in text and page.errors == []


def test_the_leaderboard_shows_the_sheets_top_names_as_text(browser, tmp_path):
    page = open_page(browser, next(build_site(tmp_path)), study=True)
    assert page.locator("#board").is_hidden()  # no board in the GET: nothing shows
    page.queue = {"done": [], "more": [], "board": [["<b>Ann</b>", 12], ["Bea", 3]]}
    page.reload()
    page.wait_for_function("document.querySelectorAll('#boardl li').length === 2")
    assert page.inner_text("#boardt") == "Food web top annotators: <b>Ann</b> 12, Bea 3"
    page.click("#boardt")
    rows = page.locator("#boardl li").all_inner_texts()
    assert rows == ["<b>Ann</b>: 12 photos", "Bea: 3 photos"]
    assert page.locator("#boardl b").count() == 0 and page.errors == []
    page.fill("#who", "bea ")
    page.press("#who", "Enter")
    page.reload()
    page.wait_for_function("document.getElementById('boardt').textContent.endsWith('you: #2')")
