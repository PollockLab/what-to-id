#!/usr/bin/env python3
"""Check the live national Explore, Leaderboard, How it works and Confused pairs pages: each loads
without a page error, its header says Canada, and its links to these four stay on the national
site. Explore's map, the Leaderboard and Confused pairs offer the provinces, and a pick reaches the
address as prov=. A page that is not there (its build failed or had no data: a 404, or at the root
site_flip's redirect to bc/) is skipped, not failed.

    python scripts/live_pages_check.py [URL]
"""

import argparse
import sys

from playwright.sync_api import Error, sync_playwright

PAGES = ("explore.html", "leaderboard.html", "terms.html", "confusion.html")
PICK = "British Columbia"


def there(page, address, timeout):
    """Whether the national page is at this address: not a 404, not site_flip's redirect to bc/."""
    got = page.request.get(address, timeout=timeout)
    return got.status != 404 and "location.replace('bc/" not in got.text()


def check(browser, url, name, timeout):
    """The problems one page shows, empty when none; None when it is not there."""
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    errors, problems = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        # read without running it: the redirect leaves before a loaded page's body can be read
        if not there(page, url + name, timeout):
            page.close()
            return None
        page.goto(url + name, timeout=timeout)
        brand = page.locator(".site-bc").first.inner_text(timeout=timeout)
        if "Canada" not in brand:
            problems.append(f"the header says {brand!r}")
        hrefs = page.eval_on_selector_all(
            "a[href]:not(#since a)",  # Confused pairs' note points at BC's page on purpose
            "a => a.map(x => x.getAttribute('href'))",
        )
        problems += [
            f"links to {h}"
            for h in dict.fromkeys(hrefs)
            # a page that was not built is BC's: its link to bc/ is the right one
            if (to := h.split("?")[0].split("#")[0]).endswith(PAGES)
            and "bc/" in h
            and there(page, url + to.rsplit("/", 1)[-1], timeout)
        ]
        pick = (
            page.frame_locator("#map").locator("#prov")
            if name == PAGES[0]
            else page.locator("#prov")
        )
        if name != PAGES[2]:
            pick.select_option(label=PICK, timeout=timeout)
            page.wait_for_function("location.hash.includes('prov=')", timeout=timeout)
    except Error as e:
        problems.append(str(e).splitlines()[0])
    page.close()
    return problems + [f"page error: {e}" for e in errors]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("url", nargs="?", default="https://id.openbiodiversity.ca/")
    ap.add_argument("--timeout", type=float, default=60.0, help="seconds per step")
    args = ap.parse_args()
    url = args.url.rstrip("/") + "/"
    failed = False
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name in PAGES:
            problems = check(browser, url, name, args.timeout * 1000)
            if problems is None:
                print(f"{name}: skipped, not there (404 or a redirect to bc/)")
                continue
            print(f"{name}: {'; '.join(problems) or 'ok'}")
            failed |= bool(problems)
        browser.close()
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
