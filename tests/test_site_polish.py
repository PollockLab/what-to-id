"""Source-level checks for the design rules in DESIGN.md: one green, one focus ring, the radius
scale, and taxon colours that hold 3:1 against the surfaces the site ships."""

import json
import re
from pathlib import Path

from what_to_id import page_blind, page_nav

SRC = Path(page_nav.__file__).parent
STYLED = [p for p in SRC.rglob("*") if p.suffix in {".css", ".html", ".py"}]


def lum(rgb):
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = map(lin, rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a, b):
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def tokens(theme):
    """The site's colour tokens (page_nav's :root for light, its dark block for dark) as RGB."""
    css = Path(page_nav.__file__).read_text()
    block = (
        css[css.index(":root{--bg:") :]
        if theme == "light"
        else css[css.index(':root[data-theme="dark"]{') :]
    )
    block = block[: block.index("}")]
    return {
        k: tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))
        for k, h in re.findall(r"--(\w+):#([0-9a-f]{6})\b", block)
    }


def colours():
    js = (SRC / "map_assets" / "map_filter.js").read_text()

    def table(name):
        body = re.search(r"MapFilter\." + name + r"=([\[{].*?[\]}]);\n", js, re.S).group(1)
        return body

    by = {k: json.loads(v) for k, v in re.findall(r"(\w+):(\[[\d,]+\])", table("BY"))}
    byd = {k: json.loads(v) for k, v in re.findall(r"(\w+):(\[[\d,]+\])", table("BYD"))}
    pal = json.loads(table("PAL"))
    pald = {int(k): json.loads(v) for k, v in re.findall(r"(\d+):(\[[\d,]+\])", table("PALD"))}
    return {**by, **byd}, by, {i: pald.get(i, c) for i, c in enumerate(pal)}


def test_taxon_colours_hold_three_to_one_on_dark_surfaces():
    dark = tokens("dark")
    surfaces = [dark[k] for k in ("bg", "panel", "chip")]
    dark_by, by, dark_pal = colours()
    for name in by:
        assert min(ratio(dark_by[name], s) for s in surfaces) >= 3, name
    for i, c in dark_pal.items():
        assert min(ratio(c, s) for s in surfaces) >= 3, i


def test_muted_taxon_mix_holds_three_to_one_in_light():
    _, by, _ = colours()
    page = tokens("light")
    muted = page["muted"]
    surfaces = [page["bg"], page["chip"], (255, 255, 255)]  # --panel is #fff
    light = list(by.values())
    js = (SRC / "map_assets" / "map_filter.js").read_text()
    light += json.loads(re.search(r"MapFilter\.PAL=(\[\[.*?\]\]);", js).group(1))
    for c in light:
        mix = [0.5 * a + 0.5 * b for a, b in zip(c, muted, strict=True)]
        assert min(ratio(mix, s) for s in surfaces) >= 3, c


def test_no_legacy_green_or_ink_focus_ring():
    for p in STYLED:
        text = p.read_text()
        assert "#22c55e" not in text and "#2e7d32" not in text, p
        assert not re.search(r"focus[^{}]*\{[^}]*outline:2px", text), p


def test_radii_follow_the_scale():
    ok = {"0", "6px", "12px", "20px", "999px", "50%", "inherit", "3px"}
    for p in STYLED:
        for v in re.findall(r"border-radius:\s*([^;}]*)", p.read_text()):
            assert set(v.split()) <= ok, (p, v)


def test_blind_pages_use_the_shared_type():
    assert '"Segoe UI"' in page_blind.CSS


def test_identify_and_explore_headings_sit_on_the_type_scale():
    assert "--fs-title:16px" in page_nav.CSS
    pages = [SRC / "page_nav.py", SRC / "page_identify.py", SRC / "embeddings_assets/split.html"]
    for p in [
        *pages,
        *(SRC / "identify_assets").glob("*.css"),
        SRC / "identify_assets/identify.html",
    ]:
        # 15 px was the heading size a pixel off the body text
        assert not re.search(r"font-size:(15|18|22)px", p.read_text()), p


def test_control_border_holds_three_to_one_in_light_and_dark():
    light = tokens("light")
    light_surfaces = [light["bg"], light["chip"], (255, 255, 255)]  # --panel is #fff
    assert min(ratio(light["border"], s) for s in light_surfaces) >= 3
    dark = tokens("dark")
    dark_surfaces = [dark[k] for k in ("bg", "panel", "chip")]
    assert min(ratio(dark["border"], s) for s in dark_surfaces) >= 3


def test_picker_radii_tokens_and_no_dead_dot_token():
    assert "--dot:" not in page_nav.CSS
    ok = {"0", "3px", "6px", "12px", "20px", "999px", "50%", "inherit"}
    picker = (SRC / "identify_assets" / "identify_inat.js").read_text()
    for v in re.findall(r"border-radius:\s*([^;}']*)", picker):
        assert set(v.split()) <= ok, v
    assert "var(--shadow" in picker
    assert "outline:2px" not in (SRC / "terms_page.py").read_text()
    lb_css = (SRC / "leaderboard_assets" / "leaderboard.css").read_text()
    assert ".how summary{cursor:pointer;padding:12px 0}" in lb_css
    assert ".net summary{cursor:pointer;padding:12px 0;" in lb_css
