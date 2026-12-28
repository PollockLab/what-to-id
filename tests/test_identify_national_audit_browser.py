"""The national Identify page's interface details in Chromium: the About sheet's notes, the When
quick picks by tap and key, French strings that fit a phone, and the groups line's tab count. No
test here changes which records show or their order. iNaturalist is stubbed."""

import numpy as np
import pytest

from what_to_id import page_identify

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from .embeddings_fixture import pool_frame
from .identify_sheets import filters

browser = ib.browser


@pytest.fixture(scope="module")
def national(tmp_path_factory):
    """A national (Canada) build: no range maps, so no range note for the About sheet."""
    pytest.importorskip("pyarrow")
    ids = np.random.default_rng(1).choice(2**32 - 2, ib.N, replace=False) + 1
    score = np.random.default_rng(2).normal(size=ib.N).astype("float32")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(page_identify, "PLACE_ID", 6712)
        server, _ = ib.serve(tmp_path_factory.mktemp("national-audit"), pool_frame(ids), score)
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_notes_and_keys_show_only_where_they_hold_something(browser, national):
    # the range note needs range maps and the keys line shows on Narrow it down only
    for lvl, held in ((1, False), (5, False), (6, False), (3, True)):
        page = ib.open_identify(browser, national, f"#lvl={lvl}", size=(1280, 800))
        page.wait_for_function("__identify.ids().length > 0")
        shown = page.evaluate("getComputedStyle(document.getElementById('hint')).display") != "none"
        assert shown == held, lvl
        if held:
            page.click("#helpb")
            page.click("#hint summary")
            assert page.locator("#keys").is_visible()
        assert page.errors == []
        page.close()


def test_a_quick_pick_sets_the_dates_and_hash_by_tap_and_by_key(browser, national):
    page = ib.open_identify(browser, national, "", size=(390, 844), touch=True)
    page.wait_for_function("__identify.ids().length > 0")
    filters(page, 1)
    last = page.input_value("#to")
    first = page.input_value("#from")
    page.locator("#presets button", has_text="Last 30 days").tap()
    since = page.input_value("#from")
    assert since > first and page.input_value("#to") == last
    assert f"from={since}" in page.evaluate("location.hash")
    # "All dates" is the default: tapped first it changes nothing, which is how it looked broken
    page.locator("#presets button", has_text="All dates").tap()
    assert page.input_value("#from") == first and "from=" not in page.evaluate("location.hash")
    page.locator("#presets button", has_text="Last 7 days").focus()
    page.keyboard.press("Enter")
    week = page.input_value("#from")
    assert week > since and f"from={week}" in page.evaluate("location.hash")
    assert page.inner_text("#ah1 b") == "Last 7 days" and page.errors == []


@pytest.mark.parametrize("size", [(390, 844), (1280, 800)])
def test_the_page_starts_at_the_groups_with_how_it_works_in_the_menu(browser, national, size):
    page = ib.open_identify(browser, national, "", size=size, touch=size[0] < 500)
    page.wait_for_function("__identify.ids().length > 0")
    assert not page.locator("#intro, .rgnl, .rgnm").count()
    assert "BC" not in page.locator("header a:visible").all_inner_texts()
    if page.is_visible("#hmbtn"):
        page.click("#hmbtn")
    assert page.locator('#hmenu a[href="terms.html"]:visible').inner_text() == "How it works"
    assert "BC" not in page.locator("#hmenu a:visible").all_inner_texts()
    page.keyboard.press("Escape")
    page.click("#helpb")  # About: beside the count at every width
    page.wait_for_selector("#help #about summary")
    assert page.errors == []
    page.close()


def french(browser, base, hash_=""):
    """The page in French at a phone's size, touch on."""
    page = ib.open_identify(browser, base, hash_, size=(390, 844), touch=True)
    page.goto(f"{base}/identify.html?lang=fr{hash_}")
    page.wait_for_function(eb.POOL + " && __identify.ids().length > 0")
    return page


# a box whose text runs past it: it clips or is cut with an ellipsis
CLIPPED = """(sel) => [...document.querySelectorAll(sel)].filter(e => e.checkVisibility()
  && e.scrollWidth > e.clientWidth + 1).map(e => [e.id || e.className, e.textContent.trim()])"""


def test_the_french_phone_page_clips_none_of_its_buttons_or_values(browser, national):
    page = french(browser, national, "#lvl=3")
    # the count and the sort are read whole on a phone; a wide count keeps to its one line
    assert page.evaluate(CLIPPED, "#count, #sortb") == []
    page.set_viewport_size({"width": 1280, "height": 800})
    assert page.evaluate(CLIPPED, "#sortb") == []
    # the share is of the whole country, whatever the filters keep
    rel, cap = (page.inner_text(s).replace("\xa0", " ") for s in ("#count .rel", "#cap"))
    assert rel.endswith(", les 5 % les plus sûres au Canada")
    assert ", les 5 % les plus sûres au Canada;" in cap
    page.set_viewport_size({"width": 390, "height": 844})
    page.tap("#sortb")
    page.wait_for_selector("#sortpop:popover-open .pw b")
    assert page.evaluate(CLIPPED, ".sortpop .pw b") == []  # "désactivé" beside its slider
    assert page.evaluate("document.documentElement.scrollWidth") <= 390 and page.errors == []
    page.close()


def test_the_french_group_and_suggestion_lines_fit_their_rows(browser, national):
    page = french(browser, national)
    filters(page, 0)
    page.wait_for_selector("#bsheet[open] #groups .nm")
    # the longest real group name, and a suggestion line with a big backlog's numbers
    page.evaluate(
        "document.querySelector('#groups .nm').textContent = 'Champignons et lichens'"
        "; const s = document.querySelector('#bsheet .sgs');"
        " s.textContent = I18N.tr('4,184,198 to identify · 0 in a survey gap')"
    )
    assert page.evaluate(CLIPPED, "#groups .nm") == []
    # the full phrase shows, wrapping within its box rather than overflowing or being cut
    assert page.evaluate("document.querySelector('#bsheet .sgs').textContent") == (
        "4,184,198 à identifier · 0 dans une lacune d'inventaire"
    )
    assert page.evaluate(
        "(() => { const e = document.querySelector('#bsheet .sgs');"
        " return e.scrollWidth <= e.clientWidth })()"
    )
    page.close()


def test_the_french_card_tags_and_look_alike_notes_are_french(browser, national):
    page = french(browser, national, "#lvl=3")
    words = {
        "Close call": "Cas limite",
        "Fair margin": "Marge correcte",
        "Clear margin": "Marge nette",
        "from": "de",
        "People gave both names on 1 observation in Canada": "Des gens ont donné les deux noms"
        " à 1 observation au Canada",
        "People gave both names on 1,234 observations in Canada": "Des gens ont donné les deux"
        " noms à 1\u202f234 observations au Canada",
    }
    for english, want in words.items():
        assert page.evaluate("s => I18N.tr(s)", english) == want
    tags = page.evaluate("[...document.querySelectorAll('.card .tag')].map(e => e.textContent)")
    assert tags and not {"Close call", "Fair margin", "Clear margin"} & set(tags)
    assert page.errors == []
    page.close()


def test_the_groups_line_reads_the_tabs_count_in_full_not_its_short_form(browser, national):
    # the tabs show 1.05K and 2.1K: read as digits they made the line claim a tab of 105 and 21
    for lvl, name, count in ((5, "Might be wrong", "1,050"), (6, "All needing ID", "2,100")):
        page = ib.open_identify(browser, national, f"#lvl={lvl}", size=(1280, 800))
        page.wait_for_function("__identify.ids().length > 0")
        assert page.get_attribute(f"#tab{lvl} b", "title") == count
        page.click("#bwhat")
        page.wait_for_function(
            f"document.getElementById('gscope').textContent.startsWith('In {name}')"
        )
        assert page.inner_text("#gscope") == f"In {name}" and page.errors == []  # all of it, no cut
        page.close()


def test_french_lots_and_login_strings_have_entries_and_the_singular_lot(browser, national):
    page = french(browser, national)
    words = {
        "all in 1 page of 200, in the order shown": "toutes en 1 page de 200, dans l'ordre affiché",
        "all in 2 pages of 200, in the order shown": "toutes en 2 pages de 200, dans l'ordre"
        " affiché",
        "first 5 in 1 page of 200, in the order shown": "les 5 premières en 1 page de 200,"
        " dans l'ordre affiché",
        "Enter a login first": "Saisissez d'abord un identifiant",
    }
    for english, want in words.items():
        assert page.evaluate("s => I18N.tr(s)", english) == want
    page.close()


def test_the_wide_where_panel_gives_the_map_the_wide_column_under_the_province_row(
    browser, national
):
    page = ib.open_identify(browser, national, "", size=(1280, 800))
    page.wait_for_function("__identify.ids().length > 0")
    page.click("#bwhere")
    # pin the layout whatever this build loaded: the province row shown and a suggestions column
    page.evaluate(
        "prow.hidden=false;if(!sgwhere.children.length)sgwhere.innerHTML='<p>Suggested places</p>'"
    )

    def box(sel):
        return page.evaluate(
            f"(r=>({{x:r.x,y:r.y,w:r.width,b:r.bottom}}))(document.querySelector('{sel}').getBoundingClientRect())"
        )

    prow, wbox, sg = box("#prow"), box("#wbox"), box("#sgwhere")
    assert prow["b"] <= wbox["y"] and prow["b"] <= sg["y"]
    # no page.errors check: the map in the panel loads its library from a CDN, which CI can miss
    assert wbox["x"] < sg["x"] and wbox["w"] > 2 * sg["w"]


def test_a_record_link_opens_its_record_where_there_are_no_range_maps(browser, national):
    page = ib.open_identify(browser, national, "#lvl=6", size=(1280, 800))
    page.wait_for_function("__identify.ids().length > 0")
    ids = page.evaluate("__identify.view()[6]")
    total = page.evaluate("__identify.total()[6]")
    far = ids[-1]  # past the cards a first screen draws
    assert page.locator(f"#grid .card[data-id='{far}']").count() == 0
    for hash_ in (f"#record={far}", f"#lvl=6&record={far}"):
        linked = ib.open_identify(browser, national, hash_, size=(1280, 800))
        linked.wait_for_selector("#cpanel:not([hidden])")
        assert linked.evaluate("__identify.view()[6][0]") == far
        assert "→" not in linked.inner_text("#cphead")  # its own name is no suggestion
        assert " to " not in linked.inner_text("#cplive")
        assert linked.evaluate("__identify.total()[6]") == total
        assert len(set(linked.evaluate("__identify.view()[6]"))) == len(ids)
        linked.reload()  # the address keeps the open record
        linked.wait_for_selector("#cpanel:not([hidden])")
        assert f"record={far}" in linked.url and linked.errors == []
        linked.close()
    assert page.errors == []


def test_the_site_name_wraps_before_the_sign_in_button_on_a_narrow_phone(browser, national):
    page = french(browser, national)
    page.wait_for_selector("#acct .acctb")
    page.set_viewport_size({"width": 320, "height": 640})
    name, acct = (page.locator(s).bounding_box() for s in ("header .site-brand", "#acct"))
    assert name["x"] + name["width"] <= acct["x"] and page.errors == []
