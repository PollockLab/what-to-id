"""Per-species seasonality sparklines (pool_season + Compare) and craft transfers (CDN retry,
Show-more focus continuity, print and forced-colors rules)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from what_to_id import (
    identify as idm,
)
from what_to_id import (
    page_identify,
    page_map,
    page_nav,
    pool_levels,
    pool_season,
    site_files,
    terms_page,
)

ORIGIN = "https://example.test/"
SVG_PHOTO = (
    "data:image/svg+xml,"
    "%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 40 40'%3E"
    "%3Crect width='40' height='40' fill='%232d5a27'/%3E%3C/svg%3E"
)


def _make_site(root: Path) -> tuple[dict[str, bytes], list[dict]]:
    rows = []
    # Taxon 3001 (Danaus plexippus): 25 summer records (Jun/Jul) + 1 Jan outlier -> unusual month!
    # Taxon 3002 (Rare sp.): only 3 records -> below MIN_RECORDS (10), excluded from season file.
    for k in range(25):
        month = "07" if k < 15 else "06"
        rows.append(
            {
                "id": 300001 + k,
                "created_at": f"2026-{month}-10T12:00:00Z",
                "observed_on": f"2026-{month}-10",
                "lat": 45.4,
                "lon": -75.7,
                "iconic_taxon": "Insecta",
                "taxon_id": 3001,
                "taxon_name": "Danaus plexippus",
                "common_name": "Monarch",
                "rank": "species",
                "user_id": 100 + (k % 5),
                "ident_count": 1,
                "agree": 0,
                "photo_url": SVG_PHOTO,
                "introduced": False,
                "threatened": False,
                "obscured": False,
                "pos_acc": 50,
            }
        )
    # One January observation of Danaus plexippus (0% of 25 prior -> 1/26 = 4%, < 5%, n >= 20).
    rows.append(
        {
            "id": 300099,
            "created_at": "2026-01-12T12:00:00Z",
            "observed_on": "2026-01-12",
            "lat": 45.4,
            "lon": -75.7,
            "iconic_taxon": "Insecta",
            "taxon_id": 3001,
            "taxon_name": "Danaus plexippus",
            "common_name": "Monarch",
            "rank": "species",
            "user_id": 101,
            "ident_count": 1,
            "agree": 0,
            "photo_url": SVG_PHOTO,
            "introduced": False,
            "threatened": False,
            "obscured": False,
            "pos_acc": 50,
        }
    )
    for k in range(3):
        rows.append(
            {
                "id": 300200 + k,
                "created_at": "2026-05-05T12:00:00Z",
                "observed_on": "2026-05-05",
                "lat": 45.4,
                "lon": -75.7,
                "iconic_taxon": "Aves",
                "taxon_id": 3002,
                "taxon_name": "Poecile atricapillus",
                "common_name": "Black-capped Chickadee",
                "rank": "species",
                "user_id": 102,
                "ident_count": 1,
                "agree": 0,
                "photo_url": SVG_PHOTO,
                "introduced": False,
                "threatened": False,
                "obscured": False,
                "pos_acc": 50,
            }
        )
    frame = pd.DataFrame(rows)
    page_map.write_map(root, frame, place_id=6712)
    lv = pd.DataFrame(
        {
            "id": frame["id"].to_numpy(np.int64),
            "taxon_id": frame["taxon_id"].to_numpy(np.int64),
            "level": np.full(len(frame), idm.EASY, np.int8),
            "score": np.full(len(frame), 0.3, np.float32),
            "looks_like": [None] * len(frame),
        }
    )
    pq = root / "identify.parquet"
    lv.to_parquet(pq, index=False)
    pool_levels.build(root, parquet=pq)
    obs_list = [
        {
            "id": r["id"],
            "quality_grade": "needs_id",
            "observed_on": r["observed_on"],
            "place_guess": "Ottawa, ON",
            "photos": [{"url": r["photo_url"]}],
            "taxon": {
                "id": r["taxon_id"],
                "name": r["taxon_name"],
                "preferred_common_name": r["common_name"],
                "rank_level": 10,
            },
            "identifications": [],
        }
        for r in rows
    ]
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(page_identify, "PLACE_ID", 6712)
        page_identify.build(root, fetch=lambda want: [o for o in obs_list if o["id"] in set(want)])
    files = {p.name: p.read_bytes() for p in root.iterdir() if p.is_file()}
    return files, obs_list


def test_pool_season_packs_monthly_counts_and_skips_sparse_taxa(tmp_path):
    _make_site(tmp_path)
    meta = site_files.read_meta((tmp_path / site_files.MAP_NAME).read_text())
    fname = meta["files"]["season"]
    assert fname.startswith("pool-season.")
    data = json.loads(gzip.decompress((tmp_path / fname).read_bytes()))
    assert data == {"3001": [1, 0, 0, 0, 0, 10, 15, 0, 0, 0, 0, 0]}
    assert "3002" not in data
    # Below threshold drops the file entry cleanly.
    assert pool_season.build(tmp_path, min_records=100) is None
    assert (
        "season" not in site_files.read_meta((tmp_path / site_files.MAP_NAME).read_text())["files"]
    )


@pytest.mark.parametrize(
    "lang, want_cap",
    [
        ("en", "Unusual month · 4% (needs-ID)"),
        ("fr", "Mois inhabituel · 4"),
    ],
)
def test_compare_renders_seasonality_sparkline_in_en_and_fr(browser, tmp_path, lang, want_cap):
    files, obs_list = _make_site(tmp_path)
    obs_by_id = {o["id"]: o for o in obs_list}
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", lambda r: r.abort())

    def serve(route):
        fname = route.request.url.split(ORIGIN, 1)[1].split("?")[0].split("#")[0]
        if fname in files:
            ct = "text/html" if fname.endswith(".html") else "application/octet-stream"
            route.fulfill(body=files[fname], content_type=ct)
        else:
            route.fulfill(status=404, body="")

    def inat_obs(route):
        url = route.request.url
        if "id=" in url:
            ids = [int(x) for x in url.split("id=", 1)[1].split("&")[0].split(",") if x.isdigit()]
            res = [obs_by_id[i] for i in ids if i in obs_by_id]
        else:
            res = obs_list[:12]
        route.fulfill(json={"results": res}, headers={"access-control-allow-origin": "*"})

    def inat_taxa(route):
        route.fulfill(
            json={
                "results": [
                    {
                        "id": 3001,
                        "name": "Danaus plexippus",
                        "preferred_common_name": "Monarch",
                        "default_photo": {"square_url": SVG_PHOTO},
                        "taxon_photos": [{"photo": {"url": SVG_PHOTO}}],
                    }
                ]
            },
            headers={"access-control-allow-origin": "*"},
        )

    page.route(ORIGIN + "**", serve)
    page.route(
        "https://api.inaturalist.org/v1/**",
        lambda r: r.fulfill(json={"results": []}, headers={"access-control-allow-origin": "*"}),
    )
    page.route("https://api.inaturalist.org/v1/taxa/*", inat_taxa)
    page.route("https://api.inaturalist.org/v1/observations*", inat_obs)

    page.goto(f"{ORIGIN}identify.html?lang={lang}#record=300099", wait_until="domcontentloaded")
    page.wait_for_selector("#cpanel:not([hidden]) .cpsea:not([hidden]) svg", timeout=8000)
    cap = page.locator("#cpanel .cpsea-cap").first.inner_text()
    assert want_cap in cap
    assert page.locator("#cpanel .cpsea-bar.now").count() == 1
    assert page.locator("#cpanel .cpsea-dot").count() == 1
    # "Why this card?" also includes the seasonality explanation and link to terms.html#seasonality.
    page.locator("#cpexp summary").click()
    why_text = page.locator("#cpexp").inner_text()
    assert ("Observed in Jan" if lang == "en" else "Observée en janv.") in why_text
    assert page.locator('#cpexp a[href="terms.html#seasonality"]').count() == 1
    assert errors == []
    ctx.close()


def test_compare_uses_pool_month_without_inat_and_never_bleeds_across_cards(browser, tmp_path):
    """Local P.obs drives seasonality without observed_on, and stepping cards resets curMo."""
    files, obs_list = _make_site(tmp_path)
    # Strip observed_on from API responses so Compare must rely on local P.obs dates.
    obs_no_date = {o["id"]: {**o, "observed_on": None} for o in obs_list}
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/*", lambda r: r.abort())

        def serve(route):
            fname = route.request.url.split(ORIGIN, 1)[1].split("?")[0].split("#")[0]
            if fname in files:
                ct = "text/html" if fname.endswith(".html") else "application/octet-stream"
                route.fulfill(body=files[fname], content_type=ct)
            else:
                route.fulfill(status=404, body="")

        def inat_obs(route):
            url = route.request.url
            if "id=" in url:
                ids = [
                    int(x) for x in url.split("id=", 1)[1].split("&")[0].split(",") if x.isdigit()
                ]
                res = [obs_no_date[i] for i in ids if i in obs_no_date]
            else:
                res = list(obs_no_date.values())[:12]
            route.fulfill(json={"results": res}, headers={"access-control-allow-origin": "*"})

        page.route(ORIGIN + "**", serve)
        page.route(
            "https://api.inaturalist.org/v1/**",
            lambda r: r.fulfill(json={"results": []}, headers={"access-control-allow-origin": "*"}),
        )
        page.route("https://api.inaturalist.org/v1/observations*", inat_obs)
        page.goto(f"{ORIGIN}identify.html?lang=en#record=300099", wait_until="domcontentloaded")
        page.wait_for_selector(
            "#cpanel:not([hidden]) .cpsea:not([hidden]) .cpsea-dot", timeout=8000
        )
        page.locator("#cpexp summary").click()
        assert "Observed in Jan" in page.locator("#cpexp").inner_text()
        # Step to next card: Jan off-season must NOT bleed over to the new card.
        page.locator("#cpj").click()
        page.wait_for_selector("#cpanel #cprefs .cpref", timeout=8000)
        page.wait_for_function(
            "() => !document.querySelector('#cpexp').innerText.includes('Observed in Jan')"
        )
        assert "Unusual month" not in page.locator("#cpanel").inner_text()
        assert errors == []
    finally:
        ctx.close()


def test_circular_window_avoids_month_boundary_and_year_wrap_false_alarms(browser):
    refs_js = (
        Path(__file__).parents[1] / "src" / "what_to_id" / "identify_assets" / "identify_refs.js"
    ).read_text()
    ctx = browser.new_context()
    page = ctx.new_page()
    page.route("**/*", lambda r: r.abort())
    page.route(
        ORIGIN + "p.html",
        lambda r: r.fulfill(body=f"<script>{refs_js}</script>", content_type="text/html"),
    )
    page.goto(ORIGIN + "p.html", wait_until="domcontentloaded")
    got = page.evaluate("""() => ({
      // May 31 right before a June-July peak: 0% in May, but 40% in Apr-May-Jun -> NOT odd.
      boundary: IdentifyRefs.seasonStat([0,0,0,0,0,10,15,0,0,0,0,0], 4),
      // Jan observation flanked by Dec (12) and Feb (12): circular wrap -> NOT odd.
      wrap: IdentifyRefs.seasonStat([0,12,0,0,0,0,0,0,0,0,0,12], 0),
      // True off-season Jan sighting when Dec/Jan/Feb has 1/26 (3.8%) -> odd.
      offSeason: IdentifyRefs.seasonStat([1,0,0,0,0,10,15,0,0,0,0,0], 0),
      // Sparse species (< 10 dated records) -> omitted (null).
      sparse: IdentifyRefs.seasonStat([0,0,0,0,0,4,5,0,0,0,0,0], 0),
    })""")
    assert got["boundary"]["odd"] is False and got["boundary"]["pct"] == 0
    assert got["wrap"]["odd"] is False and got["wrap"]["pct"] == 0
    assert got["offSeason"]["odd"] is True and got["offSeason"]["pct"] == 4
    assert got["sparse"] is None
    ctx.close()


def test_broken_cdn_photo_shows_retry_button_and_recovers(browser, tmp_path):
    files, obs_list = _make_site(tmp_path)
    img_url = "https://cdn.example.test/broken-once.jpg"
    obs_by_id = {o["id"]: {**o, "photos": [{"url": img_url}]} for o in obs_list}
    attempts = {"n": 0}
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", lambda r: r.abort())

    def serve(route):
        fname = route.request.url.split(ORIGIN, 1)[1].split("?")[0].split("#")[0]
        if fname in files:
            ct = "text/html" if fname.endswith(".html") else "application/octet-stream"
            route.fulfill(body=files[fname], content_type=ct)
        else:
            route.fulfill(status=404, body="")

    def img_route(route):
        attempts["n"] += 1
        if attempts["n"] <= 3:
            route.fulfill(status=503, body=b"")
        else:
            svg = (
                b'<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40">'
                b'<rect width="40" height="40" fill="#2d5a27"/></svg>'
            )
            route.fulfill(body=svg, content_type="image/svg+xml")

    def inat_obs(route):
        url = route.request.url
        ids = [int(x) for x in url.split("id=", 1)[1].split("&")[0].split(",") if x.isdigit()]
        res = [obs_by_id[i] for i in ids if i in obs_by_id]
        route.fulfill(json={"results": res}, headers={"access-control-allow-origin": "*"})

    page.route(ORIGIN + "**", serve)
    page.route(img_url, img_route)
    page.route(
        "https://api.inaturalist.org/v1/**",
        lambda r: r.fulfill(json={"results": []}, headers={"access-control-allow-origin": "*"}),
    )
    page.route("https://api.inaturalist.org/v1/observations*", inat_obs)

    page.goto(f"{ORIGIN}identify.html?lang=en", wait_until="domcontentloaded")
    page.wait_for_selector("#grid .card .ph.bad button", timeout=8000)
    assert "Photo unavailable" in page.locator("#grid .card .ph.bad").first.inner_text()
    # Keep broken <img> detached of src and visibility:hidden (test_identify_flow_browser).
    assert page.evaluate("""() => {
      const i = document.querySelector('#grid .card .ph img');
      return !!i && !i.hasAttribute('src') && getComputedStyle(i).visibility === 'hidden';
    }""")
    # Click Retry on the first broken card and verify image loads cleanly on retry.
    attempts["n"] = 10
    page.locator("#grid .card .ph.bad button").first.click()
    page.wait_for_selector("#grid .card .ph.in img", timeout=5000)
    assert errors == []
    ctx.close()


def test_french_compare_text_coverage(browser, tmp_path):
    """Exact IdentifyText French check matching test_identify_i18n_browser."""
    files, _ = _make_site(tmp_path)
    ctx = browser.new_context()
    try:
        page = ctx.new_page()
        page.route("**/*", lambda r: r.abort())

        def serve(route):
            fname = route.request.url.split(ORIGIN, 1)[1].split("?")[0].split("#")[0]
            if fname in files:
                ct = "text/html" if fname.endswith(".html") else "application/octet-stream"
                route.fulfill(body=files[fname], content_type=ct)
            else:
                route.fulfill(status=404, body="")

        page.route(ORIGIN + "**", serve)
        page.route(
            "https://api.inaturalist.org/v1/**",
            lambda r: r.fulfill(json={"results": []}, headers={"access-control-allow-origin": "*"}),
        )
        page.goto(f"{ORIGIN}identify.html?lang=fr", wait_until="domcontentloaded")
        page.wait_for_function(
            "() => typeof IdentifyText !== 'undefined' && typeof I18N !== 'undefined'"
        )
        left = page.evaluate("""() => {
          const t = IdentifyText, two = ['obsPhoto', 'thumb', 'zoomIn', 'zoomOut'];
          const lines = Object.entries(t).flatMap(([k, v]) =>
            k === 'photos' ? [] : k === 'role' ? Object.values(v)
            : k === 'refPhoto' ? Object.values(t.role).map(r => v(r, 'Rana luteiventris'))
            : k === 'rangeLabel' ? [v('Rana luteiventris', true), v('Rana luteiventris', false)]
            : k === 'seasonCap' ? [v(-1, 0, 26, false), v(0, 4, 26, true), v(5, 38, 26, false)]
            : k === 'byPeople' ? [v(1), v(12), v(1234), v()]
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
        assert left == [], left
    finally:
        ctx.close()


def test_print_and_forced_colors_rules_present():
    assert "@media print{" in page_nav.CSS
    assert "@media (forced-colors:active){" in page_nav.CSS
    assert "-webkit-text-size-adjust:100%" in page_nav.CSS
    assert "text-wrap:balance" in page_nav.CSS
    assert "@media print{" in terms_page.CSS
    assert "seasonality" in terms_page.GROUPS["Records"]
    assert "Canada" in page_nav.worded("seasonality", "Canada")


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_seasonality_popover_enlarges_scrubs_months_and_closes_cleanly(browser, tmp_path, lang):
    """Clicking or hovering the seasonality mini chart opens #cpseapop with 12-month scrubber."""
    files, obs_list = _make_site(tmp_path)
    obs_by_id = {o["id"]: o for o in obs_list}
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/*", lambda r: r.abort())

        def serve(route):
            fname = route.request.url.split(ORIGIN, 1)[1].split("?")[0].split("#")[0]
            if fname in files:
                ct = "text/html" if fname.endswith(".html") else "application/octet-stream"
                route.fulfill(body=files[fname], content_type=ct)
            else:
                route.fulfill(status=404, body="")

        def inat_obs(route):
            url = route.request.url
            if "id=" in url:
                ids = [
                    int(x) for x in url.split("id=", 1)[1].split("&")[0].split(",") if x.isdigit()
                ]
                res = [obs_by_id[i] for i in ids if i in obs_by_id]
            else:
                res = obs_list[:12]
            route.fulfill(json={"results": res}, headers={"access-control-allow-origin": "*"})

        page.route(ORIGIN + "**", serve)
        page.route(
            "https://api.inaturalist.org/v1/**",
            lambda r: r.fulfill(json={"results": []}, headers={"access-control-allow-origin": "*"}),
        )
        page.route("https://api.inaturalist.org/v1/observations*", inat_obs)

        page.goto(f"{ORIGIN}identify.html?lang={lang}#record=300099", wait_until="domcontentloaded")
        btn = page.locator("#cpanel:not([hidden]) .cpsea:not([hidden]) .cpsea-btn").first
        btn.wait_for(state="visible", timeout=8000)

        pop = page.locator("#cpseapop")
        # Hover opens; moving away dismisses
        btn.hover()
        pop.wait_for(state="visible", timeout=5000)
        assert pop.locator(".spop-col").count() == 12
        page.mouse.move(0, 0)
        pop.wait_for(state="hidden", timeout=5000)

        # Click pins it and allows inspecting individual months by hover and keyboard
        btn.click()
        pop.wait_for(state="visible", timeout=5000)
        assert btn.get_attribute("aria-expanded") == "true"
        read = pop.locator(".spop-read")
        assert ("January (observed)" if lang == "en" else "Janvier (observée)") in read.inner_text()
        assert pop.locator('.spop-lnk[href="terms.html#seasonality"]').count() == 1
        # Inspect July (index 6, peak month in fixture)
        july = pop.locator(".spop-col").nth(6)
        july.click()
        txt = read.inner_text()
        assert ("July" if lang == "en" else "Juillet") in txt
        assert ("peak" if lang == "en" else "pic") in txt
        # ArrowRight moves to August (index 7)
        july.focus()
        page.keyboard.press("ArrowRight")
        assert ("August" if lang == "en" else "Août") in read.inner_text()
        # Escape closes #cpseapop without closing #cpanel and restores focus to .cpsea-btn
        page.keyboard.press("Escape")
        pop.wait_for(state="hidden", timeout=5000)
        assert page.locator("#cpanel").is_visible()
        assert page.evaluate("document.activeElement.className") == "cpsea-btn"
        assert errors == []
    finally:
        ctx.close()


def test_seasonality_popover_is_a_bottom_sheet_on_touch_phone(browser, tmp_path):
    """On a touch phone, tapping the seasonality mini chart opens a full-width bottom sheet."""
    files, obs_list = _make_site(tmp_path)
    obs_by_id = {o["id"]: o for o in obs_list}
    ctx = browser.new_context(viewport={"width": 390, "height": 800}, has_touch=True)
    try:
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/*", lambda r: r.abort())

        def serve(route):
            fname = route.request.url.split(ORIGIN, 1)[1].split("?")[0].split("#")[0]
            if fname in files:
                ct = "text/html" if fname.endswith(".html") else "application/octet-stream"
                route.fulfill(body=files[fname], content_type=ct)
            else:
                route.fulfill(status=404, body="")

        def inat_obs(route):
            url = route.request.url
            if "id=" in url:
                ids = [
                    int(x) for x in url.split("id=", 1)[1].split("&")[0].split(",") if x.isdigit()
                ]
                res = [obs_by_id[i] for i in ids if i in obs_by_id]
            else:
                res = obs_list[:12]
            route.fulfill(json={"results": res}, headers={"access-control-allow-origin": "*"})

        page.route(ORIGIN + "**", serve)
        page.route(
            "https://api.inaturalist.org/v1/**",
            lambda r: r.fulfill(json={"results": []}, headers={"access-control-allow-origin": "*"}),
        )
        page.route("https://api.inaturalist.org/v1/observations*", inat_obs)
        page.goto(f"{ORIGIN}identify.html?lang=en#record=300099", wait_until="domcontentloaded")
        btn = page.locator("#cpanel:not([hidden]) .cpsea:not([hidden]) .cpsea-btn").first
        btn.wait_for(state="visible", timeout=8000)
        btn.tap()
        pop = page.locator("#cpseapop")
        pop.wait_for(state="visible", timeout=5000)
        box = pop.bounding_box()
        assert box["x"] == 0 and box["width"] == 390 and abs(box["y"] + box["height"] - 800) <= 2
        assert errors == []
    finally:
        ctx.close()
