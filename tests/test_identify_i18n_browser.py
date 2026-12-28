"""Identify's language and names settings in Chromium: the gear's popover switches the page to
French (text, <html lang>, species' French names from the build) and sets how names show, both
kept over a reload, and none of it moves a card. iNaturalist is stubbed."""

import numpy as np
import pytest

from what_to_id import page_identify, pool_levels, taxonomy

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_map_picker as mp
from .embeddings_fixture import pool_frame
from .test_map_leaderboard_fr_browser import SLOW

browser = eb.browser
HELP = "#helpb"  # its aria-label is "About this page"
PAGE_TIP = (
    "How well a 25 km cell is recorded for this group, in observer-days: one person recording on"
    " one day, Research Grade only. By rule of thumb, about 30 make a complete checklist."
)
FR = {1000 + k: f"Commun {k}" for k in range(7)}


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """A site whose species have English and French common names."""
    pytest.importorskip("pyarrow")
    root = tmp_path_factory.mktemp("identify-i18n")
    ids = np.random.default_rng(1).choice(2**32 - 2, 600, replace=False) + 1
    score = np.random.default_rng(2).normal(size=600).astype("float32")
    frame = pool_frame(ids)
    frame["common_name"] = frame["taxon_id"].map(lambda t: f"Common {t - 1000}")
    server, _ = ib.serve(root, frame, score)
    taxonomy.save_fr(FR, root / "fr.json")
    pool_levels.build(root, parquet=root / "identify.parquet", fr=root / "fr.json")
    page_identify.build(root)
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def set_to(page, name, value):
    """Click a header language link, or pick a names radio in the Names popover (reloads)."""
    with page.expect_event("load"):
        if name == "lang":
            page.click(f'.lng a[lang="{value}"]')
        else:
            page.click("#setb")
            page.locator(f'#setpop input[name="{name}"][value="{value}"]').check(force=True)
    page.wait_for_function(eb.POOL + " && __identify.ids().length > 0")


def common(page):
    """The common names of the cards drawn (the hidden .com line the panel shows)."""
    return page.evaluate(
        "[...document.querySelectorAll('#grid .card .title .com')].map(e=>e.textContent)"
    )


def test_french_changes_the_text_and_lang_and_survives_a_reload(browser, site):
    page = ib.open_identify(browser, site)
    assert page.evaluate("document.documentElement.lang") == "en"
    en = page.get_attribute(HELP, "aria-label")
    assert page.text_content("#hmenu li:last-child a") == "How it works"
    assert page.get_attribute(".lng [aria-current]", "lang") == "en"
    assert set(common(page)) <= {f"Common {k}" for k in range(7)} and common(page)
    set_to(page, "lang", "fr")
    assert page.evaluate("document.documentElement.lang") == "fr"
    fr = page.get_attribute(HELP, "aria-label")
    assert fr and fr != en
    assert (
        page.text_content("#setb").strip() == "Noms"
        and page.text_content("#seth") == "Noms des espèces"
    )
    assert set(common(page)) <= set(FR.values()) and common(page)  # the build's French names
    page.reload()
    page.wait_for_function(eb.POOL + " && __identify.ids().length > 0")
    assert page.evaluate("document.documentElement.lang") == "fr"
    assert page.get_attribute(HELP, "aria-label") == fr
    assert page.get_attribute(".lng [aria-current]", "lang") == "fr"
    assert (
        page.locator(".lng a[href]").get_attribute("lang") == "en"
    )  # only the other one is a link
    assert page.text_content("#hmenu li:last-child a") == "Comment ça marche"
    # the share button's copied tick and its fallback prompt, set in carry.js
    said = page.evaluate("['Link copied','Copy this link'].map(I18N.tr)")
    assert said == ["Lien copié", "Copiez ce lien"]
    assert not page.errors
    set_to(page, "lang", "en")  # and back
    assert (
        page.get_attribute(HELP, "aria-label") == en
        and page.evaluate("document.documentElement.lang") == "en"
    )


def test_french_has_every_explanation_the_page_offers(browser, site):
    page = ib.open_identify(browser, site)
    set_to(page, "lang", "fr")
    page.click("#tabs [data-explain=level-might-be-wrong]")  # its kinds have their own
    page.wait_for_selector("#kind [data-explain]")
    left = page.evaluate(
        "(G => [...document.querySelectorAll('[data-explain]')]"
        ".flatMap(e => (G[e.dataset.explain] || []).slice(0, 2)).concat('More')"
        ".filter(s => s && I18N.tr(s) === s))"
        "(JSON.parse(document.getElementById('explain-data').textContent))"
    )
    assert left == []
    # one card's kind label is singular; the kind control above the cards keeps the plural
    page.wait_for_selector("#grid .card .kind", state="attached")
    assert page.locator("#grid .card .kind").first.text_content() == "Peut-être mal étiquetée"
    assert "Peut-être mal étiquetées" in page.inner_text("#kind")


def _french(bc):
    """The scripts that make a map page French, as page_map puts them ahead of the control's."""
    fr = (page_identify.ASSETS / "identify_fr.js").read_text()
    fr += (page_identify.ASSETS.parent / "map_assets" / "map_fr.js").read_text()
    i18n = (page_identify.ASSETS / "identify_i18n.js").read_text()
    return page_identify.fill_region(fr, bc) + i18n


def test_the_map_control_is_french_wherever_the_reader_chose_french(browser):
    # Identify's Où panel frames the map bare, which reads the language from the same storage key
    ctx = browser.new_context()
    ctx.add_init_script("localStorage.setItem('wtid-lang', 'fr')")
    fr = _french(False)
    words = (
        "[...document.querySelectorAll('.area button:not(.atog), .afile')].map(e => e.textContent)"
    )
    pg = mp._page(ctx, "?embed=1&bare=1#place=6712", fr)
    assert pg.evaluate(words) == [
        "Où",
        "Tracer",
        "Téléverser une zone",
        "Terminer",
        "Annuler",
        "Effacer la zone",
        "Tout effacer",
    ]
    box = pg.get_by_role("combobox")
    assert box.get_attribute("placeholder") == "Trouver des parcs"
    assert box.get_attribute("aria-label") == "Parcs et aires protégées"
    box.focus()
    pg.wait_for_selector("[role=option]")
    heads = pg.eval_on_selector_all(".ahead", "e => e.map(x => x.textContent)")
    assert heads == ["Dans la vue", "Tous les parcs"] and pg.errors == []
    assert pg.text_content(".ahdr span") == "0 sélectionné"
    alone = mp._page(ctx, "#place=6712", fr)  # the map's own page follows the reader too
    assert alone.evaluate(words)[:3] == ["Où", "Tracer", "Téléverser une zone"]
    assert mp._page(ctx, "?lang=en#place=6712", fr).evaluate(words)[:2] == ["Where", "Draw"]
    bc = mp._page(ctx, "?embed=1&bare=1", _french(True))
    assert bc.evaluate(words)[:3] == ["Où", "Tracer", "Téléverser une zone"]
    assert bc.get_by_role("combobox").get_attribute("placeholder") == "Trouver des parcs"
    ctx.close()
    ctx = browser.new_context(locale="fr-CA")  # a French browser alone, nothing chosen
    alone = mp._page(ctx, "#place=6712", fr)
    assert alone.evaluate(words)[:3] == ["Où", "Tracer", "Téléverser une zone"]
    ctx.close()


def test_french_counts_translate_the_tab_names_and_leave_bare_numbers_alone(browser, site):
    page = ib.open_identify(browser, site)
    set_to(page, "lang", "fr")
    tr = "s => I18N.tr(s)"
    assert page.evaluate(tr, "Might be mislabelled (12)") == "Peut-être mal étiquetées (12)"
    assert page.evaluate(tr, "All needing ID 7") == "Toutes à identifier 7"
    assert page.evaluate(tr, "(12)") == "(12)" and page.evaluate(tr, "12") == "12"
    # the count line's " of N records" with no per-species part (All needing ID), and with one
    assert page.evaluate(tr, "of 7 records") == "sur 7 observations"
    assert page.evaluate(tr, "· 3 per species of 1 records") == "· 3 par espèce sur 1 observation"
    assert page.evaluate(tr, "Kind of possible error") == "Genre d'erreur possible"
    assert page.evaluate(tr, PAGE_TIP).startswith("À quel point une cellule de 25 km")
    gap = "Survey days: 4 of 30 observer-days in this 25 km cell. Keep cells with 4 or fewer"
    assert page.evaluate(tr, gap).endswith("Garder les cellules avec 4 ou moins")
    assert page.evaluate(tr, "4/30 days") == "4/30 jours"
    shares = "['0.5%', '<0.1%', '40%', '1.0.1', '0,5 %'].map(I18N.tr)"
    assert page.evaluate(shares) == ["0,5\u00a0%", "<0,1\u00a0%", "40\u00a0%", "1.0.1", "0,5 %"]
    assert page.evaluate(tr, "30 make a checklist (where-to-blitz)").startswith("30 donnent")


def test_a_failed_post_gives_its_reason_in_french(browser, site):
    page = ib.open_identify(browser, site)
    set_to(page, "lang", "fr")
    lines = ["Not posted: iNaturalist did not answer", "Not withdrawn. iNaturalist did not answer"]
    said = page.evaluate("l => l.map(s => I18N.tr(s))", lines)
    assert said == [
        "Non publié : iNaturalist n'a pas répondu",
        "Non retiré. iNaturalist n'a pas répondu",
    ]


def test_french_has_the_empty_card_panel_and_link_lines(browser, site):
    page = ib.open_identify(browser, site)
    set_to(page, "lang", "fr")
    tr = "s => I18N.tr(s)"
    keys = page.evaluate("IdentifyText.keys")
    for en in (
        "No records here: zoom out or widen the filters.",
        "No records match these filters.",
        "Identify on iNaturalist",
        "iNaturalist is busy, trying again…",
        "Loading records…",
        "More like this",
        "Confirmed look-alikes",
        "No range map",
        "Zoom in on photo 2 of 11 (z)",
        "Zoom out of photo 2 of 11 (z)",
        "bob on iNaturalist (opens in a new tab)",
        "Observation 5 on iNaturalist (opens in a new tab)",
        keys,
    ):
        assert page.evaluate(tr, en) != en, en
    assert page.evaluate(tr, "Zoom in on photo 2 of 11 (z)") == "Agrandir la photo 2 sur 11 (z)"
    assert page.evaluate(tr, "bob on iNaturalist (opens in a new tab)") == (
        "bob sur iNaturalist (s'ouvre dans un nouvel onglet)"
    )


def test_french_has_every_line_of_the_compare_panel(browser, site):
    """Each line of identify_compare_text.js, its functions called with the names they take."""
    page = ib.open_identify(browser, site)
    set_to(page, "lang", "fr")
    left = page.evaluate("""() => {
      const t = IdentifyText, two = ['obsPhoto', 'thumb', 'zoomIn', 'zoomOut'];
      const lines = Object.entries(t).flatMap(([k, v]) =>
        k === 'photos' ? [] : k === 'role' ? Object.values(v)  // "2 photos" is French too
        : k === 'refPhoto' ? Object.values(t.role).map(r => v(r, 'Rana luteiventris'))
        : k === 'byPeople' ? [v(), v(1), v(1234)]
        : k === 'rangeLabel' ? [v('Rana luteiventris', true), v('Rana luteiventris', false)]
        : k === 'seasonCap' ? [v(-1, 0, 26, false), v(0, 4, 26, true), v(5, 38, 26, false)]
        : k === 'seasonWhy' ? [v(0, 4, 26)]
        : k === 'seasonLabel'
          ? [v('Rana luteiventris', 26, -1, 0), v('Rana luteiventris', 26, 0, 4)]
        : k === 'seasonTotal' ? [v(12), v(1234)]
        : k === 'seasonMonth'
          ? [v(7, 57, 23, true, false), v(8, 89, 36, false, true), v(0, 1, 1, false, false)]
        : k === 'seasonSummary'
          ? [v(8, 36, -1, 0, false), v(8, 36, 7, 68, false), v(8, 36, 0, 9, true)]
        : typeof v !== 'function' ? [v]
        : two.includes(k) ? [v(1, 4), v(2, 4)] : [v('Rana luteiventris')]);
      return lines.concat('Show the current ID (r)').filter(s => I18N.tr(s) === s);
    }""")
    assert left == []


def test_french_has_the_level_counts_of_the_chart_tip_and_the_empty_user_list(browser, site):
    page = ib.open_identify(browser, site)
    set_to(page, "lang", "fr")
    for said, want in (
        (
            "March 2024: 1 in a level, 0 in Easy confirms",
            "mars 2024 : 1 dans un niveau, 0 dans Confirmations faciles",
        ),
        (
            "Week of 3 August 2026: 5 of 20 still need an ID (25%), 2 in All needing ID",
            "Semaine du 3 août 2026 : 5 sur 20 à identifier (25\u00a0%), "
            "2 dans Toutes à identifier",
        ),
        (
            "No records observed by JDoe in a level here. ",
            "Aucune observation de JDoe dans un niveau ici. ",
        ),
    ):
        assert page.evaluate("s => I18N.tr(s)", said) == want


def test_a_french_browser_opens_in_french_and_a_missing_name_falls_back(browser, site):
    page = browser.new_context(locale="fr-CA").new_page()
    page.goto(f"{site}/identify.html")
    # a species with no French name keeps its English one, and with neither its Latin name shows;
    # one predicate, since a background load can redraw the grid between two reads
    page.wait_for_function(
        "(n => n.length && n.every(t => t.startsWith('Commun ')))("
        "[...document.querySelectorAll('#grid .card .title .com')].map(e=>e.textContent))"
    )
    assert page.evaluate("document.documentElement.lang") == "fr"


def test_french_identify_starts_on_a_slow_device(browser, site):
    page = browser.new_context(locale="fr-CA").new_page()
    page.route("**/*inaturalist*/**", lambda r: r.abort())
    page.route("**/*goatcounter*/**", lambda r: r.abort())
    page.add_init_script(SLOW)
    page.goto(f"{site}/identify.html")
    page.wait_for_selector("#grid .card", timeout=10000)
    assert page.evaluate("I18N.lang") == "fr"


def test_latin_hides_common_names_and_common_shows_them_first(browser, site):
    page = ib.open_identify(browser, site)
    both = page.evaluate(
        "[...document.querySelectorAll('#grid .card .face .hl')].map(e=>e.textContent)"
    )
    assert both and all(t.startswith("Taxon ") or t.startswith("Genus") for t in both)
    assert common(page)
    set_to(page, "names", "latin")
    assert common(page) == []
    assert "Common" not in page.inner_text("#grid")
    set_to(page, "names", "common")
    heads = page.evaluate(
        "[...document.querySelectorAll('#grid .card .face .hl')].map(e=>e.textContent)"
    )
    assert heads and sum(t.startswith("Common ") for t in heads) > len(heads) // 2
    assert page.locator('#setpop input[value="common"]').is_checked()
    set_to(page, "names", "both")
    assert common(page)


def view(page):
    """Every level's served ids, once the background loads have settled."""
    page.wait_for_load_state("networkidle")
    return page.evaluate("__identify.view()")


def test_the_cards_come_in_the_same_order_in_english_french_and_latin(browser, site):
    page = ib.open_identify(browser, site)
    en = view(page)
    assert any(en)
    set_to(page, "lang", "fr")
    assert view(page) == en
    set_to(page, "names", "latin")
    assert view(page) == en


def test_the_gear_opens_by_key_escape_closes_and_focus_returns(browser, site):
    page = ib.open_identify(browser, site)
    page.focus("#setb")
    page.keyboard.press("Enter")
    page.wait_for_selector("#setpop:popover-open")
    assert page.locator('#setpop input[name="names"][value="both"]').is_checked()  # the default
    page.keyboard.press("Escape")
    page.wait_for_selector("#setpop:not(:popover-open)", state="attached")
    assert page.evaluate("document.activeElement.id") == "setb"


def test_the_language_links_sit_after_the_wordmark_on_one_row_with_help_at_390(browser, site):
    page = ib.open_identify(browser, site, size=(390, 800))
    brand, fr, en, help_ = (
        page.locator(s).bounding_box()
        for s in (".site-brand", '.lng a[lang="fr"]', ".lng [aria-current]", "#hmbtn")
    )
    assert brand["x"] + brand["width"] <= fr["x"] and fr["x"] < en["x"]
    assert en["x"] + en["width"] <= help_["x"]
    assert max(b["y"] for b in (brand, fr, en, help_)) < min(
        b["y"] + b["height"] for b in (brand, fr, en, help_)
    )
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    # one baseline: the wordmark's text and the language links' text sit on the same line
    base = (
        "(s) => { const r = document.createRange();"
        " r.selectNodeContents(document.querySelector(s));"
        " return r.getClientRects()[0].bottom; }"
    )
    wm, lk = page.evaluate(base, ".site-brand"), page.evaluate(base, '.lng a[lang="fr"]')
    assert abs(wm - lk) <= 4
