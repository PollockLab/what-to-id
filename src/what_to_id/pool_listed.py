"""The Identify page's listed records: the pool's rows that have a level, in two files.

Most of the pool has no level, and only the All needing ID tab shows those rows. The page reads
these files in place of the shards until that tab is asked for. Coordinates are close to half the
bytes and only an area or a map needs them, so they follow in a file of their own. pool-rows.bin,
before gzip:

- uint32 LE, the JSON's length, then the JSON: `n` the rows held, `groups` every pool record counted
  by the shards' group code, `flags` the same for the introduced (1) and threatened (2) records,
  `taxa` how many taxon counts follow, `gap` when the days column is there: `lit` and `layer`
  (survey_gap.survey_days) and `cap`, the most days it tells apart
- the rows in pool order, as one shard (map_points) without its two coordinate columns, ids as steps
  over the whole file
- with `gap`, a byte a row: the observer-days of its survey cell, at most `cap`, 255 without data
- every pool record counted by its taxon's place in the taxa file, uint32 as byte planes

pool-places.bin: the same rows' two coordinate columns.

The rows' places in the pool are the levels file's entries with a level.
"""

import gzip
import json
import struct
from pathlib import Path

import numpy as np

from what_to_id import survey_gap
from what_to_id.map_points import FLAG_BITS, _decode_shard, _gz, _planes, _step

ROWS_NAME, PLACES_NAME = "pool-rows.bin", "pool-places.bin"
PLACES = ("lon", "lat")


def pack_listed(
    site: Path, meta: dict, level: np.ndarray, days: tuple[np.ndarray, dict] | None = None
) -> tuple[bytes | None, bytes | None]:
    """The rows and places files for `level`, one per pool record and 0 for none; None, None when
    no row has one. `days` is `survey_gap.survey_days` over the pool."""
    on = level > 0
    if not on.any():
        return None, None
    held = sum(s["n"] for s in meta["shards"])
    if held != len(level):
        raise ValueError(f"the shards hold {held} records, the levels {len(level)}")
    taxon_bytes = meta.get("taxon_bytes", 2)
    parts, at = [], 0
    groups = np.zeros(256, np.int64)
    flags = {FLAG_BITS[f]: np.zeros(256, np.int64) for f in ("introduced", "threatened")}
    taxa = np.zeros(0, np.int64)
    for s in meta["shards"]:
        blob = gzip.decompress((site / s["file"].split("?")[0]).read_bytes())
        d = _decode_shard(blob, s["n"], taxon_bytes)
        groups += np.bincount(d["group"], minlength=256)
        for bit, count in flags.items():
            count += np.bincount(d["group"][d["flags"] & bit > 0], minlength=256)
        known = d["taxon"][d["taxon"] != np.iinfo(d["taxon"].dtype).max]
        count = np.bincount(known, minlength=len(taxa))
        count[: len(taxa)] += taxa
        taxa = count
        keep = on[at : at + s["n"]]
        parts.append({k: v[keep] for k, v in d.items()})
        at += s["n"]
    rows = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
    head = {
        "n": int(on.sum()),
        "groups": np.trim_zeros(groups, "b").tolist(),
        "flags": {str(b): np.trim_zeros(c, "b").tolist() for b, c in flags.items()},
        "taxa": len(taxa),
    }
    cols = [_planes(_step(k, v)) for k, v in rows.items() if k not in PLACES]
    if days:
        cap = max(survey_gap.LIT, int(np.ceil(days[1]["lit"])))
        if cap >= 255:
            raise ValueError(f"{cap} survey days do not fit a byte")
        head["gap"] = days[1] | {"cap": cap}
        d = days[0][on]
        cols.append(
            np.where(d == survey_gap.NO_DAYS, 255, np.minimum(d, cap)).astype("u1").tobytes()
        )
    text = json.dumps(head, separators=(",", ":")).encode()
    body = b"".join(cols) + _planes(taxa.astype("<u4"))
    return _gz(struct.pack("<I", len(text)) + text + body), _gz(
        b"".join(_planes(rows[k]) for k in PLACES)
    )
