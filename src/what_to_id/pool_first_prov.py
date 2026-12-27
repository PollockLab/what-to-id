"""Identify's first cards for an address that names a province (``#prov=Ontario``): one more file
per name in META.admin1, ``pool-levels-first-prov.<hash>.bin``, listed as
META.files["first_prov=Ontario"] (the name as the page writes it in the address). Each is a
``pool-levels-first-more.bin`` (format in `pool_levels`) with one state, ``"prov=Ontario"``: the
lists `pool_levels.pack_first` builds over that province's records, its taxa and looks indices
counting on from the first file's. ``total[6]`` is the province's record count; it has no All
needing ID list. The page reads the address's file in place of the groups' one
(identify_pool.js) and shows its list when no other filter is set (`early` in identify_app.js).
"""

from __future__ import annotations

import gzip
import re
import unicodedata
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import quote, unquote

import numpy as np

from what_to_id import site_files

NAME = "pool-levels-first-prov.bin"
KEY = "first_"  # then the state


def slug(name: str) -> str:
    """Filename-safe slug for a province name so provinces never share a cache stem."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-") or "prov"


def read(site: Path) -> tuple[np.ndarray, list[str]] | None:
    """Each record's index into the names (shard order, `map_points._admin1`) and the names, None
    for a pool without provinces (the BC site)."""
    path = site_files.path(site, "admin1")
    if path is None:
        return None
    meta = site_files.read_meta((Path(site) / site_files.MAP_NAME).read_text())
    return np.frombuffer(gzip.decompress(path.read_bytes()), dtype="u1"), meta["admin1"]


def states(prov: tuple[np.ndarray, list[str]] | None) -> Iterator[tuple[str, np.ndarray]]:
    """Each name's state and the records it keeps."""
    for k, name in enumerate(prov[1] if prov else ()):
        yield "prov=" + quote(name, safe="!*'()"), prov[0] == k  # as encodeURIComponent


def publish(site: Path, blobs: dict[str, bytes]) -> None:
    """Write each state's file and drop the entries of an earlier build's other names: their
    indices count on from a first file that is gone."""
    files = site_files.read_meta((Path(site) / site_files.MAP_NAME).read_text()).get("files", {})
    for key in [k for k in files if k.startswith(KEY + "prov=")]:
        site_files.publish(site, key, NAME, None)
    for state, blob in blobs.items():
        part = slug(unquote(state.removeprefix("prov=")))
        site_files.publish(site, KEY + state, f"pool-levels-first-prov-{part}.bin", blob)
