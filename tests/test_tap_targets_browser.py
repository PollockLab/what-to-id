"""Touch targets in Chromium at a phone's size with touch emulated: on Identify, the Canada page
and Explore no control is under 44 px either way and nothing overflows sideways, and a mouse
keeps the compact sizes. A control that keeps its drawn size counts with the pseudo-element
that widens its hit area, and a checkbox or radio counts as its label."""

import json

import pytest

from what_to_id import page_identify

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_identify_national_audit_browser as nat
from . import test_split_identify_browser as sib
from .identify_sheets import filters
from .test_embeddings_browser import stub_inat

browser, site, pts = sib.browser, sib.site, sib.pts
national = nat.national

SMALL = """() => {
  const sel = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],' +
    '[role=tab],[role=option],[tabindex]:not([tabindex="-1"])';
  const grow = v => Math.max(0, -parseFloat(v) || 0), out = [];
  for (const el of document.querySelectorAll(sel)) {
    if (el.disabled || el.closest('.site-vh,.sr,.vh,.site-skip') || !el.checkVisibility(
      {visibilityProperty: true}) || getComputedStyle(el).pointerEvents === 'none') continue;
    const hit = el.matches('[type=checkbox],[type=radio]') && el.closest('label') || el;
    let {width: w, height: h} = hit.getBoundingClientRect();
    if (w <= 1 || h <= 1) continue;
    for (const ps of ['::before', '::after']) {
      const p = getComputedStyle(el, ps);
      if (p.content === 'none' || p.position !== 'absolute') continue;
      w += grow(p.left) + grow(p.right); h += grow(p.top) + grow(p.bottom);
    }
    if (w < 43.5 || h < 43.5) out.push([el.tagName, el.id || el.className, w | 0, h | 0]);
  }
  return out;
}"""


@pytest.fixture(scope="module")
def base(pts, site, tmp_path_factory):
    """The Identify and Explore site, with the Canada build under canada/ as on the live site."""
    # after pts, so the place set here does not reach the root page's build
    root = max(
        tmp_path_factory.getbasetemp().glob("embeddings-site*"), key=lambda p: p.stat().st_mtime
    )
    (root / "canada").mkdir()
    study = {"build": "b1", "day": "2026-09-01", "names": {"Aves": "Birds (Aves)"}}
    study["lists"] = {"A": {"Aves": [[11, 12], [13]]}}
    (root / "canada" / "study.json").write_text(json.dumps(study))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(page_identify, "PLACE_ID", 6712)
        page_identify.build(root / "canada", study=root / "canada" / "study.json")
    return site[0]


def phone(browser, url, ready):
    view = {"width": 390, "height": 844}
    page = browser.new_context(viewport=view, has_touch=True, is_mobile=True).new_page()
    stub_inat(page, None)
    page.route(ib.WTB, lambda r: r.abort())
    page.goto(url)
    page.wait_for_function(ready)
    return page


PAGES = [
    ("identify.html#sort=conf", eb.POOL + " && __identify.ids().length > 0", None),
    ("identify.html#sort=conf", eb.POOL + " && __identify.ids().length > 0", ".cat.more"),
    ("canada/identify.html", "document.querySelectorAll('#sgroup option').length > 1", None),
    ("explore.html", "document.querySelector('#xbar [data-p=tree]')", None),
]


@pytest.mark.parametrize(("path", "ready", "opens"), PAGES)
def test_a_phone_has_no_control_under_44_px_and_no_sideways_scroll(
    browser, base, path, ready, opens
):
    page = phone(browser, f"{base}/{path}", ready)
    if opens:  # the filter sheet: its chips, group rows and links
        page.click(opens)
        page.wait_for_selector("#bsheet[open]")
        page.tap("#ah0")
    assert page.evaluate("matchMedia('(pointer:coarse)').matches")
    assert page.evaluate(SMALL) == []
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    # the result line wraps inside the page: no chip leaves it
    assert page.evaluate(
        "[...document.querySelectorAll('.rline>*')].every(e =>"
        " e.getBoundingClientRect().right <= innerWidth)"
    )
    page.close()


def test_the_national_page_has_no_small_control_in_its_taxon_suggestions_or_its_help_popover(
    browser, national
):
    page = phone(browser, f"{national}/identify.html", eb.POOL)
    page.wait_for_function("__identify.ids().length > 0")
    filters(page, 0)
    page.fill("#q", "Taxon")
    page.wait_for_selector("#sugg li")
    assert page.evaluate(SMALL) == []
    page.evaluate("document.getElementById('bsheet').close()")
    page.tap("#intro summary")
    page.tap("#helpb")  # the glossary popover, with its More link
    page.wait_for_selector("#explain-pop .xmore")
    assert page.evaluate(SMALL) == []
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    page.close()


def test_a_mouse_keeps_the_compact_sizes(browser, base):
    page = ib.open_identify(browser, base, "#sort=conf", size=(1280, 800))
    tap = "getComputedStyle(document.documentElement).getPropertyValue('--tap')"
    assert page.evaluate(tap) == ""  # the token exists for a coarse pointer only
    assert page.evaluate("document.getElementById('helpb').getBoundingClientRect().height") == 30
    page.close()
