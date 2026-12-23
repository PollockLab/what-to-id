"""The Identify page's listed records: the pool's rows that have a level, in one file.

Most of the pool has no level, and only the All needing ID tab shows those rows. The page reads this
file in place of the shards until that tab is asked for. Layout, before gzip:

- uint32 LE, the JSON's length, then the JSON: `n` the rows held, `groups` every pool record counted
  by the shards' group code, `flags` the same for the introduced (1) and threatened (2) records,
  `taxa` how many taxon counts follow
- the rows in pool order, as one shard (map_points), ids as steps over the whole file
- every pool record counted by its taxon's place in the taxa file, uint32 as byte planes

The rows' places in the pool are the levels file's entries with a level.
"""

import gzip
import json
import struct
from pathlib import Path

import numpy as np

from what_to_id.map_points import FLAG_BITS, _decode_shard, _gz, _planes, _step

LISTED_NAME = "pool-listed.bin"


def pack_listed(site: Path, meta: dict, level: np.ndarray) -> bytes | None:
    """The file for `level`, one per pool record and 0 for none; None when no row has one."""
    on = level > 0
    if not on.any():
        return None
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
    head = json.dumps(
        {
            "n": int(on.sum()),
            "groups": np.trim_zeros(groups, "b").tolist(),
            "flags": {str(b): np.trim_zeros(c, "b").tolist() for b, c in flags.items()},
            "taxa": len(taxa),
        },
        separators=(",", ":"),
    ).encode()
    body = b"".join(_planes(_step(k, v)) for k, v in rows.items())
    return _gz(struct.pack("<I", len(head)) + head + body + _planes(taxa.astype("<u4")))
