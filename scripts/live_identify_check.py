#!/usr/bin/env python3
"""Cold-load check of a live Identify page: seconds to the first card, to real photos on the first
row, and to the full pool once asked for (window.__identify). Fails on any page error, any
duplicate card, or a median over a budget. The budgets are loose: they catch a 13 s failure, not tenths of a second.

    python scripts/live_identify_check.py [URL] [--loads 3] [--photos-budget 5] [--pool-budget 30]
"""

import argparse
import json
import statistics
import sys
import time

from playwright.sync_api import Error, TimeoutError, sync_playwright

PHOTOS = (
    "(() => { const i = [...document.querySelectorAll('#grid .card img')].slice(0, 4);"
    " return i.length === 4 && i.every(m => m.complete && m.naturalWidth > 0); })()"
)
# the page leaves the pool until something needs it: this event asks for it
POOL = "!!window.__identify||(document.dispatchEvent(new Event('wtid-pool')),false)"
DUPES = (
    "(() => { const i = [...document.querySelectorAll('#grid .card')].map(c => c.dataset.i);"
    " return i.length - new Set(i).size; })()"
)


def load(browser, url, timeout):
    """One cold load in a fresh context: the times, the page errors and the duplicate cards."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    r = {"card": None, "photos": None, "pool": None, "errors": [], "dupes": 0, "failed": None}
    page.on("pageerror", lambda e: r["errors"].append(str(e)))
    t0 = time.monotonic()
    stage = "navigation"
    try:
        page.goto(url, wait_until="commit", timeout=timeout * 1000)
        for label, key, js in (
            ("first card", "card", "!!document.querySelector('#grid .card')"),
            ("first-row photos", "photos", PHOTOS),
            ("full pool", "pool", POOL),
        ):
            stage = label
            ms = max(1, (timeout - (time.monotonic() - t0)) * 1000)
            page.wait_for_function(js, timeout=ms, polling=50)
            r[key] = round(time.monotonic() - t0, 2)
        r["dupes"] = page.evaluate(DUPES)
    except TimeoutError:
        r["failed"] = f"no {stage} within {timeout} s"
    except Error as e:
        r["failed"] = f"{stage}: {str(e).splitlines()[0]}"
    ctx.close()
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("url", nargs="?", default="https://id.openbiodiversity.ca/canada/")
    ap.add_argument("--loads", type=int, default=3)
    ap.add_argument("--photos-budget", type=float, default=5.0)
    ap.add_argument("--pool-budget", type=float, default=30.0)
    ap.add_argument("--timeout", type=float, default=90.0, help="seconds per load")
    a = ap.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        runs = [load(browser, a.url, a.timeout) for _ in range(a.loads)]
        browser.close()
    bad = []
    for n, r in enumerate(runs, 1):
        print(f"load {n}: {r}")
        if r["failed"]:
            bad.append(f"load {n}: {r['failed']}")
        if r["errors"]:
            bad.append(f"load {n}: page errors {r['errors']}")
        if r["dupes"]:
            bad.append(f"load {n}: {r['dupes']} duplicate cards")
    med = {}
    for key, budget in (("photos", a.photos_budget), ("pool", a.pool_budget)):
        vals = [r[key] for r in runs if r[key] is not None]
        med[key] = statistics.median(vals) if vals else None
        if med[key] is not None and med[key] > budget:
            bad.append(f"median {key} time {med[key]} s is over the {budget} s budget")
    print(json.dumps({"url": a.url, "median": med, "runs": runs, "failures": bad}))
    for b in bad:
        print(f"FAIL: {b}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
