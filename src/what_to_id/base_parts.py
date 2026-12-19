"""Publish encoded vectors as the float16 base release that `assemble_bundle` reads.

Each source is an npz with keys `ids`, `E` (an `emb_{group}_*.npz` or any encode output) or a
directory holding `ids.npy` and `E.npy` (the bulk completion's `completed/`). Rows are assigned to
groups by the pool's `iconic_taxon` and ids outside the pool are dropped. A group becomes
`base_{group}.npz`, or `base_{group}.N.npz` parts when one file would pass --max-bytes (GitHub
release assets stop near 2 GB). `base_manifest.json` records rows, bytes and sha256 per file, and
the pool ids a group still lacks.

    python -m what_to_id.base_parts --pool POOL.parquet --src completed --out BASE \
      [--max-bytes 1.2e9] [--source TEXT] [--pool-filter TEXT] [--reference TEXT]

With --emb the sources are a reference sample instead: each group is written whole as the
float32 `emb_{group}_bioclip25.npz` that `embed` writes, with the pool's coordinates.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from what_to_id.assemble_bundle import BACKBONE
from what_to_id.assign import UNKNOWN_GROUP
from what_to_id.embed import emb_cache_path, save_embeddings
from what_to_id.manifest import sha256_file

NPZ_OVERHEAD = 4096  # zip headers and array headers around the payload


def _load(src: Path) -> tuple[np.ndarray, np.ndarray]:
    if src.is_dir():
        ids, E = np.load(src / "ids.npy", allow_pickle=False), np.load(src / "E.npy")
    else:
        with np.load(src, allow_pickle=False) as z:
            ids, E = z["ids"], z["E"]
    ids = np.asarray(ids, dtype=np.int64)
    if ids.ndim != 1 or E.ndim != 2 or E.shape[0] != len(ids):
        raise ValueError(f"{src}: E shape {E.shape} does not match {len(ids)} ids")
    return ids, E


def _write(path: Path, ids: np.ndarray, E: np.ndarray) -> dict:
    np.savez(path, ids=ids, E=E)
    return {
        "file": path.name,
        "rows": len(ids),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }


def build(
    pool_path: Path,
    sources: list[Path],
    out: Path,
    max_bytes: float = 1.2e9,
    source: str = "",
    pool_filter: str = "",
    reference: str = "",
) -> dict:
    """Write the base files and manifest under `out`; return the manifest."""
    # Records with no taxon group get the name their shard serves them under.
    pool = pd.read_parquet(pool_path, columns=["id", "iconic_taxon"]).fillna(UNKNOWN_GROUP)
    parts = [_load(s) for s in sources]
    if not parts:
        raise ValueError("no sources")
    ids = np.concatenate([p[0] for p in parts])
    E = np.concatenate([p[1] for p in parts])
    if len(np.unique(ids)) != len(ids):
        raise ValueError("duplicate ids across sources")
    row_bytes = E.shape[1] * 2 + 8
    per_part = int((max_bytes - NPZ_OVERHEAD) // row_bytes)
    if per_part < 1:
        raise ValueError(f"--max-bytes {max_bytes:g} cannot hold one row of {row_bytes} bytes")
    out.mkdir(parents=True, exist_ok=True)
    files: dict[str, dict] = {}
    for group, rows in pool.groupby("iconic_taxon"):
        pool_ids = np.sort(rows["id"].to_numpy(dtype=np.int64))
        keep = np.flatnonzero(np.isin(ids, pool_ids))
        keep = keep[np.argsort(ids[keep])]
        g_ids, g_E = ids[keep], E[keep].astype(np.float16)
        entry: dict = {"missing_from_base": int(len(pool_ids) - len(g_ids))}
        if len(g_ids) <= per_part:
            entry |= _write(out / f"base_{group}.npz", g_ids, g_E)
        else:
            written = [
                _write(
                    out / f"base_{group}.{n}.npz", g_ids[s : s + per_part], g_E[s : s + per_part]
                )
                for n, s in enumerate(range(0, len(g_ids), per_part))
            ]
            entry |= {"rows": len(g_ids), "parts": written}
        files[str(group)] = entry
    manifest = {
        "schema_version": 1,
        "dtype": "float16",
        "model": BACKBONE,
        "pool_filter": pool_filter,
        "source": source,
        "source_ids_sha256": hashlib.sha256(np.sort(ids).tobytes()).hexdigest(),
        "files": files,
        "reference": reference,
    }
    (out / "base_manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True))
    return manifest


def reference_files(pool_path: Path, sources: list[Path], out: Path) -> dict[str, int]:
    """Write one `emb_{group}_bioclip25.npz` per pool group under `out`; return rows per group."""
    pool = pd.read_parquet(pool_path, columns=["id", "iconic_taxon", "lat", "lon"])
    pool = pool.dropna(subset=["iconic_taxon"]).set_index("id")
    rows: dict[str, int] = {}
    for src in sources:
        ids, E = _load(src)
        for group, members in pool.groupby("iconic_taxon"):
            keep = np.flatnonzero(np.isin(ids, members.index))
            keep = keep[np.argsort(ids[keep])]
            if str(group) in rows and len(keep):
                raise ValueError(f"{group} is in more than one source")
            if not len(keep):
                continue
            at = members.loc[ids[keep]]
            save_embeddings(
                emb_cache_path(out, group, BACKBONE),
                ids=ids[keep],
                E=E[keep],
                lat=at["lat"].to_numpy(),
                lon=at["lon"].to_numpy(),
                backbone=BACKBONE,
                emb_device="cuda",
                failed_ids=sorted(set(members.index) - set(ids[keep].tolist())),
            )
            rows[str(group)] = len(keep)
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--pool", type=Path, required=True)
    ap.add_argument("--src", type=Path, nargs="+", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--max-bytes", type=float, default=1.2e9)
    for flag in ("source", "pool-filter", "reference"):
        ap.add_argument("--" + flag, default="")
    ap.add_argument("--emb", action="store_true", help="write reference emb_ files instead")
    a = ap.parse_args(argv)
    try:
        if a.emb:
            print(json.dumps(reference_files(a.pool, a.src, a.out)))
            return 0
        build(a.pool, a.src, a.out, a.max_bytes, a.source, a.pool_filter, a.reference)
    except (OSError, ValueError, KeyError) as exc:
        ap.exit(1, f"base_parts: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
