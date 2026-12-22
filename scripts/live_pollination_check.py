#!/usr/bin/env python3
"""Cold-load check of the live national Pollination page: it must load its data (window.__food)
with no page error, say Canada in its heading, and narrow its observations when a province is
picked (prov= in the hash), back to the full count on All of Canada. The page is optional: a 404
(its build step failed or was skipped) is a skip with exit 0, not a failure.

    python scripts/live_pollination_check.py [URL] [--timeout 90]
"""

import argparse
import json
import sys

from playwright.sync_api import Error, TimeoutError, sync_playwright

PAGE = "pollination.html"
COUNT = "document.getElementById('src').textContent"


def load(browser, url, timeout):
    """One cold load in a fresh context: the heading, Canada's and BC's counts, the page errors."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    r = {"h1": None, "canada": None, "bc": None, "errors": [], "failed": None, "missing": False}
    page.on("pageerror", lambda e: r["errors"].append(str(e)))
    stage = "navigation"
    try:
        resp = page.goto(url, timeout=timeout * 1000)
        if resp is not None and resp.status == 404:
            r["missing"] = True
            ctx.close()
            return r
        stage = "data"
        page.wait_for_function("!!window.__food", timeout=timeout * 1000)
        r["h1"], r["canada"] = page.text_content("h1"), page.evaluate(COUNT)
        stage = "province select"
        page.select_option("#prov", "British Columbia", timeout=5000)
        page.wait_for_function("location.hash.indexOf('prov=British')>=0", timeout=5000)
        r["bc"] = page.evaluate(COUNT)
        page.select_option("#prov", "", timeout=5000)
        page.wait_for_function("location.hash.indexOf('prov=')<0", timeout=5000)
        if page.evaluate(COUNT) != r["canada"]:
            r["failed"] = "All of Canada does not restore the count"
    except TimeoutError:
        r["failed"] = f"no {stage} within {timeout} s"
    except Error as e:
        r["failed"] = f"{stage}: {str(e).splitlines()[0]}"
    ctx.close()
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("url", nargs="?", default="https://id.openbiodiversity.ca/")
    ap.add_argument("--timeout", type=float, default=90.0, help="seconds per load")
    a = ap.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        r = load(browser, a.url.rstrip("/") + "/" + PAGE, a.timeout)
        browser.close()
    if r["missing"]:
        print(f"SKIP: {PAGE} is not on the site (HTTP 404), so there is nothing to check")
        return 0
    bad = []
    print(f"{PAGE}: {r}")
    if r["failed"]:
        bad.append(r["failed"])
    if r["errors"]:
        bad.append(f"page errors {r['errors']}")
    if r["h1"] is not None and "Canada" not in r["h1"]:
        bad.append(f"the heading {r['h1']!r} does not say Canada")
    if r["bc"] is not None and r["bc"] == r["canada"]:
        bad.append(f"picking British Columbia leaves the count at {r['canada']!r}")
    print(json.dumps({"url": a.url, "run": r, "failures": bad}))
    for b in bad:
        print(f"FAIL: {b}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
