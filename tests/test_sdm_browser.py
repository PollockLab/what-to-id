"""The range popover's habitat line in Chromium, on Identify and on the map's record card: the
ECCC model's value at the record's point from the tiler (stubbed), read beside the range map."""

import functools
import gzip
import http.server
import io
import json
import threading
from urllib.parse import parse_qs, urlparse

import numpy as np
import pytest

from what_to_id.page_map import _ASSETS
from what_to_id.site_files import END, START, dump, publish, read_meta, write_meta

from . import test_identify_ranges_browser as rb
from .test_map_oneid_browser import open_map

browser = rb.browser
SDM = "Habitat model (ECCC 1 km): "
COG = "https://example.org/sdm/{slug}.tif"
# Taxon 0 in range, Taxon 1 just outside (80 km at level 5), Taxon 2 1,234 km outside and introduced
# (record 2); Taxon 4 has no model
VALUES = {"taxon-0": [43.0], "taxon-1": [255], "taxon-2": [70.0]}
FRENCH_TOO = [
    "both",
    SDM + "checking…",
    SDM + "no value here",
    SDM + "43 % suitable here",
    SDM + "70 % suitable here. Habitat suits it: possibly a range extension, worth an expert look",
    SDM + "12 % suitable here. Habitat does not suit it either: check the ID or the location",
    "Outside the label's usual range.",
    "Range map: this record is inside the range of Taxon 0, outside the range of Taxon 1",
    "Range map of Taxon 0 and Taxon 1 in British Columbia",
]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("sdm-site")
    rb.write_site(root, introduced=(2,))
    publish(
        root, "sdmmask", "pool-sdm-mask.bin", (_ASSETS / "outside_ca_us.geojson.gz").read_bytes()
    )
    page = root / "map.html"
    html = page.read_text()
    meta = read_meta(html)
    taxa = json.loads(gzip.decompress((root / meta["taxa"]).read_bytes()))
    slugs = {f"Taxon {k}": f"taxon-{k}" for k in (0, 1, 2)}
    meta["sdm"] = {
        "cog": COG,
        "taxa": {str(i): slugs[t[0]] for i, t in enumerate(taxa) if t[0] in slugs},
    }
    page.write_text(html[: html.find(START) + len(START)] + dump(meta) + html[html.find(END) :])
    write_meta(root, meta)
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(rb.ib.Quiet, directory=str(root))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def npy_tile(value: float, mask: int = 255) -> bytes:
    """Build a minimal 2x4x4 uint8 `.npy` tile (band 0 = value, band 1 = validity mask)."""
    arr = np.empty((2, 4, 4), dtype=np.uint8)
    arr[0] = int(value)
    arr[1] = mask
    buf = io.BytesIO()
    np.save(buf, arr)
    return buf.getvalue()


def tiler(page):
    """Answers the .npy tile lookup per model as tiler2 does; logs each request's URL."""
    page.asked = []

    def tile(route):
        page.asked.append(route.request.url)
        slug = parse_qs(urlparse(route.request.url).query)["url"][0].rsplit("/", 1)[1][:-4]
        v = VALUES[slug][0]
        route.fulfill(
            body=npy_tile(v, mask=0 if v == 255 else 255),
            content_type="application/x-binary",
            headers={"access-control-allow-origin": "*"},
        )

    page.route("**/cog/tiles/WebMercatorQuad/**/*.npy*", tile)


def habitat(page, chip_text):
    chip = page.locator(".rchip", has_text=chip_text).first
    if not chip.is_visible():  # Identify's chips sit in the compare panel, the map card's show
        rb.ib.panel(page, page.locator(".card", has=chip).first)
        chip = page.locator("#cpdet .rchip", has_text=chip_text).first
    chip.click()
    line = page.locator("#rpop .rsdm")
    page.wait_for_function(
        "!document.querySelector('#rpop .rsdm').textContent.includes('checking')"
    )
    return line.inner_text()


def test_identify_reads_the_model_at_the_point_beside_the_range_map(browser, site):
    page = rb.opened(browser, site, "#lvl=1&out=0")
    tiler(page)
    assert habitat(page, "In range") == SDM + "43 % suitable here"
    url = urlparse(page.asked[0])
    assert url.netloc == "tiler2.biodiversite-quebec.ca" and url.path.startswith(
        "/cog/tiles/WebMercatorQuad/8/"
    )
    assert url.path.endswith(".npy")
    assert parse_qs(url.query)["url"] == ["https://example.org/sdm/taxon-0.tif"]
    assert parse_qs(url.query)["bidx"] == ["1"]
    assert habitat(page, "Just outside range") == SDM + "no value here"  # 255 is nodata
    assert habitat(page, "1,200 km outside") == (
        SDM + "70 % suitable here. Habitat suits it and the species is introduced: "
        "the range map may lag its spread"
    )
    assert (
        habitat(page, "In range") == SDM + "43 % suitable here" and len(page.asked) == 3
    )  # cached
    assert page.locator("#rpop .rcap").inner_text() == ""  # the range caption is its own line
    assert page.errors == []


def test_far_outside_native_and_suitable_reads_as_a_possible_extension(browser, site):
    page = rb.opened(browser, site, "#lvl=5&out=0")
    VALUES["taxon-1"] = [70.0]
    try:
        tiler(page)
        assert habitat(page, "80 km outside") == (
            SDM + "70 % suitable here. Habitat suits it: possibly a range extension, "
            "worth an expert look"
        )
    finally:
        VALUES["taxon-1"] = [255]
    assert page.errors == []


def test_the_map_card_reads_the_introduced_flag(browser, site):
    page = open_map(browser, f"{site}/map.html?standalone=1", "#record=3000&at=9/49/-123")
    tiler(page)
    page.locator("#card .rchip").wait_for()
    assert habitat(page, "1,200 km outside").endswith("the range map may lag its spread")
    assert page.errors == []
    page.close()


def test_the_french_range_popover_is_french_throughout(browser, site):
    page = open_map(browser, f"{site}/map.html?standalone=1&lang=fr", "#record=3000&at=9/49/-123")
    tiler(page)
    chip = page.locator("#card .rchip")
    chip.wait_for()
    chip.click()
    page.wait_for_function(
        "document.querySelector('#rpop .rsdm').textContent.includes('progression')"
    )
    said = page.evaluate("""() => [...document.querySelectorAll('#rpop .rleg, #rpop p')].map(
      e => e.textContent).concat([...document.querySelectorAll('#rpop, #rpop [aria-label]')].map(
      e => e.getAttribute('aria-label'))).map(s => s.replace(/[\\u00a0\\u202f]/g, ' '))""")
    assert said == [
        "Taxon 2cette observation",
        "À environ 1 200 km hors de l'aire habituelle de l'étiquette.",
        "Modèle d'habitat (ECCC 1 km) : 70 % favorable ici. L'habitat lui convient et l'espèce est "
        "introduite : la carte de répartition peut être en retard sur sa progression",
        "Carte de répartition",
        "Fermer la carte de répartition",
        "Carte de répartition : cette observation est hors de l'aire de Taxon 2. "
        "À environ 1 200 km hors de l'aire habituelle de l'étiquette.",
    ]
    # the lines this record does not show, by the same page's dictionary
    left = page.evaluate("""s => s.filter(x => I18N.tr(x) === x)""", FRENCH_TOO)
    assert left == [] and page.errors == []
    page.close()


def test_far_outside_and_unsuitable_or_unreadable(browser, site):
    page = rb.opened(browser, site, "#lvl=1&out=0")
    VALUES["taxon-2"] = [12.0]
    try:
        tiler(page)
        assert habitat(page, "1,200 km outside") == (
            SDM
            + "12 % suitable here. Habitat does not suit it either: check the ID or the location"
        )
    finally:
        VALUES["taxon-2"] = [70.0]
    page.close()
    page = rb.opened(browser, site, "#lvl=1&out=0")
    page.route("**/cog/tiles/WebMercatorQuad/**/*.npy*", lambda r: r.abort())  # the tiler is down
    assert habitat(page, "1,200 km outside") == SDM + "no value here"
    assert page.errors == []
    page.close()
    # 404 (outside COG bounds) resolves to no value here without retrying
    page = rb.opened(browser, site, "#lvl=1&out=0")
    hits = []

    def missing(route):
        hits.append(route.request.url)
        route.fulfill(status=404, body=b"", headers={"access-control-allow-origin": "*"})

    page.route("**/cog/tiles/WebMercatorQuad/**/*.npy*", missing)
    assert habitat(page, "In range") == SDM + "no value here"
    assert len(hits) == 1 and page.errors == hits


def test_a_label_without_a_model_has_no_habitat_line(browser, site):
    page = rb.opened(browser, site, "#lvl=5&kind=2")
    tiler(page)
    habitat_chip = page.locator(".rchip", has_text="Fits the look-alike")
    rb.ib.panel(page, page.locator(".card", has=habitat_chip))
    habitat_chip.click()
    assert page.locator("#rpop").is_visible() and page.locator("#rpop .rsdm").is_hidden()
    assert page.asked == [] and page.errors == []


def test_the_map_card_popover_has_the_habitat_line(browser, site):
    page = open_map(browser, f"{site}/map.html?standalone=1", "#record=1000&at=9/49/-123")
    tiler(page)
    page.locator("#card .rchip").wait_for()
    assert habitat(page, "In range") == SDM + "43 % suitable here"
    link = page.locator("#rpop .rsdml")
    assert link.is_visible() and link.get_attribute("href").startswith(
        "https://openbiodiversity.ca/#sdm-explorer?sp=taxon-0&at=7/"
    )
    assert page.errors == []
    page.close()


def test_range_popover_and_parent_bar_link_to_openbiodiversity_sdm(browser, site):
    page = rb.opened(browser, site, "#lvl=1&out=0&taxa=1000")
    tiler(page)
    ctx = page.locator(".site-up-sdm")
    ctx.wait_for()
    assert ctx.get_attribute("href") == "https://openbiodiversity.ca/#sdm-explorer?sp=taxon-0"
    assert habitat(page, "In range") == SDM + "43 % suitable here"
    pop_link = page.locator("#rpop .rsdml")
    assert pop_link.is_visible()
    href = pop_link.get_attribute("href")
    assert href.startswith("https://openbiodiversity.ca/#sdm-explorer?sp=taxon-0&at=7/")
    # the open compare card also passes its observation coordinate into the parent-bar SDM link
    assert ctx.get_attribute("href").startswith(
        "https://openbiodiversity.ca/#sdm-explorer?sp=taxon-0&at=7/"
    )
    assert page.errors == []
    page.close()


def test_species_hash_filters_to_matching_taxon_or_shows_clear_empty_notice(browser, site):
    page = rb.opened(browser, site, "#species=Taxon%200")
    tiler(page)
    page.wait_for_function("location.hash.includes('taxa=1000')")
    assert page.locator(".site-up-sdm").get_attribute("href") == (
        "https://openbiodiversity.ca/#sdm-explorer?sp=taxon-0"
    )
    assert page.locator("#grid .card").count() > 0
    assert page.errors == []
    page.close()
    # a species with zero unverified records in the pool shows an honest notice with a reset button
    page = browser.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    rb.ib.eb.stub_inat(page, None)
    page.goto(f"{site}/identify.html#species=Abatia%20mexicana")
    page.wait_for_selector("#none button")
    assert "Abatia mexicana" in page.locator("#none").inner_text()
    assert page.locator("#grid .card").count() == 0
    page.locator("#none button").click()
    page.wait_for_selector("#grid .card")
    assert "species=" not in page.url
    assert page.errors == []
    page.close()


def test_model_agreement_layer_flags_disagreement_and_deep_links_to_uncertainty(browser, site):
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    rb.ib.eb.stub_inat(page, None)

    def patch_meta(route):
        resp = route.fetch()
        meta = resp.json()
        meta["sdm"]["cog"] = "https://example.org/viewer/{slug}/{slug}_suit.tif"
        meta["sdm"]["unc"] = "https://example.org/viewer/{slug}/{slug}_unc.tif?v=2026-12-09"
        route.fulfill(json=meta)

    page.route("**/map-meta.json", patch_meta)
    asked = []

    def tile(route):
        url = route.request.url
        asked.append(url)
        target = parse_qs(urlparse(url).query)["url"][0]
        if "_unc.tif" in target:
            val = 50 if "taxon-0" in target else 100
        else:
            val = 48 if "taxon-0" in target else 100
        route.fulfill(
            body=npy_tile(val),
            content_type="application/x-binary",
            headers={"access-control-allow-origin": "*"},
        )

    page.route("**/cog/tiles/WebMercatorQuad/**/*.npy*", tile)
    page.goto(f"{site}/identify.html#lvl=1&out=0")
    page.wait_for_selector("#grid .card")
    # taxon-0 has 50% agreement (2 of 4 models) -> disagreement + uncertainty link
    text = habitat(page, "In range")
    assert text == (
        SDM + "48 % suitable here · 2 of 4 models agree "
        "(models disagree here: an expert ID helps test the model)"
    )
    pop_link = page.locator("#rpop .rsdml")
    assert pop_link.inner_text().strip() == "Model disagreement on openbiodiversity.ca"
    href = pop_link.get_attribute("href")
    assert "sp=taxon-0&view=uncertainty&at=7/" in href
    decoded = [parse_qs(urlparse(u).query)["url"][0] for u in asked]
    assert any("viewer/taxon-0/taxon-0_suit.tif" in u for u in decoded)
    assert any("viewer/taxon-0/taxon-0_unc.tif" in u for u in decoded)
    # taxon-2 has 100% suitability + 100% agreement (4 of 4 models) -> standard habitat map link
    text2 = habitat(page, "1,200 km outside")
    assert "100 % suitable here" in text2 and "· 4 of 4 models agree" in text2
    assert "models disagree" not in text2
    assert pop_link.inner_text().strip() == "Explore habitat map on openbiodiversity.ca"
    assert "view=uncertainty" not in pop_link.get_attribute("href")
    assert page.errors == []
    page.close()


def test_framed_identify_posts_state_and_in_app_sdm_navigation_to_parent(browser, site):
    host = browser.new_page(viewport={"width": 1280, "height": 800})
    host.errors = []
    host.on("pageerror", lambda e: host.errors.append(str(e)))
    rb.ib.eb.stub_inat(host, None)
    host.route(
        "**/cog/tiles/WebMercatorQuad/**/*.npy*",
        lambda r: r.fulfill(
            body=npy_tile(43),
            content_type="application/x-binary",
            headers={"access-control-allow-origin": "*"},
        ),
    )
    # serve a tiny parent page on the same loopback server to host the iframe
    host.route(
        f"{site}/__parent_host.html",
        lambda r: r.fulfill(
            content_type="text/html",
            body=(
                "<!doctype html><html><body style='margin:0'>"
                "<script>window.__msgs=[];addEventListener('message',e=>window.__msgs.push(e.data));</script>"
                f"<iframe id='f' style='width:1200px;height:760px;border:0' "
                f"src='{site}/identify.html?embed=1#lvl=1&out=0'></iframe>"
                "</body></html>"
            ),
        ),
    )
    host.goto(f"{site}/__parent_host.html")
    frame = host.frame_locator("#f")
    frame.locator("#grid .card").first.wait_for()
    host.wait_for_function(
        "window.__msgs.some(m => m.type === 'wtid:state' && m.hash.includes('lvl=1'))"
    )
    # clicking the range popover SDM link posts wtid:open-sdm instead of opening a new tab
    chip = frame.locator(".rchip", has_text="In range").first
    if not chip.is_visible():
        frame.locator(".card", has=chip).first.locator(".ph").click()
        chip = frame.locator("#cpdet .rchip", has_text="In range").first
    chip.click()
    frame.locator("#rpop .rsdml").wait_for(state="visible")
    frame.locator("#rpop .rsdml").click()
    host.wait_for_function(
        "window.__msgs.some(m => m.type === 'wtid:open-sdm' && m.slug === 'taxon-0')"
    )
    msg = host.evaluate("window.__msgs.find(m => m.type === 'wtid:open-sdm')")
    assert msg["slug"] == "taxon-0" and isinstance(msg["lat"], (int, float))
    assert host.errors == []
    host.close()
