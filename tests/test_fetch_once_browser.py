"""site_assets/fetch_once.js in Chromium: two frames share one download of a content-hashed file,
which comes from the mirror when one is named and answers with the right bytes."""

import collections
import functools
import hashlib
import http.server
import json
import threading
import time
from pathlib import Path

import pytest

from what_to_id import site_mirror

from . import test_identify_browser as ib

browser = ib.browser
JS = (Path(__file__).parents[1] / "src/what_to_id/site_assets/fetch_once.js").read_text()
OLD, NEW, PLAIN = "pool-1.aaaaaaaaaaaa.bin", "pool-1.0123456789ab.bin", "pool-1.bin"


@pytest.fixture
def site(tmp_path):
    for name in (OLD, NEW, PLAIN):
        (tmp_path / name).write_bytes(name.encode())
    asks = f"[fetchOnce('{NEW}'),fetchOnce('{NEW}'),fetchOnce('{PLAIN}')]"
    child = (
        f"<script>{JS}</script><script>window.got=Promise.all({asks}).then(function(a)"
        "{return a.map(function(b){return new TextDecoder().decode(b);});});</script>"
    )
    (tmp_path / "child.html").write_text(child)
    (tmp_path / "old.html").write_text(
        f"<script>{JS}</script><script>window.got=fetchOnce('{OLD}');</script>"
    )
    (tmp_path / "two.html").write_text(
        '<iframe src="child.html"></iframe><iframe src="child.html"></iframe>'
    )
    hits = collections.Counter()

    class Count(ib.Quiet):
        def do_GET(self):
            hits[self.path.lstrip("/")] += 1
            super().do_GET()

    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(Count, directory=str(tmp_path))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/", hits
    server.shutdown()


def keys(page):
    return page.evaluate(
        "caches.open('wtid-data').then(c=>c.keys()).then(k=>k.map(r=>r.url.split('/').pop()))"
    )


def test_two_frames_download_a_hashed_file_once_and_evict_its_old_version(browser, site):
    base, hits = site
    ctx = browser.new_context()
    page = ctx.new_page()
    page.goto(base + "old.html")
    page.evaluate("window.got")
    assert keys(page) == [OLD]
    page.goto(base + "two.html")
    for f in page.frames[1:]:
        f.wait_for_load_state()
        assert f.evaluate("window.got") == [NEW, NEW, PLAIN]
    assert hits[NEW] == 1  # one network request across both frames and both asks
    assert keys(page) == [NEW]  # the old version of pool-1 is gone
    ctx.close()


BIG = b"the large file" * 9000
SHA = hashlib.sha256(BIG).hexdigest()
MIRRORED = f"pool-1.{SHA[:12]}.bin"


@pytest.fixture
def mirror(site, tmp_path):
    """The site with one large file, and a second origin that answers as ``how[0]`` says."""
    base, hits = site
    (tmp_path / MIRRORED).write_bytes(BIG)
    how, asked = ["ok"], []

    class Mirror(ib.Quiet):
        def do_GET(self):
            asked.append(dict(self.headers))
            if how[0] == "slow":
                time.sleep(2)
            body = {"wrong": BIG[:-1] + b"!", "short": BIG[:-1]}.get(how[0], BIG)
            self.send_response(503 if how[0] == "down" else 200)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                if how[0] == "stalls":
                    self.wfile.write(body[:50])
                    self.wfile.flush()
                    time.sleep(2)
                self.wfile.write(body)
            except OSError:  # the page gave up
                pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Mirror)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    named = json.dumps({"base": f"http://127.0.0.1:{server.server_port}/", "sha": [SHA]})
    assert JS.count(site_mirror.OFF) == 1 and JS.count("SLOW=6000") == 1
    on = JS.replace(site_mirror.OFF, named).replace("SLOW=6000", "SLOW=400")
    (tmp_path / "on.html").write_text(f"<script>{on}</script>")
    (tmp_path / "off.html").write_text(f"<script>{JS}</script>")
    yield base, hits, how, asked
    server.shutdown()


GET = "n=>fetchOnce(n).then(b=>new TextDecoder().decode(b))"


@pytest.mark.parametrize("answer", ["ok", "down", "wrong", "short", "slow", "stalls"])
def test_a_large_file_comes_from_the_mirror_or_else_from_the_site(browser, mirror, answer):
    base, hits, how, asked = mirror
    how[0] = answer
    ctx = browser.new_context()
    page = ctx.new_page()
    page.goto(base + "on.html")
    page.evaluate("window.last=0;fetchOnce.on=(u,n,all)=>{last=n/all;}")
    assert page.evaluate(GET, MIRRORED) == BIG.decode()
    assert page.evaluate("last") == 1  # progress runs to the end on either road
    assert hits[MIRRORED] == (0 if answer == "ok" else 1)
    assert len(asked) == 1 and "Referer" not in asked[0] and "Cookie" not in asked[0]
    # kept under the site's own address: the next page asks nobody, mirror named or not
    assert keys(page) == [MIRRORED]
    page.goto(base + "off.html")
    assert page.evaluate(GET, MIRRORED) == BIG.decode()
    assert hits[MIRRORED] == (0 if answer == "ok" else 1) and len(asked) == 1
    ctx.close()


def test_the_mirror_is_asked_only_for_the_files_it_holds_and_never_after_a_failure(browser, mirror):
    base, hits, how, asked = mirror
    ctx = browser.new_context()
    page = ctx.new_page()
    page.goto(base + "off.html")
    assert page.evaluate(GET, MIRRORED) == BIG.decode()
    page.evaluate("caches.delete('wtid-data')")
    page.goto(base + "on.html")
    assert page.evaluate(GET, NEW) == NEW and page.evaluate(GET, PLAIN) == PLAIN
    assert not asked and hits[MIRRORED] == 1
    how[0] = "down"
    assert page.evaluate(GET, MIRRORED) == BIG.decode()
    page.evaluate("caches.delete('wtid-data')")
    assert page.evaluate(GET, f"{MIRRORED}?again") == BIG.decode()
    assert len(asked) == 1 and hits[f"{MIRRORED}?again"] == 1
    ctx.close()


def test_a_browser_that_cannot_see_the_bytes_come_in_keeps_to_the_site(browser, mirror):
    base, hits, _, asked = mirror
    ctx = browser.new_context()
    ctx.add_init_script("delete window.TransformStream")
    page = ctx.new_page()
    page.goto(base + "on.html")
    assert page.evaluate(GET, MIRRORED) == BIG.decode()
    assert not asked and hits[MIRRORED] == 1
    ctx.close()
