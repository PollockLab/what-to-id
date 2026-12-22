"""The Food web page in Chromium (the four stages: question, matrix, evidence search, network)."""

import json
import re
from pathlib import Path

import pytest

from what_to_id import page_eating

from . import foodweb_page
from . import test_embeddings_browser as eb
from .foodweb_page import answer, build_site, open_page, show

browser = eb.browser


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    yield from build_site(tmp_path_factory.mktemp("eating-site"), vlm=False)


@pytest.mark.parametrize("old", ["food-web", "eating"])
def test_the_old_addresses_redirect_to_the_predation_page_with_their_query_and_hash(
    browser, base, old
):
    page = browser.new_page()
    page.goto(base.replace("predation", old) + "?plants=inat#q=eats&x=Strix")
    page.wait_for_url("**/predation.html?plants=inat#q=eats&x=Strix")
    assert page.locator("h1").inner_text() == "Food web in BC"
    assert [a.inner_text() for a in page.locator("nav.site-nav a").all()].count("Predation") == 1


@pytest.mark.parametrize("old", page_eating.OLD_NAMES)
def test_the_redirect_pages_keep_the_query_and_the_hash(tmp_path, old):
    for f in (page_eating.OBS_FILE, page_eating.METAWEB_FILE):
        (tmp_path / f).write_text("{}")
    page_eating.build(tmp_path)
    html = (tmp_path / old).read_text()
    assert "location.replace('predation.html'+location.search+location.hash)" in html
    assert "<title>Predation</title>" in html and ">Predation</a>" in html


def test_a_matrix_cell_click_asks_does_x_eat_y_and_highlights_the_cell(browser, base):
    page = open_page(browser, base)
    page.wait_for_selector("#mx td button")
    page.locator("#mx td button[aria-label*='Strix and House Mouse']").first.click()
    page.wait_for_selector("#mx td.sel")
    assert "x=Strix&y=Mus%20musculus" in page.evaluate("location.hash")
    assert page.locator("#mx td.sel").count() == 1 and page.locator("#mx td.sel.ev").count() == 1
    assert page.locator("#sent input").nth(1).input_value() == "House Mouse"
    assert page.inner_text("#netnote") == "Strix eating House Mouse: photographed before."
    assert page.errors == []


def draw_all(page):
    page.wait_for_selector("#cards li", state="attached")
    if page.locator("#draw").is_visible():  # hidden once nothing is left to draw
        page.click("#draw")


def test_the_example_chips_ask_the_questions_of_the_figure(browser, base):
    page = open_page(browser, base)
    page.click("#try button:has-text('Barred Owl')")
    page.wait_for_function("location.hash.includes('q=eats')")
    assert page.locator("#try button").count() == 1  # the frog and the crow are not in this metaweb


@pytest.mark.parametrize(
    "hash_, values",
    [
        ("#q=eats", ["Barred Owl"]),
        ("#q=eats&x=0", ["Barred Owl"]),
        ("#q=eats&x=nonsense", ["Barred Owl"]),
        ("#q=eats&x=1", ["Barred Owl"]),  # a taxon id
        ("#q=eats&x=barred owl", ["Barred Owl"]),  # a common name
        ("#q=eaten", ["House Mouse"]),
        ("#q=eaten&y=9999", ["House Mouse"]),
        ("#q=does", ["Barred Owl", "House Mouse"]),  # the prey with the most photos left
        ("#q=does&x=nonsense&y=3", ["Barred Owl", "House Mouse"]),
        ("#q=nonsense", []),
    ],
)
def test_a_blank_zero_or_unknown_taxon_falls_back_to_a_default_and_never_shows_zero(
    browser, base, hash_, values
):
    page = open_page(browser, base + hash_)
    page.wait_for_selector("#mx table")
    assert [i.input_value() for i in page.locator("#sent input").all()] == values
    assert "=0" not in page.evaluate("location.hash") and "=null" not in page.evaluate(
        "location.hash"
    )
    assert page.errors == []


def test_ten_ranked_cards_show_first_and_more_photos_adds_the_rest(browser, base):
    page = open_page(browser, base + "#q=eats&x=Strix varia")
    assert page.inner_text("#cand").startswith("6 candidate observations")  # 16, ten already drawn
    assert page.locator("#cards li").count() == 10
    assert page.inner_text("#draw") == "More photos"
    first = page.locator("#cards li").first
    assert "The field names the pair" in first.inner_text()
    assert first.locator(".mk button").all_inner_texts()[:4] == [
        "Not this predator 1",
        "Not eating 2",
        "Can’t tell 3",
        "Eating 4",
    ]
    assert (
        first.locator("a.open")
        .get_attribute("href")
        .startswith("https://www.inaturalist.org/observations/")
    )
    page.click("#draw")
    assert page.locator("#cards li").count() == 16
    assert page.locator("#draw").is_hidden() and page.inner_text("#cand").startswith("All 16 cards")
    assert page.errors == []


def test_why_drawn_names_the_text_that_mentions_a_candidate(browser, base):
    page = open_page(browser, base + "#q=eats&x=Strix varia")
    draw_all(page)
    why = " ".join(page.locator("#cards li").all_inner_texts())
    assert "Description mentions “mouse”" in why and "Description mentions “myodes”" in why
    assert "The field names Mus, not a species" in why
    page = open_page(browser, base + "#q=eaten&y=Myodes")
    assert page.locator("#cards li").count() >= 1
    assert page.errors == []


def test_the_survey_draws_its_first_ten_on_load_only(browser, base):
    page = open_page(browser, base)
    assert page.locator("#cards li").count() > 0


def test_a_confirmed_mark_hands_off_to_inaturalist_with_a_copyable_name(browser, base):
    stub = (
        "Object.defineProperty(navigator,'clipboard',{configurable:true,"
        "value:{writeText:t=>window.__fail?Promise.reject():(window.__c=t,Promise.resolve())}})"
    )
    page = open_page(browser, base + "#q=eats&x=Strix varia", stub)
    draw_all(page)
    card = page.locator("#cards li", has_text="Description mentions “myodes”")
    assert not card.locator(".hand").is_visible() and show(card).locator("a.open").is_visible()
    answer(card, "Eating")
    card.locator(".which button", has_text="Confirm").click()
    show(card)
    assert card.locator(".hand").is_visible() and not card.locator("a.open").is_visible()
    link = card.locator(".hand a")
    assert link.inner_text() == "Add Eating = Myodes on iNaturalist"
    assert link.get_attribute("href") == "https://www.inaturalist.org/observations/502"
    assert link.get_attribute("target") == "_blank" and "noopener" in link.get_attribute("rel")
    assert "pick Eating" in card.locator(".hand .hint").inner_text()
    assert card.locator(".hand .cs").get_attribute("aria-live") == "polite"
    card.locator(".hand .cp").click()
    assert (
        card.locator(".hand .cs").inner_text() == "Copied"
        and page.evaluate("window.__c") == "Myodes"
    )
    page.evaluate(
        "Object.defineProperty(navigator,'clipboard',{value:{writeText:()=>Promise.reject()}})"
    )
    card.locator(".hand .cp").click()
    assert card.locator(".hand .cs").inner_text() == "Copy failed"
    stored = json.loads(page.evaluate("localStorage.getItem('wtid-loop')"))
    assert stored["ann"]["502"]["v"] == "yes"
    assert page.errors == []


def test_the_eaten_by_field_is_handed_off_when_the_unknown_is_the_predator(browser, base):
    page = open_page(browser, base + "#q=eaten&y=Mus musculus")
    card = page.locator("#cards li", has=page.locator("a[href$='/observations/99']"))
    draw_all(page)  # the field-named pairs come after the other sources
    card = page.locator("#cards li", has=page.locator("a[href$='/observations/99']"))
    answer(card, "Eating")
    assert card.locator(".hand a").inner_text() == "Add Eaten by = Barred Owl on iNaturalist"
    assert "pick Eaten by" in card.locator(".hand .hint").inner_text()
    assert page.errors == []


def test_keys_annotate_and_move_the_current_card(browser, base):
    page = open_page(browser, base + "#q=eats&x=Strix varia")
    cards = page.locator("#cards li")
    assert "cur" in cards.nth(0).get_attribute("class")
    assert cards.nth(0).locator(".ask").inner_text() == "Is Barred Owl eating House Mouse?"
    page.keyboard.press("2")  # not eating: one key finishes the card
    assert cards.nth(0).locator(".res").inner_text() == "Not visible" and "cur" in cards.nth(
        1
    ).get_attribute("class")
    page.keyboard.press("j")
    assert "cur" in cards.nth(2).get_attribute("class")
    page.keyboard.press("k")
    page.keyboard.press("k")
    page.keyboard.press("3")
    assert cards.nth(0).locator(".res").inner_text() == "Can’t tell"
    page.keyboard.press("ArrowRight")  # the arrows move like j and k
    assert "cur" in cards.nth(2).get_attribute("class")
    page.keyboard.press("ArrowLeft")
    assert "cur" in cards.nth(1).get_attribute("class") and page.errors == []


def test_export_is_a_csv_of_the_annotations(browser, base):
    page = open_page(browser, base + "#q=eats&x=Strix varia")
    draw_all(page)
    for i in (0, 1):  # two field cards: not eating
        show(page.locator("#cards li", has=page.locator(f"a[href$='/observations/{i}']")))
        page.keyboard.press("2")
    with page.expect_download() as d:
        page.click("#export")
    rows = Path(d.value.path()).read_text().splitlines()
    assert (
        rows[0] == "observation_id,url,predator,prey,answer,date,"
        "is_predator,is_prey,is_eating,label,model_p,shared"
    )
    assert len(rows) == 3 and rows[1].startswith('"0","https://www.inaturalist.org/observations/0"')
    assert rows[1].split(",")[4] == '"no"' and rows[2].split(",")[4] == '"no"'
    assert all(r.endswith('"yes","yes","no","","",""') for r in rows[1:])  # no label off the study
    assert page.errors == []


def test_an_answer_keeps_the_marks_another_tab_saved_meanwhile(browser, base):
    page = open_page(browser, base + "#q=eats&x=Strix varia")
    draw_all(page)
    page.evaluate(
        "dispatchEvent(new StorageEvent('storage',{key:'wtid-loop',newValue:"
        "JSON.stringify({ann:{'999':{v:'no'}},by:{'/other.html':'Aves'}})}))"
    )
    card = page.locator("#cards li", has_text="Description mentions “myodes”")
    answer(card, "Eating")
    card.locator(".which button", has_text="Confirm").click()
    stored = json.loads(page.evaluate("localStorage.getItem('wtid-loop')"))
    assert stored["ann"]["502"]["v"] == "yes" and stored["ann"]["999"] == {"v": "no"}
    assert stored["by"]["/other.html"] == "Aves"
    assert page.errors == []


@pytest.mark.parametrize(
    "init",
    [
        "localStorage.setItem('wtid-loop','{not json')",
        "localStorage.setItem('wtid-loop','[1,2]')",
        "localStorage.setItem('wtid-loop',JSON.stringify({budget:'x',drawn:5,ann:7}))",
        "Storage.prototype.setItem=function(){throw new Error('quota')}",
        "Object.defineProperty(window,'localStorage',{get(){throw new Error('denied')}})",
    ],
)
def test_the_page_survives_unreadable_or_unwritable_storage(browser, base, init):
    page = open_page(browser, base + "#q=eats&x=Strix varia", init)
    assert page.locator("#cards li").count() >= 1
    page.keyboard.press("2")  # kept for this visit even when the browser cannot store it
    assert page.locator("#cards .res", has_text="Not visible").count() == 1 and page.errors == []


def test_a_photo_that_does_not_load_leaves_a_link_not_alt_text(browser, base):
    page = open_page(browser, base + "#q=eats&x=Strix varia")
    page.evaluate("document.querySelector('#cards img').dispatchEvent(new Event('error'))")
    assert (
        page.locator("#cards li").first.locator(".nophoto").inner_text() == "Photo not shown here"
    )
    assert (
        page.locator("#cards li a")
        .first.get_attribute("href")
        .startswith("https://www.inaturalist.org/")
    )


def test_empty_states_are_written(browser, base):
    page = open_page(browser, base + "#q=does&x=Buteo&y=Myodes")
    assert page.inner_text("#cand").startswith("No photo of this pair yet.")
    assert page.locator("#draw").is_hidden() and page.inner_text("#netnote").startswith(
        "Nothing found yet for Buteo"
    )


@pytest.mark.parametrize("hash_", ["", "#q=eats", "#q=eaten&y=3", "#q=does&x=1&y=3"])
def test_no_taxon_id_is_ever_visible(browser, base, hash_):
    page = open_page(browser, base + hash_)
    page.wait_for_selector("#mx table")
    text = page.inner_text("body") + " ".join(
        page.locator("#mx button, #net title, #sent input").evaluate_all(
            "es => es.map(e => (e.title || '') + ' ' + (e.value || ''))"
        )
    )
    text = re.sub(r"\d{4}-\d\d-\d\d", "", text)  # dates
    assert not re.search(r"\b\d{4,}\b", text), text
    assert page.errors == []


def test_the_page_is_the_predation_tab_and_has_no_kind_switch(base):
    html = page_eating.render()
    assert (
        "<title>Food web:" in html
        and "<h1>Food web in BC</h1>" in html
        and not re.search(r"__[A-Z_]+__", html)
    )
    assert 'href="predation.html" aria-current="page" data-optional' in html
    assert 'id="kind"' not in html and "$('kind')" not in html


def test_the_page_paints_before_the_food_word_file_arrives(browser, base):
    page = browser.new_page()
    page.add_init_script(foodweb_page.ALL_SOURCES)
    held = []
    page.route("**/foodweb-text.json", lambda route: held.append(route))
    page.goto(base + "#q=eats&x=Strix varia")
    page.wait_for_function("window.__food")
    page.wait_for_selector("#mx table")
    assert page.evaluate("!window.__text") and page.inner_text("#cand").startswith("13 candidate")
    assert page.locator("#cards li").count() == 0  # nothing is drawn from a partial search
    held[0].continue_()
    page.wait_for_function("window.__text")
    assert page.locator("#cards li").count() == 10 and page.inner_text("#draw") == "More photos"
    assert page.inner_text("#cand").startswith("6 candidate observations")


def test_the_food_word_file_does_not_block_the_main_thread(browser, base):
    page = browser.new_page()
    held = []
    page.route("**/foodweb-text.json", lambda route: held.append(route))
    page.goto(base)
    page.wait_for_function("window.__food")
    held[0].continue_()
    worst = page.evaluate(
        """async () => {
            let worst = 0, last = performance.now();
            while (!window.__text) {
                await new Promise(r => setTimeout(r, 0));
                const now = performance.now();
                worst = Math.max(worst, now - last);
                last = now;
            }
            return worst;
        }"""
    )
    assert worst < 1000
    assert page.evaluate("1") == 1


def test_the_matrix_has_a_legend_and_full_names_are_reachable(browser, base):
    page = open_page(browser, base + "#q=eats&x=Strix varia")
    assert "photographed" in page.inner_text("#mxkey")
    assert page.get_attribute("#mx", "tabindex") == "0"
    assert page.locator("#mx th button").first.get_attribute("title")
    assert page.locator("#mx th.v button").first.inner_text() in ("House Mouse", "Myodes")


@pytest.fixture(scope="module")
def audit(tmp_path_factory, monkeypatch_module):
    """The sample site plus id 99 as an eating record too, and a "mousetrap" hit."""
    dup = {**foodweb_page.OBS["obs"][0], "id": 99, "f": ["Mus musculus", 3]}
    monkeypatch_module.setattr(
        foodweb_page, "OBS", {**foodweb_page.OBS, "obs": [*foodweb_page.OBS["obs"], dup]}
    )
    text = {
        **foodweb_page.TEXT,
        "obs": [*foodweb_page.TEXT["obs"], foodweb_page.hit(504, "Barred Owl near a mousetrap")],
    }
    monkeypatch_module.setattr(foodweb_page, "TEXT", text)
    yield from build_site(tmp_path_factory.mktemp("audit-site"), vlm=False)


@pytest.fixture(scope="module")
def monkeypatch_module():
    with pytest.MonkeyPatch.context() as m:
        yield m


def test_a_word_that_only_starts_with_a_candidate_is_not_a_mention(browser, audit):
    page = open_page(browser, audit + "#q=eats&x=Strix varia")
    draw_all(page)
    card = page.locator("#cards li", has=page.locator("a[href$='/observations/504']")).inner_text()
    assert "Description or tags mention food" in card and "mentions" not in card


def test_a_food_word_alone_names_no_prey_and_quotes_the_word(browser, audit):
    page = open_page(browser, audit + "#q=eats&x=Strix varia")
    draw_all(page)
    card = page.locator("#cards li", has=page.locator("a[href$='/observations/503']")).inner_text()
    # no prey name matched: not the predator's top metaweb prey (House Mouse)
    assert "Barred Owl may be eating something" in card and "House Mouse" not in card
    assert "Tags mention “predation”" in card and page.errors == []


def test_an_observation_with_both_fields_is_one_card(browser, audit):
    page = open_page(browser, audit + "#q=eats&x=Strix varia")
    draw_all(page)
    assert page.locator("#cards li", has=page.locator("a[href$='/observations/99']")).count() == 1


def test_a_hub_with_few_partners_gets_the_small_star(browser, base):
    page = open_page(browser, base + "#q=eats&x=Strix")
    assert page.get_attribute("#net svg", "viewBox") == "0 0 380 300"


def test_answering_the_last_card_shows_the_next_ten(browser, base):
    page = open_page(browser, base + "#q=eats&x=Strix varia")
    for _ in range(10):
        page.keyboard.press("2")
    assert page.locator("#cards li").count() == 16 and page.errors == []


def test_sections_two_and_four_collapse_to_one_line_summaries_on_a_phone(browser, base):
    page = open_page(browser, base + "#q=eats&x=Strix varia")
    assert page.locator("details.fold[open]").count() == 2
    assert not page.locator(".one").first.is_visible()
    page.close()
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.goto(base + "#q=eats&x=Strix varia")
    page.wait_for_function("window.__food && window.__text")
    assert page.locator("details.fold[open]").count() == 0
    assert page.inner_text("#s2sum") == "2 cells, 1 photographed."
    assert page.inner_text("#s4sum").endswith("confirmed here.")
    assert page.locator("#mx table").is_hidden()
    page.click("#s2")
    assert page.locator("#mx table").is_visible() and not page.locator("#s2sum").is_visible()


@pytest.fixture(scope="module")
def words(tmp_path_factory, monkeypatch_module):
    """An owl eating shrimp (a Caridea) and "Butterflies and Moths", with credit hits."""
    meta = {
        **foodweb_page.META,
        "pairs": [
            *foodweb_page.META["pairs"],
            ["Strix", "Pandalus danae", 0.5],
            ["Strix", "Lepidoptera", 0.4],
        ],
        "common": {**foodweb_page.META["common"], "Lepidoptera": "Butterflies and Moths"},
        "parent": {
            **foodweb_page.META["parent"],
            "Pandalus danae": "Pandalidae",
            "Pandalidae": "Caridea",
            "Caridea": "Decapoda",
        },
    }
    texts = {
        601: "A moth for the owl",
        602: "Caught a shrimp",
        603: "Caught a crab",
        604: "Caught by @sam, a fine owl",
        605: "Photo by @sam eating lunch. A barred owl",
    }
    text = {**foodweb_page.TEXT, "obs": [foodweb_page.hit(i, d) for i, d in texts.items()]}
    monkeypatch_module.setattr(foodweb_page, "META", meta)
    monkeypatch_module.setattr(foodweb_page, "TEXT", text)
    yield from build_site(tmp_path_factory.mktemp("words-site"), vlm=False)


def card_of(page, i):
    return page.locator(
        "#cards li", has=page.locator(f"a[href$='/observations/{i}']")
    ).text_content()


def test_a_singular_in_the_text_matches_a_plural_common_name(browser, words):
    page = open_page(browser, words + "#q=eats&x=Strix varia")
    draw_all(page)
    card = card_of(page, 601)
    assert "Barred Owl may be eating Butterflies and Moths" in card and "mentions “moths”" in card


def test_a_group_word_names_the_group_only_when_the_predator_eats_in_it(browser, words):
    page = open_page(browser, words + "#q=eats&x=Strix varia")
    draw_all(page)
    assert "Barred Owl may be eating Caridea" in card_of(page, 602)
    assert "mentions “shrimp”" in card_of(page, 602)
    assert "Barred Owl may be eating Brachyura" in card_of(page, 603)  # no pair needed


def test_a_credit_is_not_a_food_word(browser, words):
    page = open_page(browser, words + "#q=eats&x=Strix varia")
    draw_all(page)
    card = card_of(page, 605)
    assert "Description or tags mention food" in card and "mentions “" not in card
    assert page.locator("#cards a[href$='/observations/604']").count() == 0  # only "caught"
    assert page.errors == []


@pytest.fixture(scope="module")
def described(tmp_path_factory, monkeypatch_module):
    """Model and field records the description also names, and prey with no metaweb pair."""
    meta = {
        **foodweb_page.META,
        "pairs": [
            *foodweb_page.META["pairs"],
            ["Strix", "Pandalus danae", 0.5],
            ["Buteo", "Columba livia", 0.3],
        ],
        "common": {**foodweb_page.META["common"], "Columba livia": "Rock Pigeon"},
        "parent": {**foodweb_page.META["parent"], "Pandalus danae": "Caridea"},
    }
    base = {**foodweb_page.OBS["obs"][0], "id": 0, "k": "model", "np": 1}
    obs = {
        **foodweb_page.OBS,
        "obs": [
            *foodweb_page.OBS["obs"],
            {**base, "id": 701},  # the model guesses a mouse, the description says shrimp
            {**base, "id": 702, "k": "eating", "f": ["Mus musculus", 3]},  # the field says mouse
        ],
    }
    texts = {
        701: "Eating a shrimp",
        702: "Eating a shrimp",
        703: "Eating a damselfly",
        704: "Eating a rock pigeon",
        705: "A hornet kills and eats the barred owl",
    }
    vlm = {**foodweb_page.VLM, "obs": {"701": {"p": 0.9, "prey": [["Mus musculus", 0.6]]}}}
    text = {**foodweb_page.TEXT, "obs": [foodweb_page.hit(i, d) for i, d in texts.items()]}
    for name, val in (("META", meta), ("OBS", obs), ("TEXT", text), ("VLM", vlm)):
        monkeypatch_module.setattr(foodweb_page, name, val)
    yield from build_site(tmp_path_factory.mktemp("described-site"), vlm=False)


def test_a_prey_the_field_names_wins_over_the_one_the_description_names(browser, described):
    page = open_page(browser, described + "#q=eats&x=Strix varia")
    draw_all(page)
    card = card_of(page, 701)
    assert "Barred Owl may be eating Caridea" in card and "Very likely feeding" not in card
    assert "Barred Owl eats House Mouse" in card_of(page, 702)
    assert page.locator("#cards li", has=page.locator("a[href$='/observations/701']")).count() == 1


def test_a_prey_without_a_metaweb_pair_is_named_from_the_description(browser, described):
    page = open_page(browser, described + "#q=eats&x=Strix varia")
    draw_all(page)
    assert "Barred Owl may be eating Zygoptera" in card_of(page, 703)
    assert "Barred Owl may be eating Rock Pigeon" in card_of(page, 704)


def test_the_victim_of_another_animal_names_no_prey_for_itself(browser, described):
    page = open_page(browser, described + "#q=eats&x=Strix varia")
    draw_all(page)
    assert "Barred Owl may be eating something" in card_of(page, 705)
