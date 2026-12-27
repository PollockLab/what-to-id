"""Edge cases of site_assets/fetch_once.js in Chromium via page.route (no local socket needed):
quota eviction retry, multi-version patch lookup, /bc/ patch isolation, and cached-shard progress.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import random
from pathlib import Path

import pytest

from what_to_id import site_mirror, site_patch

JS = (Path(__file__).parents[1] / "src/what_to_id/site_assets/fetch_once.js").read_text()
ORIGIN = "https://example.test/"
MIRROR = "https://mirror.test/"


@pytest.fixture(scope="module")
def browser():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def _open(browser, html_map, files=None):
    ctx = browser.new_context()
    page = ctx.new_page()
    files = files or {}
    asked = []
    page.route("**/*", lambda r: r.abort())

    def html_handler(body):
        return lambda route: route.fulfill(body=body, content_type="text/html")

    def file_handler(body, headers):
        def handle(route):
            asked.append(route.request.url)
            route.fulfill(body=body, headers=headers)

        return handle

    for url, body in html_map.items():
        page.route(url, html_handler(body))
    for url, body in files.items():
        headers = {"Content-Length": str(len(body))}
        if url.startswith(MIRROR):
            headers["Access-Control-Allow-Origin"] = "*"
        page.route(url, file_handler(body, headers))
    return ctx, page, asked


def _keys(page):
    return page.evaluate("caches.open('wtid-data').then(c=>c.keys()).then(k=>k.map(r=>r.url))")


def test_quota_error_evicts_stale_version_and_retries_put(browser):
    old = "pool-1.aaaaaaaaaaaa.bin"
    new = "pool-1.0123456789ab.bin"
    ctx, page, _ = _open(
        browser,
        {ORIGIN + "p.html": f"<script>{JS}</script>"},
        {ORIGIN + old: b"old-bytes", ORIGIN + new: b"new-bytes"},
    )
    page.goto(ORIGIN + "p.html", wait_until="domcontentloaded")
    page.evaluate(f"fetchOnce('{old}')")
    assert _keys(page) == [ORIGIN + old]
    # Simulate Cache Storage at quota while the stale version is still present.
    page.evaluate("""() => {
      const orig = Cache.prototype.put;
      Cache.prototype.put = async function(req, res) {
        const ks = await this.keys();
        if (ks.some(k => k.url.endsWith('aaaaaaaaaaaa.bin'))) {
          throw new DOMException('quota exceeded', 'QuotaExceededError');
        }
        return orig.call(this, req, res);
      };
    }""")
    got = page.evaluate(f"fetchOnce('{new}').then(b => new TextDecoder().decode(b))")
    assert got == "new-bytes"
    assert _keys(page) == [ORIGIN + new]
    ctx.close()


def test_patched_finds_usable_version_among_multiple_cached_entries(browser):
    rnd = random.Random(7)
    v0 = rnd.randbytes(40_000)
    v1 = v0[:10_000] + b"x" * 20 + v0[10_020:]
    z0, z1 = gzip.compress(v0, mtime=0), gzip.compress(v1, mtime=0)
    h0, h1 = hashlib.sha256(z0).hexdigest(), hashlib.sha256(z1).hexdigest()
    ancient = "pool-1.000000000000.bin"
    old, new = f"pool-1.{h0[:12]}.bin", f"pool-1.{h1[:12]}.bin"
    patch = site_patch.make(v0, v1)
    psha = hashlib.sha256(patch).hexdigest()
    pname = f"pool-1.{h0[:12]}.{h1[:12]}.{psha}.bin"
    mirror_cfg = {
        "base": MIRROR,
        "sha": [h1],
        "next": {h0[:12]: f"{h1[:12]}.{psha}"},
        "raw": {h1[:12]: hashlib.sha256(v1).hexdigest()},
    }
    html = f"<script>{JS.replace(site_mirror.OFF, json.dumps(mirror_cfg))}</script>"
    ctx, page, asked = _open(
        browser,
        {ORIGIN + "p.html": html},
        {ORIGIN + ancient: b"too-old", ORIGIN + old: z0, MIRROR + pname: patch, MIRROR + new: z1},
    )
    page.goto(ORIGIN + "p.html", wait_until="domcontentloaded")
    # Put an unpatchable older version FIRST in Cache Storage, followed by the patchable one.
    page.evaluate(
        """async ([a, o]) => {
          const c = await caches.open('wtid-data');
          await c.put(a, await fetch(a));
          await c.put(o, await fetch(o));
        }""",
        [ORIGIN + ancient, ORIGIN + old],
    )
    asked.clear()
    got_len = page.evaluate(f"fetchOnce('{new}').then(b => b.byteLength)")
    assert got_len == len(v1)
    assert asked == [MIRROR + pname]  # patched, not full download
    ctx.close()


def test_bc_page_does_not_evict_national_patches(browser):
    patch_url = MIRROR + "pool-1.aaaaaaaaaaaa.bbbbbbbbbbbb." + ("0" * 64) + ".bin"
    bc_file = "pool-1.cccccccccccc.bin"
    ctx, page, _ = _open(
        browser,
        {ORIGIN + "bc/index.html": f"<script>{JS}</script>"},
        {ORIGIN + "bc/" + bc_file: b"bc-bytes"},
    )
    page.goto(ORIGIN + "bc/index.html", wait_until="domcontentloaded")
    page.evaluate(
        "async u => { const c = await caches.open('wtid-data');"
        " await c.put(u, new Response('p')); }",
        patch_url,
    )
    page.evaluate(f"fetchOnce('{bc_file}')")
    ks = _keys(page)
    assert patch_url in ks and ORIGIN + "bc/" + bc_file in ks
    ctx.close()


def test_cached_file_reports_progress_to_fetch_once_on(browser):
    name = "pool-1.dddddddddddd.bin"
    ctx, page, _ = _open(
        browser,
        {ORIGIN + "p.html": f"<script>{JS}</script>"},
        {ORIGIN + name: b"cached-data"},
    )
    page.goto(ORIGIN + "p.html", wait_until="domcontentloaded")
    page.evaluate(f"fetchOnce('{name}')")
    page.goto(ORIGIN + "p.html", wait_until="domcontentloaded")
    seen = page.evaluate(
        f"""async () => {{
          const events = [];
          fetchOnce.on = (u, n, all) => events.push([u, n, all]);
          await fetchOnce('{name}');
          return events;
        }}"""
    )
    assert seen == [[ORIGIN + name, 11, 11]]
    ctx.close()


def test_different_provinces_stay_co_cached_without_evicting_each_other(browser):
    ont = "pool-rows-prov-ontario.111111111111.bin"
    que = "pool-rows-prov-quebec.222222222222.bin"
    ctx, page, asked = _open(
        browser,
        {ORIGIN + "p.html": f"<script>{JS}</script>"},
        {ORIGIN + ont: b"ontario", ORIGIN + que: b"quebec"},
    )
    page.goto(ORIGIN + "p.html", wait_until="domcontentloaded")
    page.evaluate(f"fetchOnce('{ont}')")
    page.evaluate(f"fetchOnce('{que}')")
    assert set(_keys(page)) == {ORIGIN + ont, ORIGIN + que}
    asked.clear()
    page.goto(ORIGIN + "p.html", wait_until="domcontentloaded")
    got = page.evaluate(f"fetchOnce('{ont}').then(b => new TextDecoder().decode(b))")
    assert got == "ontario" and asked == []
    ctx.close()
