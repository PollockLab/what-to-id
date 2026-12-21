"""Assemble the day's embedding bundle from a base release and the atlas raw deltas.

The base release holds float16 `base_{group}.npz` files (keys `ids`, `E`), or a group split in
parts `base_{group}.0.npz`, `base_{group}.1.npz`, and `base_manifest.json`; the atlas job's
`raw-delta-*.npz` files (same keys, no group) add the
records embedded since. For each group in the pool the vectors of its ids are taken from the base,
then from the deltas in name order (a later file wins over an earlier one and over the base),
cast to float32 and renormalised, and packed with the frozen reference by `artifacts.pack_bundle`.

Pool rows with no vector anywhere are uncovered. They are listed in `uncovered.json` beside the
bundle and left out of its pool, but they are not excluded from the study: they enter on a later
day, once the atlas has embedded them. If a group's uncovered share exceeds --max-uncovered-share
the atlas is behind and the build fails; re-preparing on the cluster is the fallback. Rows created
within --grace-hours of the pool's newest row do not count: the pool is pulled after the atlas's
last run, so its newest records can not have a vector yet. With --open-pool (the map pool, which
the atlas embeds) rows outside it do not count either: they left Needs ID before the atlas reached
them, so no later day covers them. Rows created after the map pool's newest record still count, so a
map pool that stopped updating fails the build as before.

    python -m what_to_id.assemble_bundle --pool POOL.parquet --base DIR --deltas DIR \
      --reference-embeddings 'data/ref_sample_2026-09-11/emb_{group}_bioclip25.npz' --out BUNDLE \
      [--open-pool MAP_POOL.parquet]
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from what_to_id.artifacts import pack_bundle
from what_to_id.embed import save_embeddings
from what_to_id.manifest import sha256_file

BACKBONE = "bioclip25"


def _load_vectors(path: Path) -> tuple[np.ndarray, np.ndarray]:
    with np.load(path, allow_pickle=False) as z:
        ids, E = np.asarray(z["ids"], dtype=np.int64), np.asarray(z["E"])
    if ids.ndim != 1 or E.ndim != 2 or E.shape[0] != len(ids):
        raise ValueError(f"{path}: E shape {E.shape} does not match {len(ids)} ids")
    return ids, E


def _load_deltas(paths: list[Path]) -> tuple[np.ndarray, np.ndarray]:
    """All delta rows as (ids, float16 E), one row per id, the latest file's row kept."""
    parts = [_load_vectors(p) for p in paths]
    if not parts:
        return np.empty(0, dtype=np.int64), np.empty((0, 0), dtype=np.float16)
    ids = np.concatenate([p[0] for p in parts])
    E = np.concatenate([p[1] for p in parts])
    _, first_in_reverse = np.unique(ids[::-1], return_index=True)
    keep = np.sort(len(ids) - 1 - first_in_reverse)
    return ids[keep], E[keep]


def _rows(scratch: Path) -> np.ndarray:
    """The scratch matrix, mapped anew by each block so its pages stay out of RSS."""
    return np.load(scratch, mmap_mode="r+")


def _fill(scratch, have, pool_ids, ids, E, source) -> None:
    """Write the rows of E whose id is in the sorted pool_ids into scratch; mark them in have."""
    if not len(ids):
        return
    if E.shape[1] != _rows(scratch).shape[1]:
        raise ValueError(f"{source}: {E.shape[1]} dimensions, expected {_rows(scratch).shape[1]}")
    at = np.minimum(np.searchsorted(pool_ids, ids), len(pool_ids) - 1)
    hit = pool_ids[at] == ids
    rows, at = np.flatnonzero(hit), at[hit]
    for s in range(0, len(rows), 8192):  # in blocks: E[hit] at once copies a whole base part
        _rows(scratch)[at[s : s + 8192]] = E[rows[s : s + 8192]]
    have[at] = True


def _normalise(scratch: Path, n: int, group: str) -> None:
    for start in range(0, n, 8192):
        rows = _rows(scratch)[start : min(start + 8192, n)]
        norms = np.linalg.norm(rows, axis=1, keepdims=True)
        if not (np.isfinite(rows).all() and (norms > 0).all()):
            raise ValueError(f"{group}: vectors must be finite and nonzero")
        rows /= norms


def assemble(
    pool_path: Path,
    base: Path,
    deltas: Path,
    reference: str,
    out: Path,
    max_uncovered_share: float = 0.01,
    grace_hours: float = 48,
    open_pool: Path | None = None,
) -> dict[str, int]:
    """Pack the bundle at `out`; return the uncovered count per group."""
    pool = pd.read_parquet(pool_path)
    if not pool["id"].is_unique:
        raise ValueError(f"{pool_path}: duplicate ids")
    manifest = base / "base_manifest.json"
    delta_files = sorted(deltas.glob("raw-delta-*.npz"), key=lambda p: p.name)
    delta_ids, delta_E = _load_deltas(delta_files)
    out.parent.mkdir(parents=True, exist_ok=True)
    uncovered: dict[str, list[int]] = {}
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".assemble-") as tmp:
        candidates = Path(tmp) / "candidates"
        for group, rows in pool.dropna(subset=["iconic_taxon"]).groupby("iconic_taxon"):
            rows = rows.sort_values("id")
            pool_ids = rows["id"].to_numpy(dtype=np.int64)
            base_files = [
                *base.glob(f"base_{group}.npz"),
                *sorted(base.glob(f"base_{group}.*.npz")),
            ]
            scratch = Path(tmp) / f"vectors_{group}.npy"
            have = np.zeros(len(rows), dtype=bool)
            for source in (*base_files, None):  # one base part in memory at a time; deltas last
                ids, E = _load_vectors(source) if source else (delta_ids, delta_E)
                if not scratch.exists():
                    # on disk, not in RAM: the whole group is N x dim float32
                    np.lib.format.open_memmap(
                        scratch, mode="w+", dtype=np.float32, shape=(len(rows), E.shape[1])
                    ).flush()
                _fill(scratch, have, pool_ids, ids, E, source or "raw deltas")
                del ids, E
            uncovered[group] = pool_ids[~have].tolist()
            if not have.any():
                scratch.unlink()
                continue
            kept = np.flatnonzero(have)
            for s in range(0, len(kept), 8192):  # compact in place: never a second float32 copy
                chunk = kept[s : s + 8192]
                vectors = _rows(scratch)
                vectors[s : s + len(chunk)] = vectors[chunk]
            _normalise(scratch, len(kept), group)
            rows = rows[have]
            save_embeddings(
                candidates / f"emb_{group}_{BACKBONE}.npz",
                ids=rows["id"].to_numpy(),
                E=(scratch, len(kept)),
                lat=rows["lat"].to_numpy(dtype=float),
                lon=rows["lon"].to_numpy(dtype=float),
                backbone=BACKBONE,
                emb_device="assembled",
                failed_ids=[],
            )
            scratch.unlink()
        gone = {i for ids in uncovered.values() for i in ids}
        report = {
            "schema_version": 1,
            "ids": sorted(gone),
            "by_group": {g: len(ids) for g, ids in uncovered.items() if ids},
        }
        (out.parent / "uncovered.json").write_text(json.dumps(report) + "\n")
        sizes = pool.groupby("iconic_taxon").size()
        created = pd.to_datetime(pool.set_index("id")["created_at"], utc=True)
        old = created < created.max() - pd.Timedelta(hours=grace_hours)
        if open_pool is not None:
            known = pd.read_parquet(open_pool, columns=["id", "created_at"])
            # rows past the map pool's newest record still count, so a stalled map update fails
            horizon = pd.to_datetime(known["created_at"], utc=True).max()
            old &= old.index.isin(known["id"]) | (created > horizon)
        for group, ids in uncovered.items():
            late = int(old.reindex(ids).sum())
            if late / sizes[group] > max_uncovered_share:
                raise SystemExit(
                    f"assemble_bundle: {group} has {late} of {sizes[group]} pool rows older than "
                    f"{grace_hours:g} h without an embedding ({late / sizes[group]:.2%} > "
                    f"{max_uncovered_share:.2%}); the atlas is behind, re-prepare on the cluster"
                )
        covered = Path(tmp) / "pool.parquet"
        pool[~pool["id"].isin(gone)].to_parquet(covered, index=False)
        preparation = Path(tmp) / "preparation.json"
        preparation.write_text(
            json.dumps(
                {
                    "source": "assemble_bundle",
                    "backbone": BACKBONE,
                    "base_manifest_sha256": sha256_file(manifest),
                    "deltas": {p.name: sha256_file(p) for p in delta_files},
                },
                indent=1,
                sort_keys=True,
            )
        )
        pack_bundle(
            covered,
            str(candidates / f"emb_{{group}}_{BACKBONE}.npz"),
            reference,
            out,
            preparation=preparation,
            move_embeddings=True,
        )
    return {g: len(ids) for g, ids in uncovered.items()}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    for flag in ("pool", "base", "deltas", "reference-embeddings", "out"):
        ap.add_argument("--" + flag, required=True)
    ap.add_argument("--max-uncovered-share", type=float, default=0.01)
    ap.add_argument("--grace-hours", type=float, default=48)
    ap.add_argument("--open-pool", type=Path, help="map pool; rows outside it never fail the build")
    a = ap.parse_args(argv)
    try:
        assemble(
            Path(a.pool),
            Path(a.base),
            Path(a.deltas),
            a.reference_embeddings,
            Path(a.out),
            a.max_uncovered_share,
            a.grace_hours,
            a.open_pool,
        )
    except (OSError, ValueError, KeyError) as exc:
        ap.exit(1, f"assemble_bundle: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
