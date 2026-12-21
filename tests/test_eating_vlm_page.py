"""The Food web page's model hints (foodweb-vlm.json) in Chromium."""

import json

import pytest

from . import foodweb_page
from . import test_embeddings_browser as eb
from .foodweb_page import build_site, open_page, sign

browser = eb.browser
HASH = "#q=eats&x=Strix varia"


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    yield from build_site(tmp_path_factory.mktemp("eating-vlm-site"))


def test_the_page_works_without_the_model_file(browser, tmp_path):
    url = next(build_site(tmp_path, vlm=False))
    page = open_page(browser, url + HASH)
    assert page.locator("#cards li").count() == 10 and page.locator(".vlm").count() == 0
    assert page.errors == []


def test_a_model_file_that_fails_to_load_leaves_the_field_and_text_cards_laid_out(
    browser, tmp_path
):
    url = next(build_site(tmp_path, vlm=False))
    page = browser.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.route("**/foodweb-vlm.json", lambda r: r.fulfill(status=404))
    page.add_init_script(foodweb_page.ALL_SOURCES)
    page.goto(url + HASH)
    page.wait_for_function("window.__food && window.__text")
    assert "study" not in page.evaluate("document.body.className")
    assert page.locator("#cards li").count() == 10
    assert page.locator("#classes").evaluate("e => !!e.closest('.st1')")  # not moved to the list
    assert page.locator(".st2").evaluate("e => e.parentElement.className") == "flow"
    assert page.locator("#export").is_visible()  # by the photos, not in the hidden network panel
    assert page.errors == []


def test_a_part_link_draws_only_that_annotators_share(browser, tmp_path, monkeypatch):
    ids, _, page = _served(browser, tmp_path, monkeypatch, "part=2/2")
    odd = [i for i in ids if i % 2]  # an even id here is a photo shared with part 1
    assert odd and len(odd) > len(ids) - len(odd)
    assert page.locator("#cand").inner_text().startswith("Your share: part 2 of 2.")
    assert page.errors == []


def test_a_link_to_all_sources_still_answers_only_study_photos(browser, tmp_path, monkeypatch):
    obs = json.loads(json.dumps(foodweb_page.OBS))
    model = {**obs["obs"][0], "id": 200, "k": "model"}
    del model["f"]
    obs["obs"] = [obs["obs"][1], model]  # id 1 is a field photo, id 200 a model study photo
    monkeypatch.setattr(foodweb_page, "OBS", obs)
    monkeypatch.setattr(foodweb_page, "TEXT", {"fetched": "2026-11-13", "n": 0, "obs": []})
    monkeypatch.setattr(foodweb_page, "VLM", {"model": "t", "obs": {"200": {"p": 0.9, "prey": []}}})
    page = open_page(browser, next(build_site(tmp_path)) + HASH + "&src=all", study=True)
    ids = page.locator("#cards li > figure > a").evaluate_all("a => a.map(x => x.dataset.id)")
    assert ids == ["200"]
    page.keyboard.press("2")
    page.wait_for_function("document.querySelector('#cards li .sum').textContent.endsWith('Sent')")
    assert [r["observation_id"] for r in page.rows] == [200] and page.errors == []


def _study_page(browser, tmp_path, monkeypatch):
    monkeypatch.setattr(foodweb_page, "VLM", {"model": "t", "obs": {"1": {"p": 0.99, "prey": []}}})
    return open_page(browser, next(build_site(tmp_path)) + HASH, study=True)


def test_a_study_card_is_blind_and_shows_the_four_options(browser, tmp_path, monkeypatch):
    page = _study_page(browser, tmp_path, monkeypatch)
    card = page.locator("#cards li").first
    assert (
        card.locator("a").first.get_attribute("href") is None
    )  # the observation page shows the prey
    assert card.locator(".who0").inner_text().split("\n")[0].startswith("Barred Owl")
    assert card.locator(".ask").inner_text() == "Is Barred Owl (Strix varia) eating something?"
    buttons = [t.replace("\n", " ") for t in card.locator(".mk button").all_inner_texts()]
    assert buttons == ["1 Predator not here", "2 Not eating", "3 Cannot tell", "4 Eating"]
    assert "alive or dead, or eating eggs" in card.locator(".mk button").nth(3).get_attribute(
        "title"
    )
    text = card.inner_text()
    assert "may be eating" not in text and "Why:" not in text
    assert card.locator(".vlm, .pbox, .pair").count() == 0 and page.errors == []


def test_eating_on_a_study_card_puts_focus_in_the_empty_prey_box(browser, tmp_path, monkeypatch):
    page = _study_page(browser, tmp_path, monkeypatch)
    page.keyboard.press("4")
    assert page.evaluate("document.activeElement.matches('#cards li .which .pk input')")
    page.set_viewport_size({"width": 390, "height": 800})
    page.keyboard.press("ArrowDown")
    box = page.locator("#cards li .cbp").first.bounding_box()
    assert box and box["x"] >= 0 and box["x"] + box["width"] <= 390  # the list fits a phone
    assert page.errors == []


def test_key_1_saves_no_predator_with_its_label_in_the_csv(browser, tmp_path, monkeypatch):
    page = _study_page(browser, tmp_path, monkeypatch)
    page.keyboard.press("1")
    pressed = "[...document.querySelectorAll('#cards li:first-child .mk button')]"
    assert page.evaluate(pressed + ".map(b => b.getAttribute('aria-pressed') === 'true')") == [
        True,
        False,
        False,
        False,
    ]  # the answer given stays marked on its button
    rows = page.evaluate("FoodLoop.csv()").strip().split("\n")
    assert rows[0].endswith(",is_eating,label,model_p,shared")
    assert rows[1].startswith('"1",')
    assert rows[1].endswith(
        '"no","unsure","unsure","no_predator","0.99","all"'
    )  # one study photo: the common set
    assert page.errors == []


def test_a_study_answer_posts_its_row_to_the_sheet_and_the_card_says_sent(
    browser, tmp_path, monkeypatch
):
    page = _study_page(browser, tmp_path, monkeypatch)
    page.keyboard.press("1")
    page.wait_for_function("document.querySelector('#cards li .sum').textContent.endsWith('Sent')")
    (row,) = page.rows
    assert row["observation_id"] == 1 and row["label"] == "no_predator" and row["answer"] == "no"
    assert [row["is_predator"], row["is_prey"], row["is_eating"]] == ["no", "unsure", "unsure"]
    assert isinstance(row["seconds"], int) and row["version"] and row["saved_at"]
    assert page.errors == []


def test_a_study_answer_carries_the_photo_and_its_manifest_row_and_a_done_photo_is_not_shown(
    browser, tmp_path, monkeypatch
):
    obs = json.loads(json.dumps(foodweb_page.OBS))
    model = {k: v for k, v in obs["obs"][0].items() if k != "f"}
    obs["obs"] = [{**model, "id": i, "k": "model"} for i in (300, 301)]
    monkeypatch.setattr(foodweb_page, "OBS", obs)
    monkeypatch.setattr(foodweb_page, "TEXT", {"fetched": "2026-11-13", "n": 0, "obs": []})
    photos = {  # photo ids differ from the observations': 9001 and 9002 are photos of 300 and 301
        "9001": {"o": 300, "u": foodweb_page.PH, "i": 2, "r": 1, "x": 1, "c": "Aves",
                 "od": "Strigiformes", "s": [["draw", 1, 3, 2, "Mus musculus"], ["sample", 12.5]]},
        "9002": {"o": 301, "u": foodweb_page.PH, "i": 0, "r": 2, "x": 0, "c": "Aves",
                 "od": "Strigiformes", "s": [["census", 1]]},
    }  # fmt: skip
    study = {"version": "v-test", "photos": photos}
    url = next(build_site(tmp_path, vlm=False, study=study))
    page = open_page(browser, url + HASH, study=True)
    page.queue = {"done": [9002], "more": []}  # the Sheet has this photo answered already
    page.reload()
    page.wait_for_selector("#cards li")
    shown = "a => a.map(x => +x.dataset.id)"
    assert page.locator("#cards li > figure > a").evaluate_all(shown) == [9001]
    assert page.evaluate("FoodLoop.left()") == []
    page.keyboard.press("2")
    page.wait_for_function("document.querySelector('#cards li .sum').textContent.endsWith('Sent')")
    (row,) = page.rows
    assert (row["photo_id"], row["observation_id"]) == (9001, 300)
    assert (row["photo_position"], row["in_index"], row["manifest"]) == (2, 1, "v-test")
    assert (row["slice"], row["weight"], row["pairs"]) == ("draw+sample", 12.5, "Mus musculus@3.2")
    assert row["label"] == "not_eating" and page.errors == []


def test_study_predator_picker_replaces_the_grid_and_a_fox_the_metaweb_lacks_gets_its_order(
    browser, tmp_path, monkeypatch
):
    obs = json.loads(json.dumps(foodweb_page.OBS))
    model = {k: v for k, v in obs["obs"][0].items() if k != "f"}
    fox = {**model, "id": 301, "k": "model", "t": ["Vulpes vulpes", 1, "Red Fox"]}
    vole = {
        **model,
        "id": 302,
        "k": "model",
        "t": ["Myodes gapperi", 1, "Gapper's Red-backed Vole"],
    }
    obs["obs"] = [{**model, "id": 300, "k": "model"}, fox, vole]
    monkeypatch.setattr(foodweb_page, "OBS", obs)
    monkeypatch.setattr(foodweb_page, "TEXT", {"fetched": "2026-11-13", "n": 0, "obs": []})
    meta = {**foodweb_page.META, "pairs": [["Strix varia", "Mus musculus", 0.9]]}
    monkeypatch.setattr(foodweb_page, "META", meta)  # the owl has a pair, the fox none
    photos = {  # Vulpes is not in the metaweb: no pair, no parent
        "9001": {"o": 300, "u": foodweb_page.PH, "i": 0, "r": 1, "x": 1, "c": "Aves",
                 "od": "Strigiformes", "s": [["census", 1]]},
        "9002": {"o": 301, "u": foodweb_page.PH, "i": 0, "r": 2, "x": 1, "c": "Mammalia",
                 "od": "Carnivora", "s": [["census", 1]]},
        "9003": {"o": 302, "u": foodweb_page.PH, "i": 0, "r": 3, "x": 1, "c": "Mammalia",
                 "od": "Carnivora", "s": [["census", 1]]},
    }  # fmt: skip
    study = {"version": "v-test", "photos": photos}
    page = open_page(browser, next(build_site(tmp_path, vlm=False, study=study)) + "#", study=True)
    page.wait_for_selector("#cards li")
    assert page.evaluate("FoodLoop.studyPreds()") == [
        "Strix varia",
        "Vulpes vulpes",
        "Myodes gapperi",
    ]
    # the grid knows only the owl's pair: the study's predators stand in for it, naming no prey
    assert page.locator(".st2").is_hidden()
    assert page.locator("#classes").is_hidden() and page.locator("#groups").is_hidden()
    heads = page.locator("#preds .pg > b").evaluate_all("b => b.map(x => x.firstChild.textContent)")
    assert heads == ["Mammals", "Birds"]
    chips = page.locator("#preds .pc").evaluate_all("b => b.map(x => x.getAttribute('aria-label'))")
    assert chips[0] == "All 3 predators, 3 photos, 0 answered"
    assert "Red Fox, 1 photo, 0 answered" in chips
    page.click("#focusb")  # the picker folds behind one button while labelling
    assert page.locator("#preds .pnow").is_hidden()
    page.locator("#preds .pc", has_text="Red Fox").click()
    page.wait_for_function("document.querySelectorAll('#cards li').length === 1")
    assert page.locator("#cand").inner_text() == "1 photo left for Red Fox."
    now = page.locator("#preds .pnow span").inner_text()
    assert now == "Labelling Red Fox: 1 photo, 0 answered"
    page.locator("#preds .pnow button").click()
    page.wait_for_function("document.querySelectorAll('#cards li').length === 3")
    # the order rows, still built under the hood for the model study, know the fox
    page.evaluate("FoodLoop.setClass('Mammalia')")
    page.locator("#groups a", has_text="Carnivora").wait_for(state="attached")
    chips = page.locator("#groups a").evaluate_all("b => b.map(x => x.textContent)")
    assert [c for c in chips if "Carnivora" in c][0].endswith("(2)")
    assert not any("Vulpes" in c for c in chips)  # the orders, not a species drilled out of one
    assert page.locator("#classes a", has_text="Mammals").inner_text().endswith("(2)")
    assert page.errors == []


def test_study_photos_without_a_class_or_order_still_load(browser, tmp_path, monkeypatch):
    photos = {
        "9001": {"o": 300, "u": foodweb_page.PH, "i": 0, "r": 1, "x": 1, "s": [["census", 1]]}
    }
    obs = json.loads(json.dumps(foodweb_page.OBS))
    obs["obs"] = [{**{k: v for k, v in obs["obs"][0].items() if k != "f"}, "id": 300, "k": "model"}]
    monkeypatch.setattr(foodweb_page, "OBS", obs)
    monkeypatch.setattr(foodweb_page, "TEXT", {"fetched": "2026-11-13", "n": 0, "obs": []})
    study = {"version": "v-test", "photos": photos}
    page = open_page(browser, next(build_site(tmp_path, vlm=False, study=study)) + "#", study=True)
    page.wait_for_selector("#cards li")
    assert page.errors == []


def test_an_unsent_answer_says_so_and_is_sent_on_the_next_visit(browser, tmp_path, monkeypatch):
    page = _study_page(browser, tmp_path, monkeypatch)
    page.down = True
    page.keyboard.press("2")
    # the status line, not the card's own line: that one can say so before the post has failed
    page.wait_for_function("document.querySelector('#cand').textContent.includes('not sent yet')")
    late = "1 answer not sent yet. Kept in this browser and sent again later."
    assert page.inner_text("#cand").endswith(late)  # the card's own line is hidden in the study
    page.down = False
    page.reload()
    page.wait_for_function("!JSON.parse(localStorage.getItem('wtid-loop')).ann[1].out")
    assert "not sent" not in page.inner_text("#cand")
    assert [r["label"] for r in page.rows] == ["not_eating"]
    assert page.errors == []


def test_an_answer_that_gets_through_takes_the_unsent_ones_with_it(browser, tmp_path, monkeypatch):
    page = _served(browser, tmp_path, monkeypatch)[2]  # one answer sent
    page.down = True
    page.keyboard.press("3")
    page.wait_for_function("document.querySelector('#cand').textContent.includes('1 answer not')")
    page.down = False
    page.keyboard.press("1")
    page.wait_for_function("!document.querySelector('#cand').textContent.includes('not sent')")
    page.wait_for_function(
        "Object.values(JSON.parse(localStorage.getItem('wtid-loop')).ann).every(a => !a.out)"
    )
    assert sorted(r["label"] for r in page.rows)[:2] == ["cannot_tell", "no_predator"]
    assert page.errors == []


def test_key_4_on_a_study_card_opens_the_picker_with_no_guess(browser, tmp_path, monkeypatch):
    page = _study_page(browser, tmp_path, monkeypatch)
    page.keyboard.press("4")
    assert page.locator("#cards li").first.locator(".which input").input_value() == ""
    assert page.evaluate("FoodLoop.csv()").strip().count("\n") == 0  # not saved until Confirm
    page.keyboard.press("Escape")
    page.locator("#cards li").first.locator(".which .ok").click()  # nothing picked: the list opens
    assert (
        page.locator("#cards li").first.get_by_role("combobox").get_attribute("aria-expanded")
        == "true"
    )
    assert page.evaluate("FoodLoop.csv()").strip().count("\n") == 0
    assert page.errors == []


def test_the_prey_picked_on_a_study_card_stays_in_the_box(browser, tmp_path, monkeypatch):
    page = _study_page(browser, tmp_path, monkeypatch)
    page.keyboard.press("4")
    box = page.locator("#cards li").first.locator(".which input")
    box.press("ArrowDown")
    box.press("Enter")
    assert box.input_value() != ""  # the study card has no other line that names the pick
    page.keyboard.press("Enter")  # the pick moved focus to Confirm
    assert page.evaluate("FoodLoop.csv()").strip().count("\n") == 1
    assert page.errors == []


def test_study_mode_hides_the_question_and_section_4_and_folds_the_filters(
    browser, tmp_path, monkeypatch
):
    page = _study_page(browser, tmp_path, monkeypatch)
    page.set_viewport_size({"width": 1400, "height": 900})
    assert "study" in page.evaluate("document.body.className")
    qf = page.locator("#qf")
    for sel in ("#modes", "#s1", ".st4"):
        assert page.locator(sel).is_hidden()
    assert qf.locator("summary").is_hidden()
    for sel in ("#classes", ".st2", ".about"):  # folded behind one button while labelling
        assert page.locator(sel).is_hidden()
    assert page.locator("#export").is_visible()
    page.click("#focusb")
    for sel in ("#classes", ".st2", ".about"):
        assert page.locator(sel).is_visible()
    page.reload()
    page.wait_for_selector("#cards li")
    assert page.locator("#classes").is_visible()  # the choice is remembered
    assert page.inner_text("#s3").endswith("Photos to label")
    assert page.errors == []


def test_a_study_card_shows_the_photo_beside_the_answers_and_stacks_on_a_phone(
    browser, tmp_path, monkeypatch
):
    page = _study_page(browser, tmp_path, monkeypatch)
    page.set_viewport_size({"width": 1400, "height": 900})

    def box(sel):
        return page.locator("#cards li").first.locator(sel).first.bounding_box()

    ph, mk = box("figure"), box(".mk")
    assert ph["x"] < mk["x"] and ph["width"] > 300
    page.set_viewport_size({"width": 390, "height": 844})
    ph, mk = box("figure"), box(".mk")
    assert mk["y"] > ph["y"] + ph["height"] - 1


def test_a_class_with_no_study_photos_is_hidden_and_the_others_show_their_counts(
    browser, tmp_path, monkeypatch
):
    page = _study_page(browser, tmp_path, monkeypatch)
    assert page.locator("#classes a", has_text="Insects").is_hidden()
    assert page.locator("#classes a", has_text="Birds").inner_text() == "Birds (1)"
    assert page.locator("#classes a").first.inner_text() == "All classes (1)"


def test_the_prey_box_keeps_its_width_on_a_touch_screen(browser, tmp_path, monkeypatch):
    monkeypatch.setattr(foodweb_page, "VLM", {"model": "t", "obs": {"1": {"p": 0.99, "prey": []}}})
    ctx = browser.new_context(has_touch=True, viewport={"width": 390, "height": 800})
    page = ctx.new_page()
    page.route("https://script.google.com/**", lambda r: r.abort())
    page.goto(next(build_site(tmp_path)) + HASH)
    page.wait_for_selector("#cards li")
    sign(page)
    page.keyboard.press("4")
    assert page.locator("#cards li .cb input").first.bounding_box()["width"] > 150
    ctx.close()


def test_a_class_with_no_study_photos_names_the_filter_not_a_finish(browser, tmp_path, monkeypatch):
    page = _study_page(browser, tmp_path, monkeypatch)
    page.click("#focusb")
    assert page.locator(
        "#classes a", has_text="Insects"
    ).is_hidden()  # not offered, a link still reaches it
    page.evaluate("location.hash='#class=Insecta'")
    page.locator("#classes a", has_text="Insects").wait_for()
    assert page.locator("#qf summary").text_content().endswith("Insects")
    assert page.inner_text("#cand").startswith(
        "No photos to answer in this class. Pick All classes"
    )
    assert page.errors == []


def _served(browser, tmp_path, monkeypatch, part=""):
    """The model study ids in the order this reader gets them, and the ones its csv marks shared."""
    obs = json.loads(json.dumps(foodweb_page.OBS))
    model = {k: v for k, v in obs["obs"][0].items() if k != "f"}
    obs["obs"] = [{**model, "id": i, "k": "model"} for i in IDS]
    monkeypatch.setattr(foodweb_page, "OBS", obs)
    monkeypatch.setattr(foodweb_page, "TEXT", {"fetched": "2026-11-13", "n": 0, "obs": []})
    hints = {str(i): {"p": i / 1000, "prey": []} for i in IDS}  # best first is the highest id down
    monkeypatch.setattr(foodweb_page, "VLM", {"model": "t", "obs": hints})
    page = open_page(browser, next(build_site(tmp_path)) + "#" + part, study=True)
    page.wait_for_selector("#cards li")
    drawn = page.locator("#cards li > figure > a").evaluate_all("a => a.map(x => +x.dataset.id)")
    page.keyboard.press("2")
    row = page.evaluate("FoodLoop.csv()").strip().split("\n")[1]
    assert page.errors == []
    marked = {int(row.split('"')[1]): row.rsplit(",", 1)[1].strip('"')}
    return drawn + page.evaluate("FoodLoop.left()"), marked, page


IDS = range(300, 700)


def test_the_model_study_is_served_in_a_fixed_order_that_hides_the_models_score(
    browser, tmp_path, monkeypatch
):
    first, _, page = _served(browser, tmp_path, monkeypatch)
    assert page.inner_text("#cand") == "1 of 400 photos answered."  # counted after each answer
    assert sorted(first) == list(IDS)
    for order in (first, _served(browser, tmp_path, monkeypatch, "part=1/1")[0]):
        down = sum(order[i] > order[i + 1] for i in range(len(order) - 1))  # best first: all
        assert 150 < down < 250
    page.reload()  # the same browser keeps its order
    page.wait_for_selector("#cards li")
    drawn = page.locator("#cards li > figure > a").evaluate_all("a => a.map(x => +x.dataset.id)")
    assert drawn + page.evaluate("FoodLoop.left()") == first[1:]


def test_a_clicked_answer_moves_on_so_the_next_key_answers_the_next_photo(
    browser, tmp_path, monkeypatch
):
    page = _served(browser, tmp_path, monkeypatch)[2]
    page.locator("#cards li.cur .mk button", has_text="Not eating").click()
    assert page.locator("#cards li.cur.done").count() == 0
    page.keyboard.press("3")
    said = page.locator("#cards li.done .res").all_inner_texts()  # each line reads as its button
    assert said == ["Not eating", "Not eating", "Cannot tell"]
    labels = [r.split(",")[-3] for r in page.evaluate("FoodLoop.csv()").strip().split("\n")[1:]]
    assert sorted(labels) == ['"cannot_tell"', '"not_eating"', '"not_eating"']
    assert page.errors == []


def test_a_class_filter_counts_the_shown_photos_as_left_to_answer(browser, tmp_path, monkeypatch):
    page = _served(browser, tmp_path, monkeypatch)[2]
    page.click("#focusb")
    page.locator("#classes a", has_text="Birds").click()
    page.wait_for_selector("#cards li")
    left = len(page.evaluate("FoodLoop.left()")) + page.locator("#cards li").count()
    assert left == 399 and page.inner_text("#cand") == "399 photos left for Birds."
    assert page.inner_text("#classes a[aria-checked=true]") == "Birds (399)"  # not the answered one
    page.queue = {"done": page.evaluate("FoodLoop.left()")[-2:], "more": []}  # Sheet-retired
    page.reload()
    page.wait_for_selector("#cards li")
    left = len(page.evaluate("FoodLoop.left()")) + page.locator("#cards li").count()
    assert left == 397 and page.inner_text("#classes a[aria-checked=true]") == "Birds (397)"
    assert page.errors == []


def test_a_study_photo_whose_field_names_the_pair_is_not_served_last(
    browser, tmp_path, monkeypatch
):
    obs = json.loads(json.dumps(foodweb_page.OBS))
    obs["obs"] = [{**obs["obs"][0], "id": i} for i in IDS]  # every other one keeps its field
    for o in obs["obs"][::2]:
        o.pop("f")
        o["k"] = "model"
    monkeypatch.setattr(foodweb_page, "OBS", obs)
    monkeypatch.setattr(foodweb_page, "TEXT", {"fetched": "2026-11-13", "n": 0, "obs": []})
    hints = {str(i): {"p": 0.9, "prey": []} for i in IDS}
    monkeypatch.setattr(foodweb_page, "VLM", {"model": "t", "obs": hints})
    page = open_page(browser, next(build_site(tmp_path)) + "#", study=True)
    page.wait_for_selector("#cards li")
    drawn = page.locator("#cards li > figure > a").evaluate_all("a => a.map(x => +x.dataset.id)")
    order = drawn + page.evaluate("FoodLoop.left()")
    assert len(order) == 400
    assert 60 < sum(i % 2 for i in order[:200]) < 140  # the order would tell which have a field
    assert page.errors == []


def test_the_shared_queue_skips_done_photos_and_asks_unclear_ones_again(
    browser, tmp_path, monkeypatch
):
    order = _served(browser, tmp_path, monkeypatch)[0]
    common, rest = order[:50], order[50:]
    done, more = rest[:100], rest[-5:]

    def queued(page):
        page.queue = {"done": done + common[:3], "more": more}
        page.reload()
        page.wait_for_selector("#cards li")
        drawn = page.locator("#cards li > figure > a").evaluate_all(
            "a => a.map(x => +x.dataset.id)"
        )
        return drawn + page.evaluate("FoodLoop.left()")

    page = _served(browser, tmp_path, monkeypatch)[2]
    got = queued(page)
    answered = {int(i) for i in page.evaluate("Object.keys(FoodLoop.S.ann)")}
    assert not set(done) & set(got) and len(answered) == 1
    assert set(got[:49]) == set(common) - answered  # the common set stays, and comes first
    assert set(got[-5:]) == set(more)  # a full pass first, then the photos wanting another answer
    page.fill("#who", "Ada")
    page.press("#who", "Tab")
    page.locator("#cards li").first.click()
    page.keyboard.press("2")
    page.wait_for_function("document.querySelector('#cards li .sum').textContent.endsWith('Sent')")
    row = page.rows[-1]
    assert row["name"] == "Ada" and len(row["annotator"]) == 8 and row["part"] == ""
    assert page.errors == []


def test_the_common_set_goes_to_all_a_shared_photo_to_two_and_the_rest_to_one(
    browser, tmp_path, monkeypatch
):
    parts = [_served(browser, tmp_path, monkeypatch, f"part={i}/3") for i in (1, 2, 3)]
    ids = [p[0] for p in parts]
    times = {i: sum(i in s for s in ids) for i in IDS}
    common = {i for i in IDS if times[i] == 3}
    shared = {i for i in IDS if times[i] == 2}
    assert len(common) == 50 and 15 <= len(shared) <= 60 and set(times.values()) == {1, 2, 3}
    assert all(set(order[:50]) == common for order in ids)  # the common set comes first
    for n, mine in enumerate(ids):
        assert {i for i in IDS if i % 3 == n} <= set(mine)  # every photo keeps its owner
    # the csv marks the card each part answered: all, shared with one other, or neither
    want = {**dict.fromkeys(shared, "1"), **dict.fromkeys(common, "all")}
    assert all(v == want.get(i, "") for p in parts for i, v in p[1].items())
    # a part link is the annotator's page: no question, web or network
    page = parts[0][2]
    assert not page.locator(".st1, .st2, .st4").first.is_visible()
    assert page.locator("#export").is_visible()
    assert "of 3." in page.locator("#cand").inner_text()


def test_a_study_photo_that_does_not_load_asks_for_a_reload(browser, tmp_path, monkeypatch):
    page = _served(browser, tmp_path, monkeypatch)[2]
    page.evaluate("document.querySelector('#cards li.cur img').dispatchEvent(new Event('error'))")
    said = page.locator("#cards li.cur .nophoto").inner_text()
    assert said == "Photo did not load. Reload the page before you answer it."
    assert page.errors == []


def test_the_study_is_laid_out_before_its_data_lands(browser, tmp_path, monkeypatch):
    page = _served(browser, tmp_path, monkeypatch)[2]
    held = []
    page.route("**/metaweb.json", lambda r: held.append(r))
    page.reload(wait_until="domcontentloaded")
    laid = "document.body.classList.contains('study') && document.querySelector('.flow').inert"
    assert page.evaluate(laid)  # no survey layout to jump away from, and no click before the data
    assert page.locator("#classes a").count() == 6
    held[0].continue_()
    page.wait_for_selector("#cards li")
    assert not page.evaluate("document.querySelector('.flow').inert") and page.errors == []


def test_the_class_options_are_links_the_address_follows(browser, tmp_path, monkeypatch):
    page = _served(browser, tmp_path, monkeypatch)[2]
    page.click("#focusb")
    page.locator("#classes a", has_text="Birds").click()
    assert page.evaluate("location.hash") == "#class=Aves"
    page.evaluate("location.hash='#class=all'")  # a link wins over what the browser stored
    page.wait_for_function(
        "document.querySelector('#classes [aria-checked=true]').textContent.startsWith('All')"
    )
    assert page.errors == []
