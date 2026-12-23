"""The survey gap of a record's 25 km cell, from where-to-blitz's checklist layer.

What identify_gaps.js reads in the browser, for the lists built ahead of a visit: one RGBA PNG per
group on an equal-area lattice, the cell's observer-days in the green and blue bytes.
"""

from __future__ import annotations

import json
import urllib.request
import zlib
from collections.abc import Callable, Sequence

import numpy as np

from what_to_id.inat import USER_AGENT

URL = "https://pollocklab.github.io/where-to-blitz/cluster_results/checklist/"
RES = "25000"
ALL = "All biodiversity"  # a group without a layer of its own reads this one
LIT = 30  # LIT0 in identify_gaps.js
NO_DAYS = 65535  # NODAYS there: outside the layer


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def lattice_xy(lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Lambert azimuthal equal area (WGS 84, centre 45N 100W) metres: fwd() in identify_gaps.js."""
    a, es = 6378137, 0.0066943799901413165
    e, rad = np.sqrt(es), np.pi / 180

    def q(s):
        c = e * s
        return (1 - es) * (s / (1 - c * c) - (0.5 / e) * np.log((1 - c) / (1 + c)))

    qp, s0 = q(1.0), np.sin(45 * rad)
    rq, sb1 = np.sqrt(0.5 * qp), q(s0) / qp
    cb1 = np.sqrt(1 - sb1 * sb1)
    dd = np.cos(45 * rad) / (np.sqrt(1 - es * s0 * s0) * rq * cb1)
    lam = np.asarray(lon, np.float64) * rad + 100 * rad
    sb = q(np.sin(np.asarray(lat, np.float64) * rad)) / qp
    cb = np.sqrt(1 - sb * sb)
    b = np.sqrt(2 / (1 + sb1 * sb + cb1 * cb * np.cos(lam)))
    return a * rq * dd * b * cb * np.sin(lam), a * rq / dd * b * (cb1 * sb - sb1 * cb * np.cos(lam))


def rgba(blob: bytes) -> np.ndarray:
    """The pixels of an 8-bit RGBA PNG, h x w x 4. The locked build has no image library."""
    if blob[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    at, data, head = 8, b"", b""
    while at < len(blob):
        n, kind = int.from_bytes(blob[at : at + 4], "big"), blob[at + 4 : at + 8]
        body = blob[at + 8 : at + 8 + n]
        head = body if kind == b"IHDR" else head
        data += body if kind == b"IDAT" else b""
        at += n + 12
    if head[8:] != b"\x08\x06\x00\x00\x00":
        raise ValueError("not an 8-bit RGBA PNG without interlace")
    w, h = int.from_bytes(head[:4], "big"), int.from_bytes(head[4:8], "big")
    raw, step = zlib.decompress(data), w * 4 + 1
    up = [0] * (w * 4)
    out = np.empty((h, w * 4), np.uint8)
    for y in range(h):
        kind, row = raw[y * step], list(raw[y * step + 1 : (y + 1) * step])
        for x in range(w * 4):
            left, diag = (row[x - 4], up[x - 4]) if x > 3 else (0, 0)
            if kind == 1:
                add = left
            elif kind == 2:
                add = up[x]
            elif kind == 3:
                add = (left + up[x]) >> 1
            elif kind == 4:
                p = left + up[x] - diag
                add = min((left, up[x], diag), key=lambda v: abs(p - v))  # ties in this order
            else:
                break
            row[x] = (row[x] + add) & 255
        out[y], up = row, row
    return out.reshape(h, w, 4)


def survey_days(
    lon: np.ndarray,
    lat: np.ndarray,
    grp: np.ndarray,
    groups: Sequence[str],
    get: Callable[[str], bytes],
) -> tuple[np.ndarray, dict]:
    """Per record the observer-days of its cell for its group (`groups[grp]`), NO_DAYS outside the
    layer, and {"lit": the days from which a cell is no gap, "layer": {group: the layer it reads}}.
    `get` (url -> bytes)."""
    side = json.loads(get(URL + "checklist.json"))
    tier = side["tiers"][RES]
    if side["schema_version"] != 3 or not side["rule_of_thumb_units"] > 0:
        raise ValueError("unexpected checklist sidecar")
    lat_ = tier["lattice"]
    x, y = lattice_xy(lat, lon)
    col = np.floor((x - lat_["x0"]) / lat_["res_m"])
    row = np.floor((lat_["y1"] - y) / lat_["res_m"])
    on = (col >= 0) & (row >= 0) & (col < lat_["ncol"]) & (row < lat_["nrow"])
    out = np.full(len(lon), NO_DAYS, np.int64)
    layer = np.array([g if g in tier["groups"] else ALL for g in groups])
    for g in np.unique(layer[np.unique(grp[on & (grp < len(groups))])]):
        px = rgba(get(URL + tier["groups"][g]["png"]))
        if px.shape[:2] != (lat_["nrow"], lat_["ncol"]):
            raise ValueError("lattice mismatch")
        i = np.flatnonzero(on & np.isin(grp, np.flatnonzero(layer == g)))
        cell = px[row[i].astype(np.int64), col[i].astype(np.int64)].astype(np.int64)
        days = np.where(cell[:, 3] < 128, 0, cell[:, 1] * 256 + cell[:, 2])
        # under alpha 32 the cell is outside Canada; under 128 it has no record of the group
        out[i] = np.where(cell[:, 3] < 32, NO_DAYS, days)
    names = dict(zip(groups, layer.tolist(), strict=True))
    return out, {"lit": side["rule_of_thumb_units"], "layer": names}


def gaps(days: np.ndarray) -> np.ndarray:
    """1 - observer-days / LIT, at least 0; 0 outside the layer."""
    return np.where(days == NO_DAYS, 0, 1 - np.minimum(days, LIT) / LIT)
