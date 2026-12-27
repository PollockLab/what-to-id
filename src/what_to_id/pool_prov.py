"""Identify's records for an address that names a province (``#prov=Ontario``): the pool's files
cut to that province's records that have a level, so the page reads those in place of the whole
pool's (identify_pool.js). For each name in META.admin1 with such a record and each pool file in
`OVER`, one file listed as META.files["<key>_prov=Ontario"] (the name as the page writes it in the
address), in the pool file's format over fewer records:

- ``levels``: four byte planes of uint32, each record's place in the pool as steps from the one
  before, then its levels byte. The page spreads this and the files that hold every pool record
  (varied, rare, why, range) to the pool's length at those places.
- ``rows``: its JSON also holds ``prov``: ``name`` the province, ``all`` every pool record of the
  province, ``n3`` the pool's level 3 records, which a rank is out of. Its counts stay the pool's.
- the files of the listed, level 3 or look-alike records (places, rank, pct, fit, looks) line up
  with the spread levels as they are.

The JSON a pool file starts with (looks, why, range) is the same for every province: it is
written once, as META.files["<key>_head"], and the province files hold the planes alone.
"""

from __future__ import annotations

import gzip
import json
import struct
from pathlib import Path

import numpy as np

from what_to_id import pool_first_prov, site_files
from what_to_id.identify import MISLABEL, NARROW, TAXONOMIST
from what_to_id.map_points import _gz, _planes

# pool file -> the levels its records have (None: every record) and whether it starts with JSON
OVER = {
    "varied": (None, False),
    "rare": (None, False),
    "why": (None, True),
    "range": (None, True),
    "places": ((1, 2, 3, 4, 5), False),
    "rank": ((NARROW,), False),
    "pct": ((NARROW,), False),
    "looks": ((TAXONOMIST, NARROW, MISLABEL), True),
}
HEAD, PROV = "_head", "_prov="


def _head(raw: bytes) -> int:
    """The length of a file's JSON and the uint32 that counts it."""
    return 4 + struct.unpack_from("<I", raw)[0]


def _rows(raw: bytes, keep: np.ndarray, prov: dict) -> bytes:
    """The rows file (`pool_listed`) of the listed rows `keep`."""
    at = _head(raw)
    head = json.loads(raw[4:at])
    m = head["n"]
    tail = len(raw) - 4 * head["taxa"]
    body = np.frombuffer(raw, "u1", tail - at, at).reshape(-1, m)
    ids = np.cumsum(body[:4].T.copy().view("<u4").ravel(), dtype="<u4")[keep]
    text = json.dumps(head | {"n": int(keep.sum()), "prov": prov}, separators=(",", ":")).encode()
    step = _planes(np.diff(ids, prepend=np.uint32(0)).astype("<u4"))
    return struct.pack("<I", len(text)) + text + step + body[4:, keep].tobytes() + raw[tail:]


def publish(site: Path) -> None:
    """Write each province's files from the pool files `site` lists, and drop an earlier build's."""
    files = site_files.read_meta((Path(site) / site_files.MAP_NAME).read_text()).get("files", {})
    cut = {"levels", "rows", "fit", *OVER}
    for key in [k for k in files if k.split(PROV)[0] in cut and PROV in k or k.endswith(HEAD)]:
        site_files.publish(site, key, files[key], None)
    prov = pool_first_prov.read(site)
    if prov is None or not {"levels", "rows"} <= files.keys():
        return

    def raw(key: str) -> bytes:
        return gzip.decompress((Path(site) / files[key]).read_bytes())

    def name(key: str, part: str) -> str:
        return files[key].split(".")[0] + part + ".bin"

    levels = np.frombuffer(raw("levels"), "u1")
    kind = levels & 15
    # a level no record has leaves its files without planes: the page reads the pool's
    held = {k: kind.size if v[0] is None else np.isin(kind, v[0]).sum() for k, v in OVER.items()}
    parts = {k: raw(k) for k in OVER if k in files and held[k]}
    cut = {k: _head(parts[k]) if OVER[k][1] else 0 for k in parts}
    for k, at in cut.items():
        if at:
            site_files.publish(site, k + HEAD, name(k, "-head"), _gz(parts[k][:at]))
    rows = raw("rows")
    fit = np.unpackbits(np.frombuffer(raw("fit"), "u1"), bitorder="little") if "fit" in files else 0
    for (state, mine), province in zip(pool_first_prov.states(prov), prov[1], strict=True):
        own = mine & (kind > 0)
        if not own.any():
            continue
        end = "_" + state
        part = f"-prov-{pool_first_prov.slug(province)}"

        def put(key: str, blob: bytes, end: str = end, part: str = part) -> None:
            site_files.publish(site, key + end, name(key, part), _gz(blob))

        step = np.diff(np.flatnonzero(own), prepend=0).astype("<u4")
        put("levels", _planes(step) + levels[own].tobytes())
        about = {"name": province, "all": int(mine.sum()), "n3": int((kind == NARROW).sum())}
        put("rows", _rows(rows, own[kind > 0], about))
        for k, blob in parts.items():
            over = slice(None) if OVER[k][0] is None else np.isin(kind, OVER[k][0])
            planes = np.frombuffer(blob, "u1", offset=cut[k]).reshape(-1, len(kind[over]))
            put(k, planes[:, own[over]].tobytes())
        if "fit" in files:
            three = kind == NARROW
            put("fit", np.packbits(fit[: three.sum()][own[three]], bitorder="little").tobytes())
