"""Reference index of confirmed (research-grade) observations, read by the photo search's
"Confirmed look-alikes" strip.

    python -m what_to_id.atlas_index build --E E.npy --ids rows.npy --out REF  # arange(n) ids
    python -m what_to_id.atlas_reference rows --rows rows.parquet --index REF
    python -m what_to_id.atlas_reference register --index MAIN --dir URL

The reference index is an ordinary v2 index (see `atlas_index`) whose ids are row numbers 0..n-1,
so a hit's id is its row here. ``rows-<sha12>.bin`` holds one 24-byte little-endian record per
row, in row order, for a browser to Range-read the rows of its hits: the observation UUID (16
bytes), the taxon id and the observer id (uint32, 0 when unknown). ``rows-taxa-<sha12>.tsv.gz``
has one ``taxon_id<TAB>name<TAB>rows`` line per taxon (rows: its record count, the depth the
strip orders by; an index without the column still works). Both are listed under the reference
manifest's ``rows`` key. ``register`` sets the main manifest's ``reference`` key, ``{"dir": URL}``
with URL the reference index base, relative to the main index or absolute; the search page shows
the strip only when that key exists. Host it outside the main index directory: the HF prune globs in
``atlas_sync.sh`` (``*.ids.u32`` and the like) also match files in subdirectories.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import uuid as uuidlib
from pathlib import Path

import numpy as np

from .atlas_index_io import MAX_ID, read_manifest, write_manifest

RECORD = np.dtype([("uuid", "V16"), ("taxon", "<u4"), ("observer", "<u4")])


def _uint32(values, what: str) -> np.ndarray:
    a = np.asarray(values, dtype=np.int64)
    if len(a) and (a.min() < 0 or a.max() > MAX_ID):
        raise ValueError(f"{what} must fit uint32, got range {a.min()}..{a.max()}")
    return a


def _hashed(base: Path, stem: str, suffix: str, blob: bytes) -> str:
    name = f"{stem}-{hashlib.sha256(blob).hexdigest()[:12]}{suffix}"
    (base / name).write_bytes(blob)
    return name


def write_rows(index_dir, uuids, taxon_ids, taxon_names, observer_ids=None) -> dict:
    """Write the per-row records of a built reference index and list them under ``rows``."""
    manifest = read_manifest(index_dir)
    n = manifest["count"]
    if not len(uuids) == len(taxon_ids) == len(taxon_names) == n:
        raise ValueError(f"need {n} uuids, taxon ids and names (one per index row)")
    if observer_ids is None:
        observer_ids = np.zeros(n, dtype=np.int64)
    elif len(observer_ids) != n:
        raise ValueError(f"need {n} observer ids")
    rec = np.zeros(n, dtype=RECORD)
    rec["uuid"] = [uuidlib.UUID(str(u)).bytes for u in uuids]
    rec["taxon"] = _uint32(taxon_ids, "taxon ids")
    rec["observer"] = _uint32(np.nan_to_num(np.asarray(observer_ids, dtype=float)), "observer ids")
    names = dict(zip(rec["taxon"].tolist(), map(str, taxon_names), strict=True))
    depth = dict(zip(*np.unique(rec["taxon"], return_counts=True), strict=True))
    text = "".join(f"{t}\t{names[t]}\t{depth[t]}\n" for t in sorted(names))
    base = Path(index_dir)
    entry = {
        "name": _hashed(base, "rows", ".bin", rec.tobytes()),
        "taxa": _hashed(base, "rows-taxa", ".tsv.gz", gzip.compress(text.encode(), mtime=0)),
        "count": n,
        "record": RECORD.itemsize,
    }
    for old in (manifest.get("rows") or {}).values():  # files the new manifest no longer names
        if isinstance(old, str) and old not in entry.values() and (base / old).is_file():
            (base / old).unlink()
    manifest["rows"] = entry
    write_manifest(index_dir, manifest)
    return entry


def register(main_dir, ref_url: str) -> dict:
    """Point the main manifest's ``reference`` key at the reference index base URL."""
    if not ref_url:
        raise ValueError("ref_url must not be empty")
    manifest = read_manifest(main_dir)
    manifest["reference"] = {"dir": ref_url}
    write_manifest(main_dir, manifest)
    return manifest["reference"]


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="python -m what_to_id.atlas_reference", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("rows", help="write the per-row records into a built reference index")
    sp.add_argument(
        "--rows", required=True, help="parquet: uuid, taxon_id, taxon_name[, observer_id]"
    )
    sp.add_argument("--index", required=True, help="reference index directory")
    sp = sub.add_parser("register", help="set the main manifest's reference key")
    sp.add_argument("--index", required=True, help="main index directory")
    sp.add_argument("--dir", required=True, help="reference index base URL")
    a = p.parse_args(argv)
    if a.cmd == "rows":
        import pandas as pd

        df = pd.read_parquet(a.rows)
        obs = df.get("observer_id")
        print(json.dumps(write_rows(a.index, df["uuid"], df["taxon_id"], df["taxon_name"], obs)))
    else:
        print(json.dumps(register(a.index, a.dir)))


if __name__ == "__main__":
    main()
