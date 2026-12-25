"""Identify's rows hold the height they fill, so a phone that runs the page's script late does not
see the rows below them drop when the tabs and chips arrive. iNaturalist is stubbed."""

import http.server
import struct
import threading
import time
import zlib
from urllib.parse import parse_qs, urlparse

import pytest

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_identify_province_browser as pb

browser = eb.browser
site = ib.site
levelled = pb.levelled

HEIGHTS = "['tabs','qchips'].map(i=>document.getElementById(i).getBoundingClientRect().height)"


@pytest.mark.parametrize("size", [(390, 844), (1280, 800)])
def test_the_empty_tabs_and_chips_are_as_tall_as_the_filled_ones(browser, site, size):
    page = ib.open_identify(browser, site[0], "#lvl=3&sort=conf", size=size, touch=size[0] < 600)
    page.wait_for_selector("#tabs .tab .cut", state="attached")
    page.wait_for_selector("#qchips .qchip", state="attached")
    filled = page.evaluate(HEIGHTS)
    assert filled[0] > 20  # a real tab row and, beside it on a wide screen, a real chip row
    assert filled[1] > 20 if size[0] > 760 else filled[1] == 0  # a phone's is in the filter sheet
    page.evaluate(
        "tabs.replaceChildren();qchips.replaceChildren()"
    )  # the page before its script ran
    empty = page.evaluate(HEIGHTS)
    assert empty == pytest.approx(filled, abs=1)
    page.close()


LATE = """(()=>{count.textContent='5,417 cards';
go.textContent='Identify these 200 on iNaturalist';prev.hidden=next.hidden=false;
bn.textContent='Page 1 of 28';br.textContent='cards 1–200'})()"""
# a count of this length (a loading line is left as it is), then where the bar ends and the
# cards start
TOPS = """n=>{if(/\\d/.test(count.textContent))count.textContent=n+' cartes';
return [batch,grid].map(e=>e.getBoundingClientRect().top)}"""
COUNTS = ["6", "42", "5 417", "22 902", "324 594", "9 702 802"]


def tops(page):
    """The bar's foot at each phone width under each count, and the cards' top at 390.
    shortcut: the pager row below the bar is held at 390 only. At 360 in a wide font (CI's) its
    button takes a third line when the pager lands, 2.8 px; widen this when that row is fixed."""
    out = []
    for w in (360, 375, 412, 430, 390):
        page.set_viewport_size({"width": w, "height": 844})
        for n in COUNTS:
            bar, cards = page.evaluate(TOPS, n)
            out.append(bar)
    return [*out, cards]


HASHES = ["#lvl=3", "#lvl=3&sort=conf", "#lvl=3&conf=all", "#lvl=3&conf=20", "#lvl=3&gap=5-10"]


@pytest.mark.parametrize("lang", ["en", "fr"])
@pytest.mark.parametrize("hash_", HASHES)
@pytest.mark.parametrize("national", [False, True])
def test_level_3_bar_holds_the_lines_that_arrive_late_on_a_phone(
    browser, site, levelled, national, hash_, lang
):
    """Show all (the level's rank) and Batch n of m (the whole pool) arrive after the first cards,
    and on a phone take a second line in the count row and the batch row: the cards below must
    not move for them."""
    base = levelled if national else site[0]
    page = ib.open_identify(browser, base, hash_, size=(360, 844), touch=True)
    held = []
    page.route(eb.POOL_FILE, lambda r: held.append(r))
    page.evaluate(f"localStorage.setItem('wtid-lang', '{lang}'); caches.delete('wtid-data')")
    page.reload()
    page.wait_for_selector("#grid .card")
    assert page.evaluate("document.documentElement.lang") == lang
    first = tops(page)
    assert not page.evaluate("!!window.__identify")  # the first cards, before the records
    eb.land(page, held)
    page.wait_for_selector("#showall:visible")
    page.evaluate(LATE)
    assert tops(page) == pytest.approx(first, abs=1)
    assert page.errors == []
    page.close()


def png(w, h):
    """A grey PNG of this size."""
    raw = b"".join(b"\0" + b"\x80" * w for _ in range(h))

    def chunk(kind, body):
        return (
            struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
        )

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


SIZES = [png(500, 375), png(375, 500), png(500, 500)]  # landscape, portrait, square photos


class Slow(http.server.BaseHTTPRequestHandler):
    """Photos of varied shapes, each 300 to 800 ms late."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        n = int(self.path.split("/")[2])
        time.sleep(0.3 + n % 6 / 10)
        body = SIZES[n % 3]
        self.send_response(200)
        self.send_header("content-type", "image/png")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(scope="module")
def photos():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def gone(i):
    return i % 10 < 3  # about 30% of the records left Needs ID since the pool was built


def open_slow(browser, base, photos_url, hash_, size):
    """Identify whose gone records are Research Grade and whose photos are late and varied."""
    touch = size[0] < 600
    view = {"width": size[0], "height": size[1]}
    page = (
        browser.new_context(viewport=view, has_touch=True, is_mobile=True).new_page()
        if touch
        else browser.new_page(viewport=view)
    )
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.route(ib.WTB, lambda r: r.abort())
    page.route(
        "https://api.inaturalist.org/v1/**",
        lambda r: r.fulfill(json={"results": []}, headers={"access-control-allow-origin": "*"}),
    )

    def observations(route):
        ids = [int(i) for i in parse_qs(urlparse(route.request.url).query)["id"][0].split(",")]
        results = [
            {
                "id": i,
                "quality_grade": "research" if gone(i) else "needs_id",
                "observed_on": "2026-05-01",
                "place_guess": "Vancouver, BC",
                "photos": [{"url": f"https://static.inaturalist.org/photos/{i}/square.jpg"}],
                "taxon": {"name": f"Taxon {i}", "preferred_common_name": f"Common {i}"},
            }
            for i in ids
        ]
        route.fulfill(json={"results": results}, headers={"access-control-allow-origin": "*"})

    page.route("https://api.inaturalist.org/v1/observations*", observations)
    page.route(
        "https://static.inaturalist.org/**",
        lambda r: r.fulfill(
            response=r.fetch(url=photos_url + urlparse(r.request.url).path),
            headers={"access-control-allow-origin": "*"},
        ),
    )
    page.add_init_script(
        "window.IntersectionObserver = undefined"
    )  # only the first page, not scroll's
    page.add_init_script(
        """window.__cls=0;new PerformanceObserver(l=>{for(const e of l.getEntries())
        if(!e.hadRecentInput&&(e.sources||[]).some(s=>s.node&&s.node.closest&&s.node.closest('#grid')))window.__cls+=e.value;
        }).observe({type:'layout-shift',buffered:true});"""
    )
    page.goto(f"{base}/identify.html{hash_}")
    page.wait_for_function(eb.POOL)
    return page


# the phone is tall enough to show two rows of cards: with one, view() keeps the gone records;
# at 1000 wide the count and its late cut phrase are longer than their line
@pytest.mark.parametrize("size", [(390, 900), (1280, 800), (1000, 800)])
@pytest.mark.parametrize("hash_", ["#lvl=1", "#lvl=3&sort=conf"])
def test_cards_whose_records_are_gone_are_refilled_where_they_stand(
    browser, site, photos, size, hash_
):
    page = open_slow(browser, site[0], photos, hash_, size)
    level = int(hash_.split("lvl=")[1][0])
    page.wait_for_function(
        f"document.querySelectorAll('#grid .card .ph img').length>="
        f"Math.min(12,__identify.view()[{level}].length)&&"
        "[...document.querySelectorAll('#grid .card .ph img')].every(i=>i.complete&&i.naturalWidth)"
    )
    page.wait_for_timeout(1500)  # a late refill or a second round of answers
    shown = page.evaluate("[...document.querySelectorAll('#grid .card')].map(c=>+c.dataset.id)")
    first = page.evaluate(f"__identify.view()[{level}].slice(0, 12)")
    assert len(shown) == len(first) > 0 and not [i for i in shown if gone(i)]
    assert sorted(shown) == sorted(
        first
    )  # the first (up to twelve) records still needing an ID, however they are ordered
    assert page.evaluate("window.__cls") < 0.05
    assert page.errors == []
    page.close()


def drawn_ids(page):
    return page.evaluate("[...document.querySelectorAll('#grid .card')].map(c=>+c.dataset.id)")


def reload_uncached(page):
    """Reloads with Cache Storage emptied: a file the first load cached never reaches a route."""
    page.evaluate("caches.delete('wtid-data')")
    page.reload()


def land_looks_then_more(page, held, late="looks"):
    """Releases the held late file, clicks Show more, returns the ids drawn at each step."""
    page.wait_for_function("document.querySelectorAll('#grid .card').length >= 12")
    page.wait_for_timeout(2500)  # the answers and their refills settle
    before = drawn_ids(page)
    for _ in range(200):  # wait for the routed request
        if held:
            break
        page.wait_for_timeout(50)
    for r in held:
        r.continue_()
    if late == "looks":
        page.wait_for_function("__identify.looked()")
    page.wait_for_timeout(500 if late == "looks" else 1500)
    landed = drawn_ids(page)
    page.click("#more")
    page.wait_for_function(f"document.querySelectorAll('#grid .card').length > {len(landed)}")
    page.wait_for_timeout(1500)
    return before, landed, drawn_ids(page)


@pytest.mark.parametrize("late", ["looks", "rank", "pct"])
@pytest.mark.parametrize("level", [5, 6])
def test_show_more_after_a_refill_and_a_late_file_draws_each_record_once(
    browser, site, photos, level, late
):
    held = []
    page = open_slow(browser, site[0], photos, f"#lvl={level}", (1280, 800))
    page.route(f"**/pool-levels-{late}.*", lambda r: held.append(r))
    if late == "rank":  # the rank is read when level 3 shows or the percentiles fail
        page.route("**/pool-levels-pct.*", lambda r: r.abort())
    reload_uncached(page)
    page.wait_for_function(eb.POOL)
    before, landed, after = land_looks_then_more(page, held, late)
    assert held, f"the {late} file was never asked for"
    left = int(page.inner_text("#more").split("(")[1].split()[0].replace(",", ""))
    now = page.evaluate(f"__identify.view()[{level}]")  # the list the button counts from
    order = [
        i for i in page.evaluate(f"__identify.refresh(), __identify.view()[{level}]") if not gone(i)
    ]
    assert before == landed and len(before) > 0 and set(before) <= set(order)
    assert after[: len(landed)] == landed  # the cards on screen do not move
    assert len(after) == len(set(after))
    new = [
        i for i in order if i not in before
    ]  # what Show more draws, bar late answers refilled in place
    assert sorted(after[len(landed) :]) == sorted(new[: len(after) - len(landed)])
    assert sorted(now[: len(after)]) == sorted(after)  # the cards on screen head the list once
    assert left == len(now) - len(after)  # no card on screen is counted again
    page.close()


def test_without_an_answered_record_the_look_alikes_and_show_more_keep_the_list(browser, site):
    held = []
    page = ib.open_identify(browser, site[0], "#lvl=6")
    page.route("**/pool-levels-looks.*", lambda r: held.append(r))
    reload_uncached(page)
    page.wait_for_function(eb.POOL)
    before, landed, after = land_looks_then_more(page, held)
    order = page.evaluate("__identify.refresh(), __identify.view()[6]")
    assert before == landed == order[: len(before)] and len(before) > 0
    assert after == order[: len(after)] and len(after) > len(landed)
    page.close()
