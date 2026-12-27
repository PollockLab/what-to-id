"""Photo search by province: the id files the page builder writes, the reader that keeps a
province's rows before the cut, the deeper list, and the address."""

import gzip
import json

import numpy as np
import pytest

from what_to_id import atlas_search_page, map_points, site_files

from .test_atlas_search_js import NODE, node

NAMES = ["Ontario", "Quebec", "Outside Canada", "Unknown"]
DAY0 = "2024-07-01"  # day 184 is 2025-01-01


def write_map(site, ids, codes, days, names=NAMES):
    """A map page as page_map leaves it, as far as the search build reads it: one shard of
    ``ids`` (any order) with their observed day offsets, and each record's province code."""
    site.mkdir(parents=True, exist_ok=True)
    order = np.argsort(ids)
    n = len(ids)
    zero = {w: np.zeros(n, f"<u{w}") for w in (1, 2)}
    cols = [map_points._step("id", np.asarray(ids)[order].astype(np.int64))]
    cols += [zero[2], zero[2], np.asarray(days)[order].astype("<u2"), zero[2], zero[2]]
    cols += [zero[1], zero[1], zero[1]]
    (site / "pool-0.bin").write_bytes(gzip.compress(b"".join(map_points._planes(c) for c in cols)))
    meta = {"shards": [{"file": "pool-0.bin", "n": n}], "day0": DAY0, "taxa": "taxa.bin"}
    if names:
        (site / "pool-admin1.bin").write_bytes(
            gzip.compress(np.asarray(codes)[order].astype("u1").tobytes())
        )
        meta |= {"admin1": names, "files": {"admin1": "pool-admin1.bin"}}
    (site / site_files.MAP_NAME).write_text(
        f"<script>{site_files.START}{site_files.dump(meta)}{site_files.END}{{}};</script>"
    )


def unpack(path):
    raw = np.frombuffer(gzip.decompress(path.read_bytes()), "u1")
    return np.cumsum(raw.reshape(4, -1).T.copy().view("<u4").ravel(), dtype=np.int64)


def test_province_files_hold_each_provinces_records_since_the_index_began(tmp_path):
    ids = np.array([4_000_000_000, 7, 300, 20, 5000, 61, 62, 63])
    codes = [0, 0, 0, 1, 1, 2, 3, 0]
    days = [184, 400, 183, 900, map_points.NO_DAY, 500, 500, 184]
    write_map(tmp_path, ids, codes, days)
    rows = atlas_search_page.province_files(tmp_path)
    # 300 was observed the day before 2025 and 5000 has no date; the last two names are no province
    assert [r[:2] for r in rows] == [["Ontario", "Ontario"], ["Quebec", "Québec"]]
    assert unpack(tmp_path / rows[0][2]).tolist() == [7, 63, 4_000_000_000]
    assert unpack(tmp_path / rows[1][2]).tolist() == [20]
    files = site_files.read_meta((tmp_path / site_files.MAP_NAME).read_text())["files"]
    assert files["search_prov=Ontario"] == rows[0][2] and files["search_prov=Quebec"] == rows[1][2]
    assert rows[0][2] in site_files.data_files(json.loads((tmp_path / "map-meta.json").read_text()))


def test_no_province_files_without_provinces_or_a_map_page(tmp_path, monkeypatch):
    assert atlas_search_page.province_files(tmp_path / "none") == []
    write_map(tmp_path / "bc", [1, 2], [], [200, 200], names=None)
    assert atlas_search_page.province_files(tmp_path / "bc") == []
    # the BC build never asks, even beside a map page that names provinces
    write_map(tmp_path / "site", [1, 2], [0, 1], [200, 200])
    html = atlas_search_page.build(tmp_path / "site").read_text()
    assert '"prov"' not in html and not list((tmp_path / "site").glob("search-prov*"))
    monkeypatch.setattr(atlas_search_page, "PLACE_ID", 6712)
    html = atlas_search_page.build(tmp_path / "site").read_text()
    assert '"prov": [["Ontario", "Ontario", "search-prov-ontario.' in html


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_id_set_reads_a_province_file_and_the_address_round_trips(tmp_path):
    ids = np.random.default_rng(3).choice(2**32 - 2, 500, replace=False) + 1
    write_map(tmp_path, ids, [0] * 500, [200] * 500)
    name = atlas_search_page.province_files(tmp_path)[0][2]
    got = node(f"""
      const raw = require('zlib').gunzipSync(fs.readFileSync({str(tmp_path / name)!r}));
      const has = META.idSet(new Uint8Array(raw)), ids = {json.dumps(ids.tolist())};
      const state = {{kind: 'text', text: 'a bird', include: [], exclude: [],
        prov: 'British Columbia', depth: 600}};
      out({{all: ids.every(has), near: ids.filter(i => has(i + 1) || has(i - 1)).length,
        edge: [has(0), has(4294967295)], hash: META.toHash(state),
        back: META.parseHash(META.toHash(state)),
        plain: META.toHash({{kind: 'text', text: 'a bird'}}),
        id: META.parseHash('#id=5&prov=Quebec&depth=400'),
        bad: META.parseHash('#q=x&depth=abc')}});""")
    near = len(set(ids.tolist()) & (set((ids + 1).tolist()) | set((ids - 1).tolist())))
    assert got["all"] and got["near"] == near and got["edge"] == [False, False]
    # the province as Identify's address spells it (encodeURIComponent), then the depth
    assert got["hash"] == "#q=a+bird&prov=British%20Columbia&depth=600"
    assert got["back"] == {
        "kind": "text",
        "text": "a bird",
        "include": [],
        "exclude": [],
        "prov": "British Columbia",
        "depth": 600,
    }
    assert got["plain"] == "#q=a+bird"
    assert got["id"] == {"kind": "id", "id": 5, "include": [], "exclude": [], "prov": "Quebec"}
    assert "depth" not in got["bad"]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_keep_filters_before_the_cut_and_deep_extends_for_no_more_bytes(tmp_path):
    pytest.importorskip("faiss")
    from .atlas_index_fixture import write_fixture

    ref = write_fixture(tmp_path)
    got = node(
        f"""(async () => {{
      const idx = await IDX.open('http://data.test/atlas/', {{fetch: fakeFetch}});
      const q = Float32Array.from({json.dumps(ref["queries"][0])}), ids = h => h.map(x => x.id);
      const plain = ids(await idx.search(q, {{k: 200}}));
      const bytes = () => requests.reduce((s, r) => s + r.bytes, 0);
      requests.length = 0;
      const again = ids(await idx.search(q, {{k: 200}})), cost = bytes();
      requests.length = 0;
      const deep = ids(await idx.search(q, {{k: 200, deep: 2000}})), deepCost = bytes();
      const odd = ids(await idx.search(q, {{k: 200, deep: 2000, keep: id => id % 2 === 1}}));
      const cut = ids(await idx.search(q, {{k: 200, keep: id => id % 2 === 1}}));
      out({{plain, again, deep, odd, cut, cost, deepCost}});
    }})()""",
        tmp_path,
    )
    plain, deep, odd = got["plain"], got["deep"], got["odd"]
    assert got["again"] == plain and deep[:200] == plain  # a visitor's first 200 are unchanged
    assert got["deepCost"] == got["cost"]  # the deeper list is ranked from what stage 1 read
    assert len(deep) > 1000 and len(set(deep)) == len(deep)
    # kept before the cut: 200 odd ids, not the odd ones among the best 200
    assert len(got["cut"]) == 200 and all(i % 2 for i in odd) and odd[:200] == got["cut"]
    assert {i for i in deep if i % 2} <= set(odd)
    assert len([i for i in plain if i % 2]) < 150
