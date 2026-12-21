"""The Prioritize comparator reduces exactly to the orders Identify had (sort=conf, sort=gaps and
the default blend of band and gap tier), and with every prioritizer off it orders by id."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).parents[1] / "src/what_to_id/identify_assets/identify_gaps.js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

SCRIPT = """
const n = 400;
let a = 12345;
const rnd = () => (a = (a * 1664525 + 1013904223) % 4294967296) / 4294967296;
const rank = [...Array(n).keys()].sort(() => rnd() - 0.5);  // a rank per record, 0 best
const tier = rank.map(() => Math.floor(rnd() * 3));
const key = rank.map(() => Math.floor(rnd() * 2));  // two groups of the level's order
const id = rank.map(() => Math.floor(rnd() * 4e9));
const band = r => {
  const p = (r + 1) / n;
  return p <= 0.01 ? 0 : p <= 0.05 ? 1 : p <= 0.25 ? 2 : 3;
};
const idx = [...Array(n).keys()];
// the orders before Prioritize, best last (identify_app.js on main)
const old = {
  conf: (x, y) => key[x] - key[y] || rank[y] - rank[x],
  gaps: (x, y) => key[x] - key[y] || (tier[x] - tier[y]) || rank[y] - rank[x],
  both: (x, y) => {
    const pr = i => band(rank[i]) - tier[i];
    return key[x] - key[y] || pr(y) - pr(x) || band(rank[y]) - band(rank[x]) || rank[y] - rank[x];
  },
};
const mk = (wc, wg) => IdentifyGaps.compare({
  key, id, base: 'new', seed: 1,
  score: Float64Array.from(idx, i => wc * (3 - band(rank[i])) + wg * tier[i]),
  fine: Float64Array.from(idx, i => -rank[i]),
});
const sorted = c => idx.slice().sort(c);
const same = (c, d) => JSON.stringify(sorted(c)) === JSON.stringify(sorted(d));
const off = base => IdentifyGaps.compare(
  {key, id, base, seed: 1, score: new Float64Array(n), fine: null});
const asc = sorted(off('new')).map(i => [key[i], id[i]]);
const desc = sorted(off('old')).map(i => [key[i], id[i]]);
const ok = (v, up) => v.every((p, j) => !j || p[0] > v[j - 1][0] ||
  p[0] === v[j - 1][0] && (up ? p[1] >= v[j - 1][1] : p[1] <= v[j - 1][1]));
console.log(JSON.stringify({
  conf: same(mk(1, 0), old.conf), gaps: same(mk(0, 1), old.gaps), both: same(mk(1, 1), old.both),
  newest: ok(asc, true), oldest: ok(desc, false),
  heavier: sorted(mk(3, 1)).join() !== sorted(mk(1, 1)).join(),
}));
"""


def test_the_weighted_blend_reduces_to_the_old_orders_and_all_off_is_by_id():
    script = SRC.read_text() + SCRIPT
    out = subprocess.run([NODE], input=script, capture_output=True, text=True, check=True).stdout
    got = json.loads(out)
    assert got == dict.fromkeys(got, True), got


RSORT = """
let a = 99;
const rnd = () => (a = (a * 1664525 + 1013904223) % 4294967296) / 4294967296;
const n = 5000;
const pick = k => Math.floor(rnd() * k);
const mkArr = (T, f) => T.from({length: n}, f);
const scores = {ties: () => pick(3) / 4, spread: () => rnd() * 1.7, flat: () => 0};
const ok = {};
for (const base of ['new', 'old', 'rand', 'var']) {
  for (const fine of [false, true]) {
    for (const [name, sc] of Object.entries(scores)) {
      // few distinct keys, scores and ids (ids repeat so ties reach the last field), ids past 2^31
      const o = {
        key: mkArr(Uint16Array, () => pick(4) + 8), id: mkArr(Uint32Array, () => 3e9 + pick(400)),
        score: mkArr(Float64Array, sc), base, seed: 7,
        varied: mkArr(Uint16Array, () => pick(3) ? pick(60) : 65535),  // ranks repeat
        fine: fine ? mkArr(Float64Array, () => -pick(70000)) : null,
      };
      for (const pre of [false, true]) {
        // repeats in any order (ties keep it), or as build fills it: by key, then by id
        const ord = pre ? Int32Array.from({length: n}, (_, i) => i).sort(
          (x, y) => o.key[x] - o.key[y] || o.id[x] - o.id[y]) : mkArr(Int32Array, () => pick(n));
        const want = Int32Array.from(ord).sort(IdentifyGaps.compare(o));
        IdentifyGaps.rsort(ord, o);
        ok[[base, fine, name, pre].join()] = want.join() === ord.join();
      }
    }
  }
}
const e = new Int32Array(0);
const z = {key: new Uint16Array(1), id: new Uint32Array(1), score: new Float64Array(1)};
IdentifyGaps.rsort(e, {...z, fine: null, base: 'new', seed: 0});
ok.empty = e.length === 0;
console.log(JSON.stringify(ok));
"""


def test_the_radix_sort_gives_the_comparator_order_ties_included():
    script = SRC.read_text() + RSORT
    out = subprocess.run([NODE], input=script, capture_output=True, text=True, check=True).stdout
    got = json.loads(out)
    assert len(got) == 49 and got == dict.fromkeys(got, True), got


MIX = """
const n = 1000, id = Uint32Array.from({length: n}, (_, i) => (i * 2654435761) >>> 0);
const key = Uint16Array.from({length: n}, (_, i) => i < 600 ? 7 : 3);  // 600 cards lead
const rows = () => [...Array(n).keys()];
const draw = seed => { const r = rows(); return [IdentifyGaps.mix(r, key, id, seed), r]; };
const [b, a] = draw(11), c = draw(11)[1], seeds = [...Array(30).keys()].map(s => draw(s + 1)[1]);
let share = 0, pairs = 0;
for (let i = 0; i < seeds.length; i++) for (let j = i + 1; j < seeds.length; j++, pairs++)
  share += seeds[i].slice(0, 12).filter(x => seeds[j].slice(0, 12).includes(x)).length;
const small = [...Array(47).keys()];
console.log(JSON.stringify({
  b, same: a.join() === c.join(), moved: a.slice(0, b).join() !== rows().slice(0, b).join(),
  band: a.slice(0, b).sort((x, y) => x - y).join() === rows().slice(0, b).join(),
  rest: a.slice(b).join() === rows().slice(b).join(), share: share / pairs,
  group: IdentifyGaps.mix(rows().slice(560), key, id, 5),  // 40 cards lead, then another group
  small: IdentifyGaps.mix(small, key, id, 5), kept: small.join() === [...Array(47).keys()].join(),
  empty: IdentifyGaps.mix([], key, id, 5),
}));
"""


def test_mix_reorders_only_the_top_band_of_the_leading_group_by_the_visitors_seed():
    out = subprocess.run(
        [NODE], input=SRC.read_text() + MIX, capture_output=True, text=True, check=True
    ).stdout
    got = json.loads(out)
    share = got.pop("share")
    assert got == {
        "b": 120,  # a quarter of the group, 120 at most
        "same": True,
        "moved": True,
        "band": True,
        "rest": True,
        "group": 0,  # a quarter of 40 cards would not fill a screen
        "small": 0,
        "kept": True,
        "empty": 0,
    }
    assert share < 2  # two visitors' first 12 cards: 1.2 in common on average, not all 12


LIST = Path(__file__).parents[1] / "src/what_to_id/identify_assets/identify_list.js"

SPREAD = """
// the spread before the table version
function oldSpread(rows,L){
  var cells=new Map(),out=[],k,j;
  rows.forEach(function(r){
    k=Math.floor(L[2*r]/6)*64+Math.floor(L[2*r+1]/6);
    var c=cells.get(k);if(!c)cells.set(k,c=[]);c.push(r);
  });
  cells=Array.from(cells.values());
  for(j=0;out.length<rows.length;j++)cells.forEach(function(c){if(j<c.length)out.push(c[j]);});
  return out;
}
let a = 987654321;
const rnd = () => (a = (a * 1664525 + 1013904223) % 4294967296) / 4294967296;
const n = 5000;
const L = new Float32Array(2 * n);
for (let i = 0; i < n; i++) {  // a big cell, a few mid ones, the rest spread out, west of 0 too
  const u = rnd();
  L[2 * i] = u < 0.5 ? -125 + rnd() * 5 : u < 0.8 ? -120 + rnd() * 30 : -170 + rnd() * 340;
  L[2 * i + 1] = u < 0.5 ? 49 + rnd() * 4 : u < 0.8 ? 45 + rnd() * 20 : -80 + rnd() * 160;
}
const nan = Float32Array.from(L);
for (let i = 0; i < n; i += 7) {
  const q = (i / 7) % 3;
  if (q !== 1) nan[2 * i] = NaN;
  if (q !== 0) nan[2 * i + 1] = NaN;
}
const all = Array.from({length: n}, (_, i) => i);
const subset = all.filter(i => i % 3 !== 1).sort(() => rnd() - 0.5);
const far = Float32Array.from([1e9, 0, -1e9, 5, Infinity, 1, 30, 30, -Infinity, 2]);
const same = (rows, pos) => {
  const want = oldSpread(rows, pos), got = IdentifyList.spread(rows, pos);
  return Array.isArray(got) && got.length === want.length && want.every((v, i) => v === got[i]);
};
console.log(JSON.stringify({
  empty: IdentifyList.spread([], L).length === 0 && Array.isArray(IdentifyList.spread([], L)),
  emptyTyped: IdentifyList.spread(new Int32Array(0), L).length,
  one: same([3], L),
  clustered: same(all, L),
  reversed: same(all.slice().reverse(), L),
  typed: same(Int32Array.from(all), L),
  subset: same(subset, L),
  subsetTyped: same(Int32Array.from(subset), L),
  nan: same(all, nan),
  nanSubset: same(subset, nan),
  allNan: same(all, new Float32Array(2 * n).fill(NaN)),
  huge: same([0, 1, 2, 3, 4], far),
  negative: same(all, Float32Array.from(L, v => -Math.abs(v))),
}));
"""


def test_spread_matches_the_map_version_in_every_order():
    script = "var location, history, localStorage;" + LIST.read_text() + SPREAD
    out = subprocess.run([NODE], input=script, capture_output=True, text=True, check=True).stdout
    got = json.loads(out)
    assert got.pop("emptyTyped") == 0
    assert all(got.values()), got
