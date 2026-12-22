"""scripts/live_pages_check.py on a local site: a page that is not there is skipped, a page that is
there and broken fails the check."""

import functools
import http.server
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from . import test_leaderboard_browser as lb

browser = lb.browser  # skips the module without Chromium, as the other browser tests do
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "live_pages_check.py"


def run(root):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/"
        return subprocess.run(
            [sys.executable, str(SCRIPT), url, "--timeout", "5"], capture_output=True, text=True
        )
    finally:
        server.shutdown()


@pytest.mark.usefixtures("browser")
def test_pages_not_there_are_skipped_and_a_broken_one_fails(tmp_path):
    done = run(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.count("skipped, not there (404") == 4
    (tmp_path / "terms.html").write_text(
        '<!doctype html><span class="site-bc"> · BC</span><a href="bc/terms.html">x</a>'
        '<a href="bc/confusion.html">y</a><p id="since"><a href="bc/explore.html">z</a></p>'
    )
    (tmp_path / "explore.html").write_text("<!doctype html>")
    done = run(tmp_path)
    assert done.returncode == 1
    assert "links to bc/explore.html" not in done.stdout  # the note's link is meant
    assert "terms.html: the header says" in done.stdout and "links to bc/terms.html" in done.stdout
    assert "bc/confusion.html" not in done.stdout  # not built here, so BC's is the page to link


@pytest.mark.usefixtures("browser")
def test_a_page_that_is_the_redirect_to_bc_is_skipped(tmp_path):
    (tmp_path / "bc").mkdir()
    for name in ("explore.html", "leaderboard.html", "terms.html", "confusion.html"):
        (tmp_path / "bc" / name).write_text('<!doctype html><span class="site-bc"> · BC</span>')
    subprocess.run([str(SCRIPT.parent / "site_flip.sh"), "redirects", tmp_path], check=True)
    done = run(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.count("skipped, not there (404") == 4
