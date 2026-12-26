"""The map after one of its two record files fails, in Chromium: no share of all records is shown
from the part that did load. Runs offline on the stand-ins of test_explore_home_browser.py."""

import gzip
import json

import numpy as np

from what_to_id.map_points import encode_points
from what_to_id.page_map import align_totals, render_map

from . import test_explore_home_browser as eh
from .embeddings_fixture import TREE, pool_frame
from .test_tree_browser import serve

browser = eh.browser
SHARE = "document.getElementById('share').textContent"


def test_a_part_loaded_map_shows_no_share_of_all_records(browser, tmp_path):
    pool = pool_frame(range(1, 301))
    pool.loc[np.arange(300) % 5 > 0, "observed_on"] = "2020-08-15"
    blobs, meta = encode_points(pool, TREE)
    every = {g: {"2020-08": 1000} for g in meta["groups"]}
    raw = {"on": "2026-01-01", "obs": every, "up": every}
    blobs["pool-totals.bin"] = gzip.compress(json.dumps(align_totals(raw, meta)).encode())
    meta.setdefault("files", {})["totals"] = "pool-totals.bin"
    for name, blob in blobs.items():
        (tmp_path / name).write_bytes(blob)
    (tmp_path / "map.html").write_text(render_map(meta, freeze=None))
    server, url = serve(tmp_path)
    try:
        page = eh.open_page(browser, f"{url}/map.html?standalone=1")
        page.wait_for_function(f"{SHARE}.includes('still need an ID')")
        page.close()
        page, held = eh.open_page(browser, "about:blank"), []
        page.route(f"**/{meta['shards'][1]['file']}", lambda r: r.abort())
        page.route("**/pool-totals.bin", lambda r: held.append(r))
        page.goto(f"{url}/map.html?standalone=1")
        said = "document.getElementById('count').textContent.startsWith('Could not load')"
        page.wait_for_function(said)
        held.pop().continue_()  # the totals arrive after the failure and draw the counts again
        page.wait_for_timeout(500)
        assert page.evaluate(said)
        assert page.evaluate(SHARE) == ""
        page.close()
    finally:
        server.shutdown()
