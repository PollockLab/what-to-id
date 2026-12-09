"""Reference index of confirmed (research-grade) observations, read by the photo search's
"Confirmed look-alikes" strip.

    python -m what_to_id.atlas_index build --E E.npy --ids rows.npy --out REF  # arange(n) ids
    python -m what_to_id.atlas_reference rows --rows rows.parquet --index REF
    python -m what_to_id.atlas_reference register --index MAIN --dir URL

The reference index is an ordinary v2 index (see `atlas_index`) whose ids are row numbers, so a
hit's id is its row here. ``rows-<sha12>.bin`` holds one 24-byte little-endian record per
row, in row order, for a browser to Range-read the rows of its hits: the observation UUID (16
bytes), the taxon id and the observer id (uint32, 0 when unknown). ``rows-taxa-<sha12>.tsv.gz``
has one ``taxon_id<TAB>name<TAB>rows`` line per taxon (rows: its record count, the depth the
strip orders by; an index without the column still works). Both are listed under the reference
manifest's ``rows`` key. `append_rows` extends them for the daily update
(`what_to_id.reference_update`). ``register`` sets the main manifest's ``reference`` key,
``{"dir": URL}`` with URL the reference index base, relative to the main index or absolute; the
search page shows the strip only when that key exists. Host it outside the main index directory:
the HF prune globs in ``atlas_sync.sh`` (``*.ids.u32`` and the like) also match files in
subdirectories.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import uuid as uuidlib
from pathlib import Path

import numpy as np

from .atlas_index import _existing_ids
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


def _records(uuids, taxon_ids, observer_ids) -> np.ndarray:
    n = len(uuids)
    if observer_ids is None:
        observer_ids = np.zeros(n, dtype=np.int64)
    elif len(observer_ids) != n:
        raise ValueError(f"need {n} observer ids")
    rec = np.zeros(n, dtype=RECORD)
    rec["uuid"] = [uuidlib.UUID(str(u)).bytes for u in uuids]
    rec["taxon"] = _uint32(taxon_ids, "taxon ids")
    rec["observer"] = _uint32(np.nan_to_num(np.asarray(observer_ids, dtype=float)), "observer ids")
    return rec


def _publish(index_dir, manifest: dict, rec: np.ndarray, taxa: dict) -> dict:
    """Write the hashed rows files, then the manifest, then drop the files it no longer names."""
    base = Path(index_dir)
    text = "".join(f"{t}\t{taxa[t][0]}\t{taxa[t][1]}\n" for t in sorted(taxa))
    entry = {
        "name": _hashed(base, "rows", ".bin", rec.tobytes()),
        "taxa": _hashed(base, "rows-taxa", ".tsv.gz", gzip.compress(text.encode(), mtime=0)),
        "count": len(rec),
        "record": RECORD.itemsize,
    }
    old = manifest.get("rows") or {}
    manifest["rows"] = entry
    write_manifest(index_dir, manifest)
    for name in old.values():  # files the new manifest no longer names
        if isinstance(name, str) and name not in entry.values() and (base / name).is_file():
            (base / name).unlink()
    return entry


def write_rows(index_dir, uuids, taxon_ids, taxon_names, observer_ids=None) -> dict:
    """Write the per-row records of a built reference index and list them under ``rows``."""
    manifest = read_manifest(index_dir)
    n = manifest["count"]
    if not len(uuids) == len(taxon_ids) == len(taxon_names) == n:
        raise ValueError(f"need {n} uuids, taxon ids and names (one per index row)")
    rec = _records(uuids, taxon_ids, observer_ids)
    names = dict(zip(rec["taxon"].tolist(), map(str, taxon_names), strict=True))
    depth = dict(zip(*np.unique(rec["taxon"], return_counts=True), strict=True))
    return _publish(index_dir, manifest, rec, {t: [names[t], int(depth[t])] for t in names})


def load_rows(index_dir) -> tuple[np.ndarray, dict]:
    """The records and the ``{taxon: [name, rows]}`` table the manifest's ``rows`` key names."""
    entry = read_manifest(index_dir).get("rows")
    if not entry:
        raise ValueError("the manifest has no rows key; run the rows command first")
    base = Path(index_dir)
    blob = (base / entry["name"]).read_bytes()
    if len(blob) % RECORD.itemsize:
        raise ValueError(f"{entry['name']} is not a whole number of {RECORD.itemsize}-byte records")
    taxa = {}
    for line in gzip.decompress((base / entry["taxa"]).read_bytes()).decode().splitlines():
        taxon, name, rows = line.split("\t")
        taxa[int(taxon)] = [name, int(rows)]
    return np.frombuffer(blob, dtype=RECORD), taxa


def next_row_id(index_dir) -> int:
    """First id past every row record and every index id: the max plus one, never the count,
    because a compact that dropped rows leaves the ids non-contiguous."""
    rec, _ = load_rows(index_dir)
    ids = _existing_ids(index_dir, read_manifest(index_dir))
    return max(len(rec), int(ids.max()) + 1 if len(ids) else 0)


def append_rows(
    index_dir, uuids, taxon_ids, taxon_names, observer_ids=None, *, start: int | None = None
) -> dict:
    """Append records for ids ``start``.. (default: the next record) and bump the taxon counts.

    New files get new hashed names and the manifest is written last; an empty batch changes
    nothing. A ``start`` past the last record pads the gap with zero records, one below it is
    refused (it would overwrite rows).
    """
    have, taxa = load_rows(index_dir)
    if not len(uuids) == len(taxon_ids) == len(taxon_names):
        raise ValueError("need one taxon id and name per uuid")
    start = len(have) if start is None else start
    if start < len(have):
        raise ValueError(f"start {start} would overwrite rows 0..{len(have) - 1}")
    if not len(uuids):
        return read_manifest(index_dir)["rows"]
    new = _records(uuids, taxon_ids, observer_ids)
    for taxon, name in zip(new["taxon"].tolist(), map(str, taxon_names), strict=True):
        taxa.setdefault(taxon, [name, 0])[0] = name
    for taxon, n in zip(*np.unique(new["taxon"], return_counts=True), strict=True):
        taxa[int(taxon)][1] += int(n)
    gap = np.zeros(start - len(have), dtype=RECORD)
    return _publish(index_dir, read_manifest(index_dir), np.concatenate([have, gap, new]), taxa)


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
