"""Per-species monthly observation counts from the pool shards, for Compare's seasonality strip.

Writes ``pool-season.<hash>.bin`` (gzipped JSON ``{taxon_id: [jan, ..., dec]}``) for every taxon
with at least ``MIN_RECORDS`` dated records in the site's pool, listed as ``META.files["season"]``.
The Compare panel lazy-loads this file on first open and draws a 12-month sparkline beside each
candidate species' range map with the current observation's month marked.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd

from what_to_id import map_points, site_files

NAME = "pool-season.bin"
KEY = "season"
MIN_RECORDS = 10


def build(site: str | Path, min_records: int = MIN_RECORDS) -> Path | None:
    """Publish ``pool-season.<hash>.bin`` from the shards in ``site``, or drop any stale entry."""
    site = Path(site)
    meta = site_files.read_meta((site / site_files.MAP_NAME).read_text())
    taxa = json.loads(gzip.decompress((site / meta["taxa"].split("?")[0]).read_bytes()))
    if not taxa or not meta.get("shards"):
        return site_files.publish(site, KEY, NAME, None)
    day0 = pd.Timestamp(meta["day0"])
    days = int(meta["days"])
    month_of_day = np.array(
        [(day0 + pd.Timedelta(days=d)).month - 1 for d in range(days + 1)], dtype=np.uint8
    )
    taxon_bytes = meta.get("taxon_bytes", 2)
    counts = np.zeros((len(taxa), 12), dtype=np.int32)
    for shard in meta["shards"]:
        raw = gzip.decompress((site / shard["file"].split("?")[0]).read_bytes())
        cols = map_points._decode_shard(raw, int(shard["n"]), taxon_bytes)
        obs = cols["obs"]
        tax = cols["taxon"]
        ok = (obs != map_points.NO_DAY) & (obs < len(month_of_day)) & (tax < len(taxa))
        if ok.any():
            np.add.at(counts, (tax[ok], month_of_day[obs[ok]]), 1)
    out = {
        str(int(taxa[r][2])): counts[r].tolist()
        for r in range(len(taxa))
        if len(taxa[r]) >= 3 and int(counts[r].sum()) >= min_records
    }
    if not out:
        return site_files.publish(site, KEY, NAME, None)
    blob = gzip.compress(json.dumps(out, separators=(",", ":")).encode(), mtime=0)
    return site_files.publish(site, KEY, NAME, blob)
