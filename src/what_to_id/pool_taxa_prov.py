"""How many of each province's records carry each taxon, for the taxonomy tree: one file,
``pool-taxa-prov.<hash>.bin``, listed as META.files["taxa_prov"] by a pool that names provinces
(`map_points.encode_points`). With a province in the address and no map beside it, the tree counts
from this file instead of the record pools (tree_view.js).

Gzipped JSON, one entry per name in META.admin1: ``total`` is the province's record count, those
with no taxon included; ``taxa`` the rows of the taxa table its records carry, ascending, each as
the step from the one before (the first from 0); ``n`` the records on each of those rows.
"""

from __future__ import annotations

import gzip
import json
from itertools import pairwise

import numpy as np

NAME = "pool-taxa-prov.bin"
KEY = "taxa_prov"


def pack(taxon: np.ndarray, prov: np.ndarray, n_taxa: int, n_prov: int) -> bytes:
    """``taxon``: each record's row in the taxa table (``n_taxa`` or more: none); ``prov``: its
    index into the names."""
    prov, taxon = prov.astype(np.int64), taxon.astype(np.int64)
    named = taxon < n_taxa
    key, count = np.unique(prov[named] * n_taxa + taxon[named], return_counts=True)
    at = np.searchsorted(key, np.arange(n_prov + 1) * n_taxa)
    data = {
        "total": np.bincount(prov, minlength=n_prov).tolist(),
        "taxa": [np.diff(key[a:b] % n_taxa, prepend=0).tolist() for a, b in pairwise(at)],
        "n": [count[a:b].tolist() for a, b in pairwise(at)],
    }
    return gzip.compress(json.dumps(data, separators=(",", ":")).encode(), 9, mtime=0)


def unpack(blob: bytes, n_taxa: int) -> tuple[np.ndarray, np.ndarray]:
    """Records per province and taxa row, and each province's record count, as the page reads."""
    data = json.loads(gzip.decompress(blob))
    own = np.zeros((len(data["total"]), n_taxa), dtype=np.int64)
    for k, (steps, n) in enumerate(zip(data["taxa"], data["n"], strict=True)):
        own[k, np.cumsum(steps, dtype=np.int64)] = n
    return own, np.asarray(data["total"], dtype=np.int64)
