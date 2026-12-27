"""Per-record Identify levels for every pool record, from identify.parquet (see `identify`).

    python -m what_to_id.pool_levels --out SITE_DIR (--data-url URL | --parquet FILE [--ranges DIR])

The site directory holds the built map (map.html, its pool shards and pool-taxa.bin). The atlas
manifest at ``--data-url`` names `identify.parquet` under ``"identify"``; ``--parquet`` reads a
local file instead. It writes three files, records in the order of META.shards, as
pool-lookalike.bin, a fourth with the runner-up species and a fifth when the range tables are
found, each under its content-hashed name in map.html's META.files (`site_files.publish`):

``pool-levels.bin``: gzip of one plane of n bytes. The low nibble is the level (0 none, 1 easy,
2 taxonomist, 3 narrow, 4 weird, 5 mislabel; `identify.LEVEL_NAMES`), the high nibble the
record's score quantized to 16 steps within its level, 15 for the record to show first (the
highest score, the lowest for weird and mislabel). A record missing from identify.parquet, or
whose label changed since it was scored, is level 0.

``pool-levels-rank.bin``: gzip of four byte planes (LE bytes 0 to 3) of m uint32, one per level-3
record in record order (m the count of level 3), its place in its level by score, 0 the highest
(shown first), so level 3 lists in strict score order.

``pool-levels-varied.bin``: gzip of two planes of n bytes (low byte, high byte) of uint16, per
record its place in the farthest-first order of its level and group (identify.parquet's
``varied``, 0 to show first), 65535 for none. Written only when identify.parquet has ``varied``.

``pool-levels-rare.bin``: gzip of one uint8 per record (identify.parquet's ``rare``): 254 for a
taxon with one verifiable BC record (any grade, ``bc_counts``) down to 0 at 1,000, 255 for none.
Written only when identify.parquet has ``rare``.

``pool-levels-pct.bin``: gzip of one uint8 per level-3 record in record order, its percentile
ceil(100 (r + 1) / m) for the rank r above (1 to 100), enough for level 3's Best x% count without
the rank file.

``pool-levels-looks.bin``: the look-alike species of the taxonomist, narrow and mislabel records,
apart so the levels load first. A uint32 LE length and that many bytes of JSON
``{"names": [...]}``, then two planes of n bytes (low byte, high byte) of indexes into
``names``, 65535 for none, one entry per record of level 2, 3 or 5 in record order (not n); all
gzipped.

``pool-levels-fit.bin``: gzip of one bit per level-3 record in record order (bit k in byte k>>3
at 1<<(k&7), ceil(m / 8) bytes, m the count of level 3), 1 when the suggested species' range holds
the record's cell: what `fits()` in identify_ranges.js answers once the looks file has loaded, so
level 3's default range filter counts without it. Written with the range file, from its tables.

``pool-levels-why.bin``: for narrow records, the runner-up species (identify.parquet's
``runner_up``, the second best in the clade) and ``score2``, the margin over it. A uint32 LE length
and that many bytes of JSON ``{"names": [...], "runners": [[index into names, ...] per name of the
looks file]}``, each suggestion's runners-up most frequent first, then two planes of n bytes: the
runner-up's place in its suggestion's list and the margin in steps of `WHY_STEP` (capped at 254),
255 none; all gzipped. Written only when identify.parquet has ``runner_up``.

``pool-levels-range.bin``: the range maps, from `level_ranges` output (range-notes.parquet,
level-ranges.parquet, level-range-cells.parquet): the manifest's identify entry names them under
``range_notes``, ``ranges`` and ``range_cells``, or ``--ranges DIR`` holds them. A uint32 LE length
and that many bytes of JSON ``{"grid": [[lon, lat, ...] per cell, integer thousandths of a degree],
"names": [...], "rng": [base64 bitset over the grid per name, bit i in byte i>>3 at 1<<(i&7), ""
for a known range off the grid], "notes": [...]}``, then two planes of n bytes: ``okm``, km from
the record to its label's range (`okm_code`: 0 inside, 255 unknown) and ``note``, an index into
``notes`` (255 none); all gzipped. A name not in ``names`` has no known range. Without the tables
the file is not written; the levels are.

``pool-levels-first.bin``: the first cards Identify draws while the pool shards load, the lists
`identify_app.js` builds for no filter (``""``) and for each one group (``"groups=Aves"``, as
MapFilter writes it), with no area, view or taxa and the range file's default (Clear matches leave
out records far outside). Gzipped JSON ``{"bbox": META.bbox, "taxa": [[latin, common, taxon id],
...], "looks": [...], "groups": [records per META.groups entry], "s": {state: {"total": [...],
"n": [...], "rows": [...], "best": n}}}``, per level 0..5: the records in it, the cards after the
per-species cut, and the first FIRST_ROWS cards as ``[id, taxa index (65535 none), looks index
(65535 none), how many more of its taxon the cut left out]``; level 3's are of ``best``, the
records its tab counts by default (the Best 5%, in the suggestion's range with the fit file), and
go on with what the card prints (`pool_first_narrow`): 0 in the Best 1% or 1, 1 possibly at risk or
0, then with a runner-up its looks index and margin in thousandths of cosine (255 none).
Identify draws the life-form row from ``groups``.
On the national site ``""`` also holds level 6, All needing ID (most of Canada's records have no
level), as the page lists it with no filter: the pool's total, and the first FIRST_ROWS records, a
record in turn from each 6 degree cell (`spread_first`), looks index 65535.
It holds ``""`` only, the cold default, so a first visit downloads little:
``pool-levels-first-more.bin`` holds the other states as ``{"taxa": [...], "looks": [...], "s":
{...}}`` (and ``"fr"``), its taxa and looks appended to the first file's, its indices counting on.
A pool that names provinces has one more such file per name (`pool_first_prov`).

``pool-rows.bin``, ``pool-places.bin``: the pool records that have a level and their coordinates, so
the page can filter without the shards (format in `pool_listed`).

``pool-taxa-fr.bin`` (``--fr``, the cache `taxonomy --fr` fills): gzipped JSON ``{taxon id: French
common name}`` for taxa whose French name differs from the English one (META.files.taxa_fr), and
the first file's ``"fr"`` holds the same for its taxa; Identify reads both in French only.

``pool-levels-dates.json``: with ``--data-url``,
``{"photos": "2026-10-15", "scored": "2026-10-27"}``, the photo download the embeddings came from
(the date in the identify entry's ``emb`` path, else in ``model.source``) and the day
identify.parquet was built; `page_identify` writes them into the About. Either may be null.
"""

from __future__ import annotations

import argparse
import base64
import gzip
import json
import re
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pandas as pd

from what_to_id import (
    page_identify,
    pool_first_narrow,
    pool_first_prov,
    pool_prov,
    pool_season,
    site_files,
    survey_gap,
)
from what_to_id.identify import MISLABEL, NARROW, NONE, TAXONOMIST, WEIRD
from what_to_id.map_points import _decode_shard
from what_to_id.page_identify import DATES_NAME, FIRST_NAME
from what_to_id.page_lookalike import _fetch, site_records
from what_to_id.pool_listed import PLACES_NAME, ROWS_NAME, pack_listed
from what_to_id.taxonomy import PLANT_GROUPS, fr_names, load_fr
from what_to_id.tree_page import map_meta

OUT_NAME = "pool-levels.bin"
LOOKS_NAME = "pool-levels-looks.bin"
WHY_NAME = "pool-levels-why.bin"
WHY_STEP = 0.005  # cosine; the page's margin words split at 0.01 and 0.04
STEPS = 16
NO_LOOK = 0xFFFF
RANGE_NAME = "pool-levels-range.bin"
RANK_NAME = "pool-levels-rank.bin"
VARIED_NAME = "pool-levels-varied.bin"
RARE_NAME = "pool-levels-rare.bin"
FIT_NAME = "pool-levels-fit.bin"
PCT_NAME = "pool-levels-pct.bin"
TAXA_FR_NAME = "pool-taxa-fr.bin"
NO_BYTE = 0xFF
NOTAX = 0xFFFF
FIRST_MORE_NAME = "pool-levels-first-more.bin"  # the first lists of each one group
FIRST_ROWS = 200  # one iNaturalist batch, IdentifyLinks.MAX_IDS
PER_SPECIES = 3  # identify_app.js
CONF_WEIGHT, GAP_WEIGHT = 40, 100  # DEFAULT in identify_gaps.js
FAR_CODE = 50  # identify_ranges.js OUT_KM: an okm_code of 50 and up is 50 km or more
# manifest key -> file name, as level_ranges writes them (not imported: it needs h3)
RANGE_FILES = {
    "range_notes": "range-notes.parquet",
    "ranges": "level-ranges.parquet",
    "range_cells": "level-range-cells.parquet",
}


def ranks(level: np.ndarray, score: np.ndarray) -> np.ndarray:
    """Per record its place among the records of its level, 0 to show first; 0 for no level."""
    out = np.zeros(len(level), np.int64)
    for lv in np.unique(level[level != NONE]):
        rows = np.flatnonzero(level == lv)
        s = np.nan_to_num(score[rows].astype(np.float64), nan=-np.inf)
        order = np.argsort(-s if lv in (WEIRD, TAXONOMIST, MISLABEL) else s, kind="stable")
        out[rows[order]] = np.arange(len(rows))[::-1]
    return out


def quantize(level: np.ndarray, score: np.ndarray) -> np.ndarray:
    """Per record 0..STEPS-1: its rank among the records of its level, STEPS-1 to show first."""
    n = np.bincount(level.astype(np.intp), minlength=1)[level.astype(np.intp)]
    q = (n - 1 - ranks(level, score)) * STEPS // np.maximum(n, 1)
    return np.where(level != NONE, q, 0).astype(np.uint8)


def pack_rank(level: np.ndarray, score: np.ndarray) -> bytes:
    """The gzipped rank file: each level-3 record's place in its level, as four byte planes."""
    plane = ranks(level, score)[level == NARROW].astype("<u4")
    return gzip.compress(plane.view(np.uint8).reshape(-1, 4).T.tobytes(), mtime=0)


def pack_varied(varied: np.ndarray) -> bytes:
    """The gzipped varied file: per record its place in the farthest-first order, 65535 for none."""
    v = np.where((varied >= 0) & (varied < NO_LOOK), varied, NO_LOOK).astype("<u2")
    return gzip.compress(v.view(np.uint8).reshape(-1, 2).T.tobytes(), mtime=0)


def pack_rare(rare: np.ndarray) -> bytes:
    """The gzipped rarity file: one byte per record."""
    return gzip.compress(rare.astype(np.uint8).tobytes(), mtime=0)


def pack_pct(level: np.ndarray, score: np.ndarray) -> bytes:
    """The gzipped percentile file: per level-3 record ceil(100 (r + 1) / m), r its rank among m."""
    r = ranks(level, score)[level == NARROW]
    pct = (100 * (r + 1) + len(r) - 1) // max(len(r), 1)
    return gzip.compress(pct.astype(np.uint8).tobytes(), mtime=0)


def unpack_rank(blob: bytes, level: np.ndarray) -> np.ndarray:
    """The rank per record of a rank file, 0 for the records not level 3."""
    raw = np.frombuffer(gzip.decompress(blob), np.uint8)
    out = np.zeros(len(level), np.int64)
    out[level == NARROW] = raw.reshape(4, -1).T.copy().view("<u4").ravel()
    return out


def pack(level: np.ndarray, score: np.ndarray) -> bytes:
    """The gzipped levels file: level | quantized score << 4 per record."""
    return gzip.compress((level.astype(np.uint8) | quantize(level, score) << 4).tobytes(), mtime=0)


def unpack(blob: bytes) -> tuple[np.ndarray, np.ndarray]:
    """(level, quantized score) per record of a levels file."""
    raw = np.frombuffer(gzip.decompress(blob), dtype=np.uint8)
    return (raw & 15).astype(np.int8), raw >> 4


def pack_looks(level: np.ndarray, looks: np.ndarray) -> bytes:
    """The gzipped look-alike file for `looks` (name or None per record), for levels 2, 3, 5."""
    keep = np.isin(level, (TAXONOMIST, NARROW, MISLABEL)) & pd.notna(looks)
    names, code = np.unique(np.asarray(looks, dtype=object)[keep].astype(str), return_inverse=True)
    if len(names) >= NO_LOOK:
        raise ValueError(f"{len(names)} look-alike names do not fit 16 bits")
    idx = np.full(len(level), NO_LOOK, np.uint16)
    idx[keep] = code
    idx = idx[np.isin(level, (TAXONOMIST, NARROW, MISLABEL))]
    head = json.dumps({"names": names.tolist()}, separators=(",", ":")).encode()
    planes = idx.view(np.uint8).reshape(-1, 2).T.tobytes()
    return gzip.compress(len(head).to_bytes(4, "little") + head + planes, mtime=0)


def unpack_looks(blob: bytes, level: np.ndarray) -> list[str | None]:
    """The look-alike name per record of a looks file, None for none."""
    raw = gzip.decompress(blob)
    size = int.from_bytes(raw[:4], "little")
    names = json.loads(raw[4 : 4 + size])["names"]
    m = int(np.isin(level, (TAXONOMIST, NARROW, MISLABEL)).sum())
    planes = np.frombuffer(raw, np.uint8, 2 * m, 4 + size).reshape(2, m)
    idx = np.full(len(level), NO_LOOK, np.uint16)
    idx[np.isin(level, (TAXONOMIST, NARROW, MISLABEL))] = (
        planes[0] | planes[1].astype(np.uint16) << 8
    )
    return [None if i == NO_LOOK else names[i] for i in idx]


def pack_why(level: np.ndarray, looks: np.ndarray, runner: np.ndarray, margin: np.ndarray) -> bytes:
    """The gzipped why file: each narrow record's runner-up (name or None) and margin."""
    looks = np.asarray(looks, dtype=object)
    shown = np.isin(level, (TAXONOMIST, NARROW, MISLABEL)) & pd.notna(looks)
    sugg = np.unique(looks[shown].astype(str))  # the looks file's names
    keep = (level == NARROW) & pd.notna(looks) & pd.notna(runner)
    s = np.searchsorted(sugg, looks[keep].astype(str))
    names, r = np.unique(np.asarray(runner, dtype=object)[keep].astype(str), return_inverse=True)
    pairs, at, count = np.unique(s * len(names) + r, return_inverse=True, return_counts=True)
    order = np.lexsort((-count, pairs // max(len(names), 1)))
    group = pairs[order] // max(len(names), 1)
    first = np.flatnonzero(np.r_[True, group[1:] != group[:-1]])
    place = np.empty(len(pairs), np.int64)
    place[order] = np.arange(len(pairs)) - np.repeat(first, np.diff(np.r_[first, len(pairs)]))
    if len(place) and place.max() >= NO_BYTE:
        raise ValueError(f"a suggestion has {place.max() + 1} runners-up, more than fit a byte")
    runners = [[] for _ in sugg]
    for p in pairs[order]:
        runners[p // len(names)].append(int(p % len(names)))
    code = np.full(len(level), NO_BYTE, np.uint8)
    code[keep] = place[at]
    m = np.where(keep, np.asarray(margin, np.float64), np.nan)
    q = np.full(len(level), NO_BYTE, np.uint8)
    q[~np.isnan(m)] = np.clip(np.floor(m[~np.isnan(m)] / WHY_STEP + 0.5), 0, 254)
    head = json.dumps({"names": names.tolist(), "runners": runners}, separators=(",", ":")).encode()
    body = len(head).to_bytes(4, "little") + head + code.tobytes() + q.tobytes()
    return gzip.compress(body, mtime=0)


def unpack_why(blob: bytes, looks: list[str | None]) -> list[tuple[str, float | None] | None]:
    """(runner-up, margin or None) per record of a why file, given the looks file's names."""
    raw = gzip.decompress(blob)
    size = int.from_bytes(raw[:4], "little")
    head = json.loads(raw[4 : 4 + size])
    n = len(looks)
    code, q = np.frombuffer(raw, np.uint8, 2 * n, 4 + size).reshape(2, n)
    sugg = {s: k for k, s in enumerate(sorted({x for x in looks if x is not None}))}
    return [
        None
        if c == NO_BYTE
        else (head["names"][head["runners"][sugg[lk]][c]], None if m == NO_BYTE else m * WHY_STEP)
        for lk, c, m in zip(looks, code, q, strict=True)
    ]


def okm_code(km: np.ndarray) -> np.ndarray:
    """One byte per km (NaN unknown): 0..49 as is, then the km the page shows, rounded to 10 below
    500, 50 below 1000 and 100 beyond, so 50 and up stays far and the page's rounding is exact."""
    k = np.asarray(km, np.float64)
    known = ~np.isnan(k)
    k = np.floor(np.where(known, k, 0) + 0.5)
    s = np.where(k >= 1000, 100, np.where(k >= 500, 50, 10))
    d = np.floor(k / s + 0.5) * s  # Math.round, as the page rounds
    far = np.where(
        d <= 500,
        50 + (d - 50) / 10,
        np.where(d <= 1000, 95 + (d - 500) / 50, 105 + (d - 1000) / 100),
    )
    # shortcut: 254 (15,900 km) caps the far end, past any distance from BC to a range in reach
    code = np.where(k < 50, k, np.minimum(far, 254))
    return np.where(known, code, NO_BYTE).astype(np.uint8)


def okm_km(code: np.ndarray) -> np.ndarray:
    """The km of each `okm_code` byte, NaN for unknown."""
    c = np.asarray(code, np.float64)
    km = np.where(
        c < 50,
        c,
        np.where(
            c <= 95,
            50 + (c - 50) * 10,
            np.where(c <= 105, 500 + (c - 95) * 50, 1000 + (c - 105) * 100),
        ),
    )
    return np.where(c == NO_BYTE, np.nan, km)


def rings(grid: pd.DataFrame) -> list[list[int]]:
    """Per grid cell its ring as lon, lat, ... in integer thousandths of a degree."""
    return [
        np.rint(np.column_stack([lo, la]).astype(np.float64) * 1000).astype(int).ravel().tolist()
        for la, lo in zip(grid["lat"], grid["lon"], strict=True)
    ]


def grid_cells(x: np.ndarray, y: np.ndarray, grid: list[list[int]]) -> np.ndarray:
    """The cell of each point (thousandths of a degree), -1 for none, as `cellOf` in
    identify_ranges.js finds it: the first cell, in grid order, whose 0.1 degree bins take in the
    point's and whose ring holds it by the page's even-odd test, in the same float64 operations."""
    out = np.full(len(x), -1, np.int64)
    bx, by = np.floor(x / 100), np.floor(y / 100)
    for c, g in enumerate(grid):
        ring = np.asarray(g, np.float64).reshape(-1, 2)
        gx, gy = ring[:, 0], ring[:, 1]
        near = (
            (out < 0)
            & (bx >= np.floor(gx.min() / 100))
            & (bx <= np.floor(gx.max() / 100))
            & (by >= np.floor(gy.min() / 100))
            & (by <= np.floor(gy.max() / 100))
        )
        at = np.flatnonzero(near)
        px, py = x[at], y[at]
        odd = np.zeros(len(at), bool)
        for k in range(len(ring)):
            xk, yk = ring[k]
            xj, yj = ring[k - 1]
            cross = (yk > py) != (yj > py)
            odd[cross] ^= px[cross] < (xj - xk) * (py[cross] - yk) / (yj - yk) + xk
        out[at[odd]] = c
    return out


def pack_fit(
    level: np.ndarray,
    looks: np.ndarray,
    lon: np.ndarray,
    lat: np.ndarray,
    ranges: pd.DataFrame,
    grid: pd.DataFrame,
) -> bytes:
    """The gzipped fit file: per level-3 record whether its suggestion's range holds its cell.
    `lon`, `lat`: the records as the page holds them (float32, `site_lonlat`)."""
    rows = np.flatnonzero(level == NARROW)
    cell = grid_cells(
        lon[rows].astype(np.float64) * 1000, lat[rows].astype(np.float64) * 1000, rings(grid)
    )
    held = {}  # the page's name index keeps the last of a repeated name
    for name, cells in zip(ranges["name"], ranges["cells"], strict=True):
        b = np.zeros(len(grid), bool)
        b[np.asarray(cells, np.int64)] = True
        held[str(name)] = b
    fit = np.zeros(len(rows), bool)
    look = np.asarray(looks, dtype=object)[rows]
    at = pd.Series(look).groupby(look).indices  # each name's rows, found once
    for name in at.keys() & held.keys():
        hit = at[name][cell[at[name]] >= 0]
        fit[hit] = held[name][cell[hit]]
    return gzip.compress(np.packbits(fit, bitorder="little").tobytes(), mtime=0)


def site_lonlat(site: Path) -> tuple[np.ndarray, np.ndarray]:
    """(lon, lat) float32 per record in shard order, as Identify's `pool()` places them."""
    meta = map_meta(site, keys=("shards", "bbox"))
    x0, y0, x1, y1 = meta["bbox"]
    q = 65535  # embeddings_layout.js Q
    tx, ty = ((x1 - x0) or 1) / q, ((y1 - y0) or 1) / q
    cols = [
        _decode_shard(
            gzip.decompress((site / s["file"].split("?")[0]).read_bytes()),
            s["n"],
            meta.get("taxon_bytes", 2),
        )
        for s in meta["shards"]
    ]
    lon = x0 + np.concatenate([c["lon"] for c in cols]).astype(np.float64) * tx
    lat = y0 + np.concatenate([c["lat"] for c in cols]).astype(np.float64) * ty
    return lon.astype(np.float32), lat.astype(np.float32)


def pack_range(km: np.ndarray, note: np.ndarray, ranges: pd.DataFrame, grid: pd.DataFrame) -> bytes:
    """The gzipped range file: km (NaN unknown) and note (str or None) per record, the range
    tables (`level_ranges`: ranges name, cells; grid lat, lon boundary arrays)."""
    has = pd.notna(note)
    notes, code = np.unique(np.asarray(note, dtype=object)[has].astype(str), return_inverse=True)
    if len(notes) >= NO_BYTE:
        raise ValueError(f"{len(notes)} range notes do not fit a byte")
    nb = np.full(len(km), NO_BYTE, np.uint8)
    nb[has] = code
    rng = []
    for name, cells in zip(ranges["name"], ranges["cells"], strict=True):
        cells = np.asarray(cells, np.int64)
        if len(cells) and (cells.min() < 0 or cells.max() >= len(grid)):
            raise ValueError(f"the range of {name} has a cell outside the {len(grid)}-cell grid")
        b = np.zeros(len(grid), bool)
        b[cells] = True
        bits = np.packbits(b, bitorder="little").tobytes() if len(cells) else b""
        rng.append(base64.b64encode(bits).decode())
    head = {
        "grid": rings(grid),
        "names": [str(n) for n in ranges["name"]],
        "rng": rng,
        "notes": notes.tolist(),
    }
    raw = json.dumps(head, separators=(",", ":")).encode()
    body = len(raw).to_bytes(4, "little") + raw + okm_code(km).tobytes() + nb.tobytes()
    return gzip.compress(body, mtime=0)


def unpack_range(blob: bytes, n: int) -> tuple[dict, np.ndarray, list[str | None]]:
    """(JSON head, km per record with NaN unknown, note per record or None) of a range file."""
    raw = gzip.decompress(blob)
    size = int.from_bytes(raw[:4], "little")
    head = json.loads(raw[4 : 4 + size])
    if len(raw) != 4 + size + 2 * n:
        raise ValueError(f"the range file holds {len(raw)} bytes, expected {4 + size + 2 * n}")
    okm, nb = np.frombuffer(raw, np.uint8, 2 * n, 4 + size).reshape(2, n)
    return head, okm_km(okm), [None if v == NO_BYTE else head["notes"][v] for v in nb]


def align(ids: np.ndarray, current: np.ndarray, scored: pd.DataFrame) -> np.ndarray:
    """Row of `scored` for each site record (id, current taxon id), -1 when it has none."""
    s = scored.reset_index(drop=True)
    key = pd.MultiIndex.from_arrays([s["id"].to_numpy(np.int64), s["taxon_id"].to_numpy(np.int64)])
    return key.get_indexer(pd.MultiIndex.from_arrays([ids, current]))


def build(
    site: str | Path,
    data_url: str | None = None,
    parquet: str | Path | None = None,
    ranges: str | Path | None = None,
    fr: str | Path | None = None,
    get: Callable[[str], bytes] | None = None,
) -> dict:
    """Write the files into ``site`` and return the record count per level; ``get`` (url -> bytes)
    reads where-to-blitz's survey days for the order of the first lists, None for none."""
    site = Path(site)
    ids, tax, rows, _ = site_records(site)
    names = fr_names(rows, load_fr(fr))
    gz = gzip.compress(json.dumps(names, ensure_ascii=False).encode(), mtime=0) if names else None
    site_files.publish(site, "taxa_fr", TAXA_FR_NAME, gz)
    taxon_ids = np.array([r[2] for r in rows] + [-1], dtype=np.int64)
    current = taxon_ids[np.where(tax < len(rows), tax, len(rows))]
    tables, why = None, "no --ranges"
    parquet_from_manifest = parquet is None
    with tempfile.TemporaryDirectory(prefix="pool-levels-") as work:
        if parquet is None:
            if not data_url:
                raise ValueError("give --data-url or --parquet")
            base = data_url.rstrip("/") + "/"
            _fetch(base + "manifest.json", Path(work) / "manifest.json")
            manifest = json.loads((Path(work) / "manifest.json").read_text())
            entry = manifest.get("identify")
            if not entry:
                raise ValueError("the manifest has no identify table")
            parquet = Path(work) / "identify.parquet"
            _fetch(base + entry["name"], parquet)
            missing = [k for k in RANGE_FILES if not entry.get(k)]
            why = f"the manifest's identify entry has no {missing[0]!r}" if missing else None
            ranges = None if missing else Path(work)
            try:
                for k in () if missing else RANGE_FILES:
                    _fetch(base + entry[k], Path(work) / RANGE_FILES[k])
            except OSError as exc:
                ranges, why = None, f"could not fetch the range tables: {exc}"
        if ranges is not None:
            try:
                tables = [pd.read_parquet(Path(ranges) / f) for f in RANGE_FILES.values()]
            except (OSError, ValueError) as exc:
                why = f"could not read the range tables: {exc}"
        scored = pd.read_parquet(parquet)
    at = align(ids, current, scored)
    hit = at >= 0
    level = np.zeros(len(ids), np.int8)
    score = np.full(len(ids), np.nan, np.float32)
    looks = np.full(len(ids), None, dtype=object)
    level[hit] = scored["level"].to_numpy()[at[hit]]
    score[hit] = scored["score"].to_numpy(np.float32)[at[hit]]
    looks[hit] = scored["looks_like"].astype(object).to_numpy()[at[hit]]
    site_files.publish(site, "levels", OUT_NAME, pack(level, score))
    site_files.publish(site, "looks", LOOKS_NAME, pack_looks(level, looks))
    site_files.publish(site, "rank", RANK_NAME, pack_rank(level, score))
    site_files.publish(site, "pct", PCT_NAME, pack_pct(level, score))
    why_blob = None
    runner, margin = np.full(len(ids), None, dtype=object), np.full(len(ids), np.nan)
    if "runner_up" in scored:
        runner[hit] = scored["runner_up"].astype(object).to_numpy()[at[hit]]
        margin[hit] = scored["score2"].to_numpy(np.float64)[at[hit]]
        why_blob = pack_why(level, looks, runner, margin)
    site_files.publish(site, "why", WHY_NAME, why_blob)
    varied, v = None, np.full(len(ids), -1, np.int64)
    if "varied" in scored:
        v[hit] = scored["varied"].to_numpy(np.int64)[at[hit]]
        varied = pack_varied(v)
    site_files.publish(site, "varied", VARIED_NAME, varied)
    rare = None
    if "rare" in scored:
        r = np.full(len(ids), 255, np.uint8)
        r[hit] = scored["rare"].to_numpy(np.uint8)[at[hit]]
        rare = pack_rare(r)
    site_files.publish(site, "rare", RARE_NAME, rare)
    site_files.publish(site, "range", RANGE_NAME, None)  # a stale one would no longer line up
    site_files.publish(site, "fit", FIT_NAME, None)
    far = fit = None
    (site / DATES_NAME).unlink(missing_ok=True)
    if parquet_from_manifest:
        (site / DATES_NAME).write_text(json.dumps(scoring_dates(manifest)))
    try:
        if tables is not None:
            km, note = range_planes(ids, hit, tables[0])
            site_files.publish(site, "range", RANGE_NAME, pack_range(km, note, *tables[1:]))
            lon, lat = site_lonlat(site)
            blob = pack_fit(level, looks, lon, lat, *tables[1:])
            site_files.publish(site, "fit", FIT_NAME, blob)
            fit = np.unpackbits(np.frombuffer(gzip.decompress(blob), np.uint8), bitorder="little")
            code = okm_code(km)
            far = (code >= FAR_CODE) & (code != NO_BYTE)
    except (KeyError, ValueError) as exc:
        why = f"the range tables do not fit: {exc}"
        far = fit = None
        site_files.publish(site, "range", RANGE_NAME, None)
        site_files.publish(site, "fit", FIT_NAME, None)
    # level 3 in strict score order, as identify_app.js orders it with the rank file
    key = np.where(level == NARROW, -ranks(level, score), quantize(level, score))
    days = pool_days(site, get) if get else None
    prov = pool_first_prov.read(site)
    first, more, own = pack_first(
        site, ids, tax, rows, level, key, looks, far, names, days, prov, fit, (runner, margin, v)
    )
    site_files.publish(site, "first", FIRST_NAME, first)
    site_files.publish(site, "first_more", FIRST_MORE_NAME, more)
    pool_first_prov.publish(site, own)
    listed, places = pack_listed(site, map_meta(site, keys=("shards",)), level, days)
    site_files.publish(site, "rows", ROWS_NAME, listed)
    site_files.publish(site, "places", PLACES_NAME, places)
    pool_prov.publish(site)
    pool_season.build(site)
    # the map's Outside usual range chip shows only with the file
    site_files.flag(site, "range", site_files.path(site, "range") is not None)
    if site_files.path(site, "range") is None:
        print(f"pool_levels: no {RANGE_NAME}, so no range maps: {why}", file=sys.stderr)
    return {int(lv): int(c) for lv, c in zip(*np.unique(level, return_counts=True), strict=True)}


def spread_first(ids: np.ndarray, lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """The first FIRST_ROWS record positions of the national All needing ID list: every record
    newest first (`byId` read from the end), then `IdentifyList.spread` (identify_list.js), one
    record in turn from each 6 degree cell, the cell of the newest record first. lon and lat are
    the float32 columns `pool()` decodes, so a record on a cell line is where the page has it."""
    at = np.argsort(ids, kind="stable")[::-1]
    cell = np.floor(lon[at].astype(np.float64) / 6) * 64 + np.floor(lat[at].astype(np.float64) / 6)
    _, seen, inv = np.unique(cell, return_index=True, return_inverse=True)
    turn = np.empty(len(seen), np.int64)
    turn[np.argsort(seen)] = np.arange(len(seen))  # a cell's place by its newest record
    by = np.argsort(inv, kind="stable")
    nth = np.empty(len(at), np.int64)
    nth[by] = np.arange(len(at)) - np.r_[0, np.cumsum(np.bincount(inv))[:-1]][inv[by]]
    return at[np.lexsort((turn[inv], nth))[:FIRST_ROWS]]


def site_groups(site: Path) -> tuple[np.ndarray, list[str]]:
    """The group code per record in shard order, and the groups' names."""
    meta = map_meta(site, keys=("shards", "groups"))
    parts = [
        _decode_shard(
            gzip.decompress((site / s["file"].split("?")[0]).read_bytes()),
            s["n"],
            meta.get("taxon_bytes", 2),
        )["group"]
        for s in meta["shards"]
    ]
    return np.concatenate(parts), meta["groups"]


def pool_days(site: Path, get: Callable[[str], bytes]) -> tuple[np.ndarray, dict] | None:
    """`survey_gap.survey_days` over the pool, None when the checklist does not load."""
    grp, groups = site_groups(site)
    # a split plant group reads the Plantae layer, as the page does by default
    layer = ["Plantae" if g in PLANT_GROUPS else g for g in groups]
    try:
        return survey_gap.survey_days(*site_lonlat(site), grp, layer, get)
    except (OSError, KeyError, ValueError) as exc:
        print(f"pool_levels: no survey days, so no survey gaps ahead: {exc}", file=sys.stderr)
        return None


def pack_first(
    site, ids, tax, taxa, level, q, looks, far, names, days, prov, fit, narrow
) -> tuple[bytes, bytes, dict[str, bytes]]:
    """The gzipped first lists, no filter's, the rest, and one per state of `prov`
    (`pool_first_prov`; see the module doc), as `build()` in
    identify_app.js orders them by default with mix=off: highest score first (the weights of
    identify_gaps.js over the survey gap, 0 without `days`, and `q`; `pool_first_narrow` for level 3
    over `narrow`, its runner-up, margin and farthest-first place per record), then highest `q` (the
    score bucket, minus the rank for level 3), then newest id, PER_SPECIES of a taxon (of the
    suggested species on level 3) unless the level holds one taxon only. `far`
    per record is far outside its label's range, None without ranges; `fit` the fit file's bits
    (one per level 3 record), None without it."""
    meta = map_meta(site, keys=("shards", "groups", "bbox"))
    listed = site_files.read_meta((site / "map.html").read_text()).get("value") or []
    grp, _ = site_groups(site)
    on = (level > 0) & (grp < len(meta["groups"]))  # no group fails every group chip
    if far is not None:
        on &= (level != 1) | ~far
    # what the page's level 3 tab counts by default: past() in identify_gaps.js, then the fit bits
    n3 = level == NARROW
    best = n3 & ((1 - q) / max(n3.sum(), 1) <= 5 / 100)
    if fit is not None:
        best[n3] &= fit[: n3.sum()] == 1
    gap = survey_gap.gaps(days[0]) if days else np.zeros(len(ids))
    # the page's arithmetic, step by step: another order of it breaks ties differently
    pri = (CONF_WEIGHT * (q / (STEPS - 1)) + GAP_WEIGHT * gap) / 100
    shows = np.isin(level, (TAXONOMIST, NARROW, MISLABEL)) & pd.notna(looks)
    b = np.flatnonzero(best)
    runner, varied = narrow[0][b], narrow[2][b]
    code = pool_first_narrow.margin_codes(narrow[1][b], WHY_STEP)
    own = [taxa[t] if t < len(taxa) else (None, None, None) for t in tax[b]]
    look = [lk if on3 else t[0] for lk, on3, t in zip(looks[b], shows[b], own, strict=True)]
    risk = pool_first_narrow.risk(look, runner, code, taxa, listed)
    pri[b] = pool_first_narrow.scores(
        -q[b].astype(np.int64), n3.sum(), gap[b], risk, varied, CONF_WEIGHT, GAP_WEIGHT
    )
    at_risk = {r[0] for r in listed}
    maybe = {i: int(v > 0 and t[2] not in at_risk) for i, v, t in zip(b, risk, own, strict=True)}
    place = {i: k for k, i in enumerate(b)}
    tx, nm, out = {}, {}, {}
    national = page_identify.PLACE_ID != 7085  # the BC pages keep their file as it was

    def card(r, m, look=True):
        tid = NOTAX if tax[r] >= len(taxa) else tx.setdefault(int(tax[r]), len(tx))
        lid = nm.setdefault(str(looks[r]), len(nm)) if look and shows[r] else NO_LOOK
        row = [int(ids[r]), tid, lid, int(m)]
        if look and level[r] == NARROW and shows[r]:  # what its card prints: band, at risk, why
            k = place[r]
            row += [int((1 - q[r]) / n3.sum() > 1 / 100), maybe[r]]
            if pd.notna(runner[k]):
                row += [nm.setdefault(str(runner[k]), len(nm)), int(code[k])]
        return row

    states = {"": on} | {
        "groups=" + quote(g, safe="!*'()"): on & (grp == k) for k, g in enumerate(meta["groups"])
    }
    plants = [k for k, g in enumerate(meta["groups"]) if g in ("Plantae", *PLANT_GROUPS)]
    if len(plants) > 1:  # the page shows the split plants as one group by default (map_groups.js)
        states["groups=Plantae"] = on & np.isin(grp, plants)

    def lists(key, keep):
        st = {"total": [0], "n": [0], "rows": [[]]}
        for lv in range(1, 6):
            # level 3 lists what its tab counts, so the first card count is the loaded one
            i = np.flatnonzero(keep & (best if lv == NARROW else level == lv))
            by = (-ids[i], -q[i].astype(np.int64), -pri[i])
            i = i[np.lexsort(by)]
            # level 3 caps by the suggested species: its label is a coarse rank
            what = tax[i]
            if lv == NARROW:
                what = np.where(shows[i], looks[i].astype(str), "#" + tax[i].astype(str))
            _, inv, cnt = np.unique(what, return_inverse=True, return_counts=True)
            cut = len(i) if len(cnt) == 1 else PER_SPECIES
            by = np.argsort(inv, kind="stable")
            rank = np.empty(len(i), np.int64)
            rank[by] = np.arange(len(i)) - np.r_[0, np.cumsum(cnt)[:-1]][inv[by]]
            left = np.maximum(np.where(rank == 0, cnt[inv] - cut, 0), 0) * (lv != NARROW)
            i, left = i[rank < cut], left[rank < cut]
            st["total"].append(len(rank))
            st["n"].append(len(i))
            st["rows"].append(
                [card(r, m) for r, m in zip(i[:FIRST_ROWS], left[:FIRST_ROWS], strict=True)]
            )
        if national and not key:  # All needing ID: most of Canada's records have no level
            st["total"].append(len(ids))
            st["n"].append(len(ids))
            st["rows"].append([card(r, 0, False) for r in spread_first(ids, *site_lonlat(site))])
        st["best"] = int((keep & best).sum())
        return st

    for key, keep in states.items():
        out[key] = lists(key, keep)
        if not key:  # "" comes first: the taxa and looks so far are its own
            nt, nl = len(tx), len(nm)
    ng = len(meta["groups"])
    head = {"bbox": meta["bbox"], "taxa": list(tx)[:nt], "looks": list(nm)[:nl]}
    head |= {"s": {"": out.pop("")}, "groups": np.bincount(grp[grp < ng], minlength=ng).tolist()}
    files = {"": head, "more": {"taxa": list(tx)[nt:], "looks": list(nm)[nl:], "s": out}}
    for key, keep in pool_first_prov.states(prov):
        tx, nm = dict(list(tx.items())[:nt]), dict(list(nm.items())[:nl])  # on from the first file
        st = lists(key, on & keep)
        st["total"].append(int(keep.sum()))  # its records, for the count; no All needing ID list
        files[key] = {"taxa": list(tx)[nt:], "looks": list(nm)[nl:], "s": {key: st}}
    for f in files.values():
        f["taxa"] = [taxa[t][:3] for t in f["taxa"]]
        if names:
            f["fr"] = {k: names[k] for k in names.keys() & {str(t[2]) for t in f["taxa"]}}
    blobs = {
        k: gzip.compress(json.dumps(f, separators=(",", ":")).encode(), mtime=0)
        for k, f in files.items()
    }
    return blobs.pop(""), blobs.pop("more"), blobs


def scoring_dates(manifest: dict) -> dict:
    """{"photos", "scored", "updated"} as YYYY-MM-DD (or None) from the atlas manifest."""
    entry = manifest.get("identify", {})
    source = entry.get("emb") or manifest.get("model", {}).get("source", "")
    photos = re.search(r"\d{4}-\d{2}-\d{2}", str(source))
    # built_at is the full scoring run, delta_at the last daily run that scored the new photos
    scored, updated = (str(entry.get(k, ""))[:10] for k in ("built_at", "delta_at"))
    return {
        "photos": photos.group() if photos else None,
        "scored": scored if re.fullmatch(r"\d{4}-\d{2}-\d{2}", scored) else None,
        "updated": updated if re.fullmatch(r"\d{4}-\d{2}-\d{2}", updated) else None,
    }


def range_planes(ids: np.ndarray, hit: np.ndarray, notes: pd.DataFrame) -> tuple:
    """(km, note) per site record from range-notes.parquet by id; unknown and None where the
    record has no current level (missing, or its label changed since it was scored)."""
    notes = notes.drop_duplicates("id").set_index("id")
    j = np.where(hit, notes.index.get_indexer(ids), -1)
    km = np.full(len(ids), np.nan)
    note = np.full(len(ids), None, dtype=object)
    km[j >= 0] = notes["out_km"].astype("Float64").to_numpy(np.float64, na_value=np.nan)[j[j >= 0]]
    note[j >= 0] = notes["range_note"].astype(object).to_numpy()[j[j >= 0]]
    return km, note


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m what_to_id.pool_levels", description=__doc__)
    p.add_argument("--out", type=Path, required=True, help="site directory holding map.html")
    p.add_argument("--data-url", help="atlas base URL holding manifest.json and identify.parquet")
    p.add_argument("--parquet", type=Path, help="read this local identify.parquet instead")
    p.add_argument("--ranges", type=Path, help="with --parquet: dir of `level_ranges` output")
    p.add_argument("--fr", type=Path, help="French names cache (taxonomy --fr): ships them")
    a = p.parse_args(argv)
    try:
        counts = build(
            a.out, a.data_url, a.parquet, a.ranges, a.fr, survey_gap.fetch if a.data_url else None
        )
    except (ValueError, FileNotFoundError, OSError) as exc:
        print(f"pool_levels: {exc}", file=sys.stderr)
        return 1
    keys = ("levels", "rank", "pct", "looks", "why", "range", "fit", "first", "rows", "places")
    paths = [site_files.path(a.out, k) for k in keys]
    sizes = ", ".join(f"{p.name} {p.stat().st_size / 1e6:.2f} MB" for p in paths if p)
    print(f"pool_levels: records per level {counts}; {sizes} gzipped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
