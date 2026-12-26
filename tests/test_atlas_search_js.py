"""The browser index reader reproduces `atlas_index.search` and `lookup_neighbors` over Range."""

import json
import math
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from what_to_id import page_identify
from what_to_id.atlas_neighbors import lookup_neighbors, write_neighbor_records

from .atlas_index_fixture import (
    FIXTURE_DELTA,
    FIXTURE_DIMS,
    FIXTURE_ROWS,
    clustered_unit,
    write_fixture,
)

ASSETS = Path(__file__).parents[1] / "src/what_to_id/atlas_search_assets"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")
pytest.importorskip("faiss")

# A file-backed fetch that honours Range like the real host and records every request.
HARNESS = """
const fs = require('fs'), path = require('path');
const IDX = require(%(index)r), NEAR = require(%(near)r);
const META = require(%(meta)r), ENC = require(%(enc)r);
const DIR = %(dir)r, requests = [];
function fakeFetch(url, opts) {
  const name = url.replace('http://data.test/atlas/', ''), file = path.join(DIR, name);
  if (!fs.existsSync(file)) return Promise.resolve(new Response('', {status: 404}));
  const buf = fs.readFileSync(file), r = opts && opts.headers && opts.headers.Range;
  if (!r) { requests.push({name, bytes: buf.length}); return Promise.resolve(new Response(buf)); }
  const [a, b] = r.replace('bytes=', '').split('-').map(Number);
  requests.push({name, bytes: b - a + 1, start: a});
  return Promise.resolve(new Response(buf.subarray(a, b + 1), {status: 206}));
}
const out = (v) => console.log(JSON.stringify(v));
"""


def node(script, directory=None, timeout=120):
    pre = HARNESS % {
        "index": str(ASSETS / "atlas_search_index.js"),
        "near": str(ASSETS / "atlas_search_near.js"),
        "meta": str(ASSETS / "atlas_search_meta.js"),
        "enc": str(ASSETS / "atlas_search_encoder.js"),
        "dir": str(directory or "."),
    }
    done = subprocess.run(
        [NODE], input=pre + script, capture_output=True, text=True, check=False, timeout=timeout
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.fixture(scope="module")
def fixture(tmp_path_factory):
    directory = tmp_path_factory.mktemp("atlas-fixture")
    return directory, write_fixture(directory)


def probed_bytes(directory, query, nprobe):
    """Expected id+code bytes for the probed lists of every part, from the files themselves."""
    mf = json.loads((directory / "manifest.json").read_text())
    c = np.fromfile(directory / "centroids.f16", dtype="<f2").reshape(mf["nlist"], mf["dims"])
    coarse = c.astype(np.float32) @ np.asarray(query, dtype=np.float32)
    probe = np.argsort(-coarse, kind="stable")[:nprobe]
    total = 0
    for part in mf["parts"]:
        off = np.fromfile(directory / f"{part['name']}.offsets.u32", dtype="<u4").astype(np.int64)
        total += int((off[probe + 1] - off[probe]).sum()) * (4 + mf["m"])
    return total


def test_search_matches_python_reference_exactly(fixture):
    directory, ref = fixture
    script = f"""(async () => {{
      const ref = {json.dumps({"q": ref["queries"], "s": ref["searches"], "k": ref["k"]})};
      const res = [];
      for (const s of ref.s) {{
        const idx = await IDX.open('http://data.test/atlas/', {{fetch: fakeFetch}});
        const per = [];
        for (const q of ref.q)
          per.push(await idx.search(Float32Array.from(q), {{k: ref.k, nprobe: s.nprobe}}));
        res.push(per);
      }}
      out(res);
    }})()"""
    got = node(script, directory)
    for per, expected in zip(got, ref["searches"], strict=True):
        for hits, ids, scores in zip(per, expected["ids"], expected["scores"], strict=True):
            n = sum(1 for i in ids if i != -1)
            assert [h["id"] for h in hits] == ids[:n]
            assert max(ids) > 2**31, "fixture should exercise ids above int32"
            np.testing.assert_allclose([h["score"] for h in hits], scores[:n], atol=1e-4)
    assert any(h["id"] > 2**31 for per in got for hits in per for h in hits)


def test_vector_reconstructs_a_hit_from_its_codes(fixture):
    """The first six reference queries are rows of the index: each top hit is that row, and its
    reconstruction from PQ plus refine codes lands close to the stored vector (both parts)."""
    directory, ref = fixture
    # the reference queries all sit in the base part; one delta row covers the whole-file read
    delta = clustered_unit(FIXTURE_ROWS + FIXTURE_DELTA, FIXTURE_DIMS, 24, seed=0)[FIXTURE_ROWS]
    queries = ref["queries"][:6] + [delta.tolist()]
    script = f"""(async () => {{
      const idx = await IDX.open('http://data.test/atlas/', {{fetch: fakeFetch, whole: 4 << 20}});
      const res = [];
      for (const q of {json.dumps(queries)}) {{
        const hits = await idx.search(Float32Array.from(q), {{k: 3, nprobe: 16}});
        const x = await idx.vector(hits[0].tag);
        let dot = 0, n = 0;
        for (let i = 0; i < x.length; i++) {{ dot += x[i] * q[i]; n += x[i] * x[i]; }}
        const part = Math.floor(hits[0].tag / 4294967296);
        res.push({{top: hits[0].score, cos: dot, norm: n, part: part}});
      }}
      out(res);
    }})()"""
    got = node(script, directory)
    assert {r["part"] for r in got} == {0, 1}
    for r in got:
        assert r["top"] > 0.95 and r["cos"] > 0.9 and abs(r["norm"] - 1) < 1e-4


def test_range_reads_fetch_only_probed_lists(fixture):
    directory, ref = fixture
    mf = json.loads((directory / "manifest.json").read_text())
    data_total = sum(
        (directory / f"{p['name']}.{ext}").stat().st_size
        for p in mf["parts"]
        for ext in ("ids.u32", "codes.u8")
    )
    query = ref["queries"][0]
    script = f"""(async () => {{
      const idx = await IDX.open('http://data.test/atlas/', {{fetch: fakeFetch}});
      const q = Float32Array.from({json.dumps(query)});
      const report = [];
      for (const nprobe of [1, 4, 16]) {{
        requests.length = 0;
        const fresh = await IDX.open('http://data.test/atlas/', {{fetch: fakeFetch}});
        await fresh.search(q, {{k: 10, nprobe}});
        const lists = () => requests.filter(r => /[.](ids|codes)[.]/.test(r.name));
        const first = lists(), again = first.length;
        await fresh.search(q, {{k: 10, nprobe}});
        report.push({{nprobe, data: first.reduce((a, r) => a + r.bytes, 0), n: first.length,
                     cachedExtra: lists().length - again}});
      }}
      out(report);
    }})()"""
    for row in node(script, directory):
        assert row["data"] == probed_bytes(directory, query, row["nprobe"])
        assert row["cachedExtra"] == 0, "repeat query must hit the list cache"
        if row["nprobe"] == 16:  # every list: all ranges are adjacent, one per file per part
            assert row["n"] == 2 * len(mf["parts"]) and row["data"] == data_total
        else:
            assert row["data"] < data_total


# A host that redirects each file to a signed CDN URL, like Hugging Face, and can expire the URLs.
REDIRECTING = """
const hub = {resolves: {}, cdn: 0, expired: false};
function hubFetch(url, opts) {
  const res = (body, status, extra) => Object.assign({ok: status < 300, status,
    arrayBuffer: async () => body.buffer.slice(body.byteOffset, body.byteOffset + body.length),
    text: async () => body.toString()}, extra);
  const file = (name) => fs.readFileSync(path.join(DIR, name));
  const r = opts && opts.headers && opts.headers.Range;
  const part = (buf) => {
    if (!r) return buf;
    const [a, b] = r.replace('bytes=', '').split('-').map(Number);
    return buf.subarray(a, b + 1);
  };
  if (url.startsWith('http://cdn.test/')) {
    hub.cdn++;
    if (hub.expired && url.endsWith('sig=1')) return Promise.resolve(res(Buffer.alloc(0), 403));
    return Promise.resolve(res(part(file(url.slice(16).split('?')[0])), r ? 206 : 200));
  }
  const name = url.replace('http://hub.test/resolve/main/', '');
  hub.resolves[name] = (hub.resolves[name] || 0) + 1;
  return Promise.resolve(res(part(file(name)), r ? 206 : 200,
    {redirected: true, url: 'http://cdn.test/' + name + '?sig=' + hub.resolves[name]}));
}
"""


def test_redirect_target_is_reused_and_re_resolved_when_expired(fixture):
    # each resolve counts against the host's rate limit, CDN reads do not
    directory, ref = fixture
    s = ref["searches"][0]  # nprobe 1: each query reads new lists, so later ranges reuse the URL
    script = (
        REDIRECTING
        + f"""(async () => {{
      const q = {json.dumps(ref["queries"])}, k = {ref["k"]}, nprobe = {s["nprobe"]};
      const idx = await IDX.open('http://hub.test/resolve/main/', {{fetch: hubFetch}});
      const ids = [];
      const run = async (v) =>
        ids.push((await idx.search(Float32Array.from(v), {{k, nprobe}})).map(h => h.id));
      for (const v of q.slice(0, 4)) await run(v);
      const before = Object.assign({{}}, hub.resolves), cdn = hub.cdn;
      hub.expired = true;
      idx.lists = {{}};  // force fresh range reads after expiry
      for (const v of q.slice(4)) await run(v);
      out({{ids, before, after: hub.resolves, cdn}});
    }})()"""
    )
    got = node(script, directory)
    for hits, expected in zip(got["ids"], s["ids"], strict=True):
        assert hits == [i for i in expected if i != -1]
    data = [n for n in got["before"] if ".ids." in n or ".codes." in n or ".refine." in n]
    assert data and all(got["before"][n] == 1 for n in data), got["before"]
    assert got["cdn"] > 0, "later ranges must go to the CDN URL"
    # after expiry each data file is resolved exactly once more, not once per range
    assert all(got["after"][n] == 2 for n in data), got["after"]


def test_concurrent_first_reads_resolve_each_file_once(fixture):
    # nprobe 4 reads ranges of each file in parallel on the first search; only one may hit the hub
    directory, ref = fixture
    q = ref["queries"][0]
    script = (
        REDIRECTING
        + f"""(async () => {{
      const idx = await IDX.open('http://hub.test/resolve/main/', {{fetch: hubFetch}});
      await idx.search(Float32Array.from({json.dumps(q)}), {{k: 10, nprobe: 4}});
      out({{resolves: hub.resolves, cdn: hub.cdn}});
    }})()"""
    )
    got = node(script, directory)
    data = [n for n in got["resolves"] if ".ids." in n or ".codes." in n or ".refine." in n]
    assert data and all(got["resolves"][n] == 1 for n in data), got["resolves"]
    assert got["cdn"] > 0


def test_small_parts_load_whole_once(fixture):
    directory, ref = fixture
    s = ref["searches"][-1]
    script = f"""(async () => {{
      const q = {json.dumps(ref["queries"])}, k = {ref["k"]}, nprobe = {s["nprobe"]};
      const idx = await IDX.open('http://data.test/atlas/', {{fetch: fakeFetch, whole: 1 << 30}});
      const ids = [];
      for (const v of q)
        ids.push((await idx.search(Float32Array.from(v), {{k, nprobe}})).map(h => h.id));
      const data = requests.filter(r => /[.](ids|codes|refine)[.]/.test(r.name));
      out({{ids, data}});
    }})()"""
    got = node(script, directory)
    mf = json.loads((directory / "manifest.json").read_text())
    for hits, expected in zip(got["ids"], s["ids"], strict=True):
        assert hits == [i for i in expected if i != -1]
    names = [r["name"] for r in got["data"]]
    assert sorted(names) == sorted(
        f"{p['name']}.{e}"
        for p in mf["parts"]
        if p["count"]
        for e in ("ids.u32", "codes.u8", "refine.u8")
    )
    assert all("start" not in r for r in got["data"])


def test_neighbors_match_python_reference(fixture):
    directory, ref = fixture
    script = f"""(async () => {{
      const idx = await IDX.open('http://data.test/atlas/', {{fetch: fakeFetch}});
      const res = [];
      for (const id of {json.dumps([r["id"] for r in ref["lookups"]])}) {{
        requests.length = 0;
        const got = await idx.neighbors(id);
        res.push({{got, bytes: requests.reduce((a, r) => a + r.bytes, 0)}});
      }}
      out(res);
    }})()"""
    got = node(script, directory)
    size = 4 + 6 * 12
    for g, expected in zip(got, ref["lookups"], strict=True):
        if expected["neighbors"] is None:
            assert g["got"] is None
            continue
        ids, cos = expected["neighbors"]
        assert [n["id"] for n in g["got"]] == ids
        np.testing.assert_allclose([n["score"] for n in g["got"]], cos, atol=1e-6)
        assert g["bytes"] <= 256 * size + 4 * 16, "one block (plus the directory once)"


def test_neighbors_newest_set_wins(fixture, tmp_path):
    # a daily delta set overrides the base set for ids it holds, as lookup_neighbors does
    directory = tmp_path / "atlas"
    shutil.copytree(fixture[0], directory)
    base_id = fixture[1]["lookups"][0]["id"]
    new_id = 2**32 - 5
    write_neighbor_records(
        directory, "delta", [base_id, new_id], np.full((2, 12), 7), np.full((2, 12), 0.5), 2
    )
    ids = [base_id, new_id, fixture[1]["lookups"][1]["id"]]
    got = node(
        f"""(async () => {{
      const idx = await IDX.open('http://data.test/atlas/', {{fetch: fakeFetch}});
      const res = [];
      for (const id of {json.dumps(ids)}) res.push(await idx.neighbors(id));
      out(res);
    }})()""",
        directory,
    )
    for g, obs in zip(got, ids, strict=True):
        found = lookup_neighbors(directory, obs)
        assert (g is None) == (found is None)
        if found is not None:
            assert [n["id"] for n in g] == found[0].tolist()
    assert got[0][0]["id"] == 7 and got[1][0]["id"] == 7


def test_pure_functions():
    got = node("""(() => {
      const bits = [0, 1, 0x3ff, 0x400, 0x3c00, 0x7bff, 0x7c00, 0xfc00, 0x7e00,
        0x8000, 0xc000, 0x0001];
      const f16 = bits.map(b => String(IDX.f16ToF32(b)));
      const tk = IDX.topk([1, 3, 3, 2, 3], [10, 11, 12, 13, 14], 3);
      const co = IDX.coalesce([[10, 20], [0, 5], [5, 8], [20, 30], [40, 40], [50, 60]], 0);
      const pq = new Float32Array(2 * 256 * 2).fill(1);
      const lut = IDX.buildLut(Float32Array.from([1, 2, 3, 4]), pq, 2);
      const codes = Uint8Array.from([0, 1, 255, 0]), s = new Float32Array(2);
      IDX.adc(0.5, lut, codes, 2, s, 0);
      out({f16, tk, co, lut: [lut[0], lut[256]], s: Array.from(s)});
    })()""")
    expect = np.array(
        [0, 1, 0x3FF, 0x400, 0x3C00, 0x7BFF, 0x7C00, 0xFC00, 0x7E00, 0x8000, 0xC000, 1]
    )
    for text, want in zip(got["f16"], expect.astype("<u2").view("<f2").astype(float), strict=True):
        have = float({"Infinity": "inf", "-Infinity": "-inf"}.get(text, text))
        assert (math.isnan(want) and math.isnan(have)) or have == want
    assert got["tk"] == [{"id": 11, "score": 3}, {"id": 12, "score": 3}, {"id": 14, "score": 3}]
    assert got["co"] == [[0, 8], [10, 30], [50, 60]]
    assert got["lut"] == [3, 7] and got["s"] == [10.5, 10.5]


def test_subjects_split_on_connectives_and_fuse_takes_the_min():
    got = node("""(() => {
      const S = META.subjects, h = (id, score) => ({id, score});
      out({
        split: [S('a bird eating a frog'), S('a photo of a hummingbird feeding at a flower'),
          S('colourful mushrooms on moss'), S('a bird'), S('a bird in flight'),
          S('a slug on Amanita muscaria.'), S('a bird with a red head'), S('black and white'),
          S('on'), S('  ')],
        fused: META.fuse([[h(1, 0.9), h(2, 0.8), h(3, 0.5)], [h(2, 0.7), h(4, 0.6), h(1, 0.4)]], 4),
        tie: META.fuse([[h(7, 0.9), h(8, 0.6), h(9, 0.5)], [h(5, 0.3)]], 3),
        empty: META.fuse([[h(1, 0.9)], []], 5),
      });
    })()""")
    assert got["split"] == [
        ["a bird", "a frog"],
        ["a hummingbird", "a flower"],
        ["colourful mushrooms", "moss"],
        ["a bird"],
        ["a bird in flight"],
        ["a slug", "Amanita muscaria"],
        ["a bird with a red head"],
        ["black and white"],
        ["on"],
        [""],
    ]
    # 2 is in both lists (min 0.7); 1 scores 0.4 in the second; 4 is absent from the first, so
    # it takes that floor, 0.5; 3 takes the second floor, 0.4, ties with 1, lower id first
    assert got["fused"] == [
        {"id": 2, "score": 0.7},
        {"id": 4, "score": 0.5},
        {"id": 1, "score": 0.4},
        {"id": 3, "score": 0.4},
    ]
    # every id fuses to 0.3 (the second list's floor, or 5's own score), so the whole query's
    # order decides: 7 (0.9), 8 (0.6), then 5 and 9 share the first list's floor 0.5, lower id first
    assert got["tie"] == [
        {"id": 7, "score": 0.3},
        {"id": 8, "score": 0.3},
        {"id": 5, "score": 0.3},
    ]
    assert got["empty"] == [{"id": 1, "score": -1}]


def test_meta_parsing_and_filtering():
    got = node("""(() => {
      const P = META.parseInput, H = META.parseHash;
      const obs = (id, grade, anc) => ({id, quality_grade: grade, observed_on: '2026-01-01',
        place_guess: 'BC', photos: [{url: 'https://x/photos/1/square.jpg'}],
        taxon: anc && {name: 'T' + id, ancestor_ids: anc}});
      const cache = new Map([[1, obs(1, 'needs_id', [1, 47170])], [2, obs(2, 'research', [2])],
        [3, obs(3, 'needs_id', [3, 54743])], [5, obs(5, 'needs_id', null)], [4, null]]);
      const hits = [1, 2, 3, 4, 5, 6].map(id => ({id, score: 0.5}));
      const b = (f) => META.build(hits, cache, f);
      out({
        parse: [P('  4294967295 '), P('https://www.inaturalist.org/observations/123?x=1'), P('0'),
          P('a bird eating a frog'), P('4294967296'), P('  '), P('#77')],
        hash: [H('#id=5'), H('#q=a+bird%20eating'), H('#id=x&q=y'), H(''),
          META.toHash({kind: 'text', text: 'a b&c'}),
          META.toHash({kind: 'id', id: 9}),
          H('#q=moss&keep=47126:Plantae&keep=1&drop=47170:Fungi&drop=0:x&drop=y'),
          META.toHash({kind: 'text', text: 'moss', include: [{id: 47126, name: 'Plantae'}],
            exclude: [{id: 3, name: 'Aves & co'}]})],
        small: META.smallPhoto('https://x/photos/1/square.jpg'),
        all: (({cards, ...r}) => [cards.map(c => c.id), c0(cards), r])(b()),
        inc: b({include: [47170]}).cards.map(c => c.id),
        exc: b({exclude: [47170]}).cards.map(c => c.id),
        both: b({include: [47170, 54743], exclude: [54743]}).cards.map(c => c.id),
      });
      function c0(cards) { return cards[0].photo; }
    })()""")
    assert got["parse"] == [
        {"kind": "id", "id": 4294967295},
        {"kind": "id", "id": 123},
        {"kind": "text", "text": "0"},
        {"kind": "text", "text": "a bird eating a frog"},
        {"kind": "text", "text": "4294967296"},
        None,
        {"kind": "id", "id": 77},
    ]
    none = {"include": [], "exclude": []}
    assert got["hash"] == [
        {"kind": "id", "id": 5, **none},
        {"kind": "text", "text": "a bird eating", **none},
        {"kind": "text", "text": "y", **none},
        None,
        "#q=a+b%26c",
        "#id=9",
        # a taxon without a name gets a placeholder; id 0 and a non-numeric entry are dropped
        {
            "kind": "text",
            "text": "moss",
            "include": [{"id": 47126, "name": "Plantae"}, {"id": 1, "name": "taxon 1"}],
            "exclude": [{"id": 47170, "name": "Fungi"}],
        },
        "#q=moss&keep=47126:Plantae&drop=3:Aves+%26+co",
    ]
    assert got["small"] == "https://x/photos/1/small.jpg"
    ids, photo, rest = got["all"]
    assert ids == [1, 3, 5] and photo.endswith("/small.jpg")
    assert rest == {"notNeedsId": 1, "missing": 2, "filtered": 0}
    assert got["inc"] == [1] and got["exc"] == [3, 5] and got["both"] == [1]


def test_text_encoder_wraps_tokens_and_normalizes():
    got = node("""(async () => {
      const seen = {};
      const ort = {Tensor: class {
        constructor(t, d, s) { this.type = t; this.data = d; this.dims = s; }
      }};
      const session = {run: async (feeds) => {
        const t = feeds.tok; seen.type = t.type; seen.dims = t.dims; seen.big = typeof t.data[0];
        seen.head = Array.from(t.data.slice(0, 3), String);
        return {emb: {data: new Float32Array([3, 0, 4, 0])}};
      }};
      const tokenizer = {tokenize: (s) => {
        seen.text = s;
        return [49406, 5, 49407, ...Array(74).fill(0)];
      }};
      const enc = ENC.make(ort, session, tokenizer, {input_name: 'tok', output_name: 'emb'});
      let err = null;
      try { await ENC.load({}, 'http://data.test/atlas/', {}); } catch (e) { err = e.message; }
      const v = Array.from(await enc.encode('hi'));
      out({v, seen, mb: ENC.megabytes({bytes: 508673577}), err});
    })()""")
    assert got["v"] == pytest.approx([0.6, 0, 0.8, 0])
    assert got["seen"] == {
        "type": "int64",
        "dims": [1, 77],
        "big": "bigint",
        "head": ["49406", "5", "49407"],
        "text": "hi",
    }
    assert got["mb"] == 509 and "no text search model" in got["err"]


def test_text_encoder_load_finds_page_globals():
    # the real page passes no tokenizer, so load must read ClipTokenizer from the page's globals
    got = node("""(async () => {
      globalThis.ClipTokenizer = {create: (v) => ({tokenize: () => [49406, 49407], vocab: v})};
      const ort = {Tensor: class { constructor(t, d, s) { this.data = d; } },
        InferenceSession: {create: async () => ({run: async () => ({embedding: {data: [0, 2]}})})}};
      const fetch = async () => new Response('merges');
      const manifest = {text_encoder: {onnx: 'm.onnx', vocab: 'v.txt'}};
      const enc = await ENC.load(manifest, 'http://data.test/atlas/', {ort, fetch});
      out(Array.from(await enc.encode('moss')));
    })()""")
    assert got == [0, 1]


def test_taxon_names_match_exactly_and_ambiguous_common_names_are_skipped():
    got = node(r"""(() => {
      const rows = IDX.nameRows(['Acer\tMaple', 'Acer rubrum\tRed maple', 'Quercus alba\tOak',
        'Quercus rubra\tOak', 'Poa\t', ''].join('\n'));
      const look = (t) => rows.has(IDX.normName(t)) ? rows.get(IDX.normName(t)) : null;
      out(['acer', '  ACER ', 'A photo of  Acer   rubrum', 'maple', 'oak', 'quercus alba', 'poa',
        'a bird', ''].map(look));
    })()""")
    assert got == [0, 0, 1, 0, None, 2, 4, None, None]


def test_a_misspelled_scientific_name_reads_as_the_nearest_listed_one():
    got = node(r"""(() => {
      const rows = IDX.nameRows(['Salix prolixa\tMackenzie willow', 'Rana aurora\tBlack scale',
        'Poa alba\t', 'Poa alta\t', 'Bombus\tBumble bees'].join('\n'));
      out([NEAR.edits('strapa', 'satrapa', 2), NEAR.edits('abc', 'xyz', 1),
        NEAR.nearName(undefined, 'rana x'),
        // one edit, a swap, two edits, three edits, another first letter,
        // too short, a tie, one word, a common name, nothing
        ...['salix prolixaa', 'salix prolxia', 'salix proxila', 'salix praxila', 'talix prolixa',
          'poa a', 'poa alka', 'bombis', 'black snake', ''].map((t) => NEAR.nearName(rows, t))]);
    })()""")
    willow = "salix prolixa"
    assert got == [1, 2, None, willow, willow, willow, None, None, None, None, None, None, None]


def test_a_shortened_genus_reads_as_the_only_listed_species_it_fits():
    got = node(r"""(() => {
      const rows = IDX.nameRows(['Rana aurora\tRana draytonii', 'Poa alba\t', 'Pinus alba\t',
        'Rosa\t', 'Salix lucida lasiandra\t'].join('\n'));
      // spaced or not; then two that fit, a common name, no such species, a genus, a subspecies
      out(['R. aurora', 'R.aurora', 'P. alba', 'R. draytonii', 'T. aurora', 'R. rosa',
        'S. lasiandra'].map((t) => NEAR.nearName(rows, IDX.normName(t))));
    })()""")
    assert got == ["rana aurora", "rana aurora", None, None, None, None, None]


@pytest.mark.parametrize("missing", [False, True])
def test_a_renamed_species_uses_its_own_vector_by_any_of_its_names(tmp_path, missing):
    import gzip

    np.array([[1, 0], [0, 1]], "<f2").tofile(tmp_path / "v.f16")
    (tmp_path / "n.tsv.gz").write_bytes(gzip.compress(b"Neogale vison\tAmerican Mink\nPoa\t\n"))
    np.array([[3, 4]], "<f2").tofile(tmp_path / "rv.f16")
    if not missing:
        (tmp_path / "r.tsv.gz").write_bytes(
            gzip.compress(b"Neogale vison\tNeovison vison\tAmerican Mink\n")
        )
    manifest = {
        "version": 2,
        "taxa": {"names": "n.tsv.gz", "vectors": "v.f16", "count": 2, "dims": 2},
        "renames": {"names": "r.tsv.gz", "vectors": "rv.f16", "count": 1, "dims": 2},
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    got = node(
        """(async () => {
      const idx = await IDX.open('http://data.test/atlas/', {fetch: fakeFetch}), r = [];
      for (const t of ['neogale vison', 'Neovison vison', 'american minks', 'poa', 'zzz']) {
        const v = await idx.taxonVector(t); r.push(v && Array.from(v));
      }
      out(r);
    })()""",
        tmp_path,
    )
    if missing:  # the table did not load: the current name still answers
        assert got == [[1, 0], None, [1, 0], [0, 1], None]
    else:
        mixed = pytest.approx([0.6, 0.8])
        assert got == [mixed, mixed, mixed, [0, 1], None]


@pytest.mark.parametrize("missing", [False, True])
def test_a_french_name_uses_the_vector_of_its_species(tmp_path, missing):
    import gzip

    from what_to_id.atlas_taxa import fold

    np.array([[1, 0], [0, 1]], "<f2").tofile(tmp_path / "v.f16")
    (tmp_path / "n.tsv.gz").write_bytes(gzip.compress(b"Rhododendron\tLabrador Tea\nPica\tPie\n"))
    if not missing:
        lines = b"Rhododendron\tthe du labrador\tpie\tthe\n"
        lines += b"Pica\tmerle d amerique\tpies bavardes\tmole\n"
        (tmp_path / "a.tsv.gz").write_bytes(gzip.compress(lines))
    manifest = {
        "version": 2,
        "taxa": {"names": "n.tsv.gz", "vectors": "v.f16", "count": 2, "dims": 2},
        "aliases": {"names": "a.tsv.gz", "count": 2},
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    typed = ["Thé du Labrador", "the du labrador", "Le merle d’Amérique", "merle d'amerique"]
    typed += [
        "pies-bavardes",
        "un nid de pie",
        "pie",
        "a nest",
        "",
        "Mole",
        "mole.",
        "mole$ 2",
        "the\u0301",
    ]
    got = node(
        """(async () => {
      const idx = await IDX.open('http://data.test/atlas/', {fetch: fakeFetch}), r = [];
      for (const t of TYPED) { const v = await idx.taxonVector(t); r.push(v && Array.from(v)); }
      out([r, TYPED.map(IDX.fold), Array.from(await idx.taxonVector('Mole', true) || [])]);
    })()""".replace("TYPED", json.dumps(typed)),
        tmp_path,
    )
    tea, bird = [1, 0], [0, 1]
    french = [None] * 6 if missing else [tea, tea, bird, bird, bird, None]
    accent = None if missing else tea
    # an English name keeps its answer
    assert got[0] == [*french, bird, None, None, None, None, None, accent]
    assert got[1] == [fold(t) for t in typed]
    assert got[2] == ([] if missing else bird)  # a plain word is French on a French page only


def test_taxon_vector_reads_one_row_and_unit_normalises(tmp_path):
    dims = 4
    rows = np.array([[3, 0, 0, 4], [1, 1, 1, 1]], dtype="<f2")
    import gzip

    (tmp_path / "n.tsv.gz").write_bytes(gzip.compress(b"Acer\tMaple\nPoa\t\n"))
    rows.tofile(tmp_path / "v.f16")
    manifest = {
        "version": 2,
        "taxa": {"names": "n.tsv.gz", "vectors": "v.f16", "count": 2, "dims": dims},
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    got = node(
        """(async () => {
      const idx = await IDX.open('http://data.test/atlas/', {fetch: fakeFetch});
      const q = await idx.taxonVector('poa'), a = await idx.taxonVector('Maple');
      const plural = await idx.taxonVector('a photo of the maples');
      const one = await idx.taxonVector('an acer');
      out({q: Array.from(q), a: Array.from(a), none: await idx.taxonVector('zzz'),
        plural: Array.from(plural), one: Array.from(one),
        norm: IDX.normName('  A Photo of   the Acer'),
        reqs: requests.filter(r => r.name === 'v.f16')});
    })()""",
        tmp_path,
    )
    assert got["q"] == [0.5] * 4 and got["a"] == pytest.approx([0.6, 0, 0, 0.8])
    assert got["plural"] == got["a"] and got["one"] == got["a"] and got["norm"] == "acer"
    assert got["none"] is None
    assert got["reqs"] == [
        {"name": "v.f16", "bytes": 8, "start": 8},
        {"name": "v.f16", "bytes": 8, "start": 0},
        {"name": "v.f16", "bytes": 8, "start": 0},
        {"name": "v.f16", "bytes": 8, "start": 0},
    ]


def test_refine_reads_only_shortlisted_rows_with_bounded_concurrency(fixture):
    directory, ref = fixture
    rb = 1024 * 3 // 8
    script = f"""(async () => {{
      let live = 0, peak = 0;
      const slow = async (url, opts) => {{
        live++; peak = Math.max(peak, live);
        await new Promise(r => setTimeout(r, 5));
        const res = await fakeFetch(url, opts); live--; return res;
      }};
      const q = Float32Array.from({json.dumps(ref["queries"][0])});
      const idx = await IDX.open('http://data.test/atlas/',
        {{fetch: slow, concurrency: 4, refineGap: 0}});
      await idx.search(q, {{k: 10, nprobe: 4}});
      peak = 0; requests.length = 0;
      await idx.search(q, {{k: 10, nprobe: 4}});
      out({{peak, refine: requests.filter(r => r.name.includes('.refine.'))}});
    }})()"""
    got = node(script, directory)
    assert got["refine"], "refine codes must be read"
    assert 1 < got["peak"] <= 4
    # nprobe 16 reaches every row, so the shortlist is exactly 500 rows and nothing else is read
    assert sum(r["bytes"] for r in got["refine"]) == 500 * rb
    assert all(r["bytes"] % rb == 0 for r in got["refine"])


def test_refine_gap_merges_nearby_rows_without_changing_hits(fixture):
    directory, ref = fixture
    rb = 1024 * 3 // 8
    script = f"""(async () => {{
      const q = Float32Array.from({json.dumps(ref["queries"][0])}), res = {{}};
      for (const [name, gap] of [['exact', 0], ['merged', undefined], ['mid', 4 * {rb}]]) {{
        const idx = await IDX.open('http://data.test/atlas/', {{fetch: fakeFetch, refineGap: gap}});
        await idx.search(q, {{k: 10, nprobe: 1}});
        requests.length = 0;
        const hits = await idx.search(q, {{k: 10, nprobe: 4}});
        const refine = requests.filter(r => r.name.includes('.refine.'));
        res[name] = {{n: refine.length, bytes: refine.reduce((a, r) => a + r.bytes, 0), hits}};
      }}
      out(res);
    }})()"""
    got = node(script, directory)
    exact, mid, merged = got["exact"], got["mid"], got["merged"]
    assert exact["n"] > 3, "the fixture must scatter the shortlist over several rows"
    assert merged["n"] < exact["n"] and mid["n"] < exact["n"]
    assert exact["bytes"] == 500 * rb <= merged["bytes"]  # merging reads the gaps too
    assert merged["hits"] == exact["hits"] == mid["hits"]


def test_shortlist_zero_and_stage1_callback_match_python(fixture):
    from what_to_id import atlas_index

    directory, ref = fixture
    queries = np.asarray(ref["queries"], dtype=np.float32)
    want, _ = atlas_index.search(directory, queries, ref["k"], 4, shortlist=0)
    script = f"""(async () => {{
      const idx = await IDX.open('http://data.test/atlas/', {{fetch: fakeFetch}});
      const plain = [], staged = [], final = [];
      for (const v of {json.dumps(ref["queries"])}) {{
        const q = Float32Array.from(v);
        const k = {ref["k"]}, nprobe = 4;
        plain.push((await idx.search(q, {{k, nprobe, shortlist: 0}})).map(h => h.id));
        let first = null;
        requests.length = 0;
        const hits = await idx.search(q, {{k, nprobe, onStage1: h => {{
          first = h.map(x => x.id); }}}});
        staged.push(first); final.push(hits.map(h => h.id));
      }}
      out({{plain, staged, final}});
    }})()"""
    got = node(script, directory)
    for ids, expected in zip(got["plain"], want.tolist(), strict=True):
        assert ids == [i for i in expected if i != -1]
    assert got["staged"] == got["plain"]
    default = [s for s in ref["searches"] if s["nprobe"] == 4][0]["ids"]
    for ids, expected in zip(got["final"], default, strict=True):
        assert ids == [i for i in expected if i != -1]


def test_plain_swaps_field_terms_for_their_gloss_and_leaves_other_text_alone():
    got = node("""(() => { const P = META.plain; out([P('frogs in Amplexus'), P('oak galls'),
      P('a bird'), P('gall'), P('a moulting duck'), P('mycelium under bark'), P('')]); })()""")
    assert got == [
        "frogs in mating with the male clasping the female's back",
        "oak a swelling growth caused by an insect or mite",
        "a bird",
        "a swelling growth caused by an insect or mite",
        "a shedding old feathers or skin, patchy and scruffy duck",
        "white thread-like fungal growth under bark",
        "",
    ]


def test_a_place_in_codes_reads_as_a_name_on_the_page_and_in_the_prebuilt_cards():
    places = {
        "Mount Robson, CA-BC-FF, CA-BC, CA": "Mount Robson, BC, CA",
        "Peace River, CA-BC, CA": "Peace River, BC, CA",
        "Baffin, CA-NU": "Baffin, NU",
        "L&#039;Anse, QC, Canada": "L'Anse, QC, Canada",
        "San Diego, US-CA, US": "San Diego, US-CA, US",
        "Prophet River": "Prophet River",
        "": "",
    }
    assert node(f"out({json.dumps(list(places))}.map(META.place));") == list(places.values())
    assert [page_identify._place(p) for p in places] == list(places.values())


def test_a_species_is_offered_to_leave_out_from_ten_cards_and_a_quarter():
    got = node("""
      const card = (taxon, rank, ancestors) => ({taxon, rank, name: 't' + taxon, ancestors});
      const many = (n, ...c) => Array.from({length: n}, () => card(...c));
      const of = (...groups) => META.mostNamed([].concat(...groups));
      const sp = [5, 'species', [1, 5]], sub = [6, 'subspecies', [1, 5, 6]];
      const rest = [1, 'genus', [1]];
      out([of(many(9, ...sp)), of(many(10, ...sp), many(30, ...rest)),
        of(many(10, ...sp), many(31, ...rest)), of(many(1, ...sp), many(9, ...sub)),
        of(many(40, ...rest)), of([]), of(many(10, undefined, '', []))]);""")
    ten = {"id": 5, "name": "t5", "n": 10}
    assert got == [None, ten, None, ten, None, None, None]
