"""Measure one taxon group shard of the daily build at a chosen size: peak RSS, wall time, disk.

Writes a synthetic one-group pool and its float16 base parts, a raw delta and a reference sample
under --work, then runs what a daily-ca shard job runs after its downloads: the bundle assembly
of `scripts/daily.sh fetch-embeddings`, and `scripts/daily.sh build` (OFFLINE=1, with only the
where-to-blitz checkout check stubbed). Each step runs under `/usr/bin/time -l` on 4 threads while
the size of --work is sampled. The last lines are content hashes of the bundle and of the served
lists, to compare two code versions on the same --rows and --seed (--repo picks the code).

    python scripts/bench_shard.py --rows 250000 --work /tmp/shard-bench
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pandas as pd

DIM, LATENT, PART_ROWS = 1024, 64, 500_000
CELLS = [
    [49.0, -123.0, 0.5, 0.0, 0.1, 0.5, 0.0, 10.0, 3],
    [49.0, -122.5, 0.9, 0.2, 0.3, 0.9, 0.1, 20, 5],
]
THREADS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")


def make_inputs(work: Path, rows: int, group: str, seed: int) -> None:
    """Vectors shaped like the 2026-09-11 BioCLIP 2.5 sample: a shared mean direction of norm
    about 0.58 and clustered variation in about 64 dimensions."""
    rng = np.random.default_rng(seed)
    down = work / "download"
    for d in ("base", "deltas", "reference", "open"):
        (down / d).mkdir(parents=True)
    ids = np.sort(rng.choice(np.arange(10**8, 10**8 + 4 * rows), rows, replace=False))
    created = pd.Timestamp("2026-06-01", tz="UTC") + pd.to_timedelta(
        np.linspace(0, 200 * 86400, rows).astype(np.int64), unit="s"
    )
    pool = pd.DataFrame(
        {
            "id": ids,
            "created_at": created.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
            "observed_on": created.strftime("%Y-%m-%d"),
            "lat": 49.0 + rng.uniform(-0.05, 0.05, rows),
            "lon": np.where(rng.random(rows) < 0.5, -123.0, -122.5)
            + rng.uniform(-0.05, 0.05, rows),
            "iconic_taxon": group,
            "taxon_id": pd.array(rng.integers(1, 50_000, rows), dtype="Int64"),
            "taxon_name": "Taxon name",
            "rank": "genus",
            "user_id": pd.array(rng.integers(1, 100_000, rows), dtype="Int64"),
            "ident_count": 0,
            "agree": 0,
            "photo_url": [
                f"https://inaturalist-open-data.s3.amazonaws.com/photos/{i}/medium.jpg" for i in ids
            ],
        }
    )
    (work / "state").mkdir()
    pool.to_parquet(work / "state" / "pool.parquet", index=False)
    pool[["id", "created_at"]].to_parquet(down / "open" / "pool.parquet", index=False)

    basis = np.linalg.qr(rng.normal(size=(DIM, LATENT + 1)))[0].astype(np.float32)
    centres = rng.normal(size=(2000, LATENT)).astype(np.float32)
    weights = 1.0 / np.arange(1, len(centres) + 1)

    def vectors(n: int) -> np.ndarray:
        latent = centres[rng.choice(len(centres), n, p=weights / weights.sum())]
        latent = (latent + rng.normal(size=latent.shape).astype(np.float32)) * 0.072
        E = 0.58 * basis[:, 0] + latent @ basis[:, 1:].T
        return (E / np.linalg.norm(E, axis=1, keepdims=True)).astype(np.float16)

    in_base = rows - rows // 100  # the newest 1% come from the atlas raw delta
    for part, start in enumerate(range(0, in_base, PART_ROWS)):
        part_ids = ids[start : min(start + PART_ROWS, in_base)]
        np.savez(down / "base" / f"base_{group}.{part}.npz", ids=part_ids, E=vectors(len(part_ids)))
    (down / "base" / "base_manifest.json").write_text('{"files": {}}')
    np.savez(
        down / "deltas" / "raw-delta-20261218.npz", ids=ids[in_base:], E=vectors(rows - in_base)
    )
    reference = vectors(1000).astype(np.float32)
    np.savez(
        down / "reference" / f"emb_{group}_bioclip25.npz",
        ids=np.arange(1000),
        E=reference / np.linalg.norm(reference, axis=1, keepdims=True),
        backbone="bioclip25",
    )
    webapp = work / "ca"
    webapp.mkdir()
    for g in (group, "All_biodiversity"):
        (webapp / f"webapp_data_{g}.json").write_text(json.dumps({g: CELLS}))
    (webapp / "provenance.json").write_text('{"manifest_hash": "synthetic"}')


def du(path: Path) -> int:
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            with contextlib.suppress(OSError):  # a file moved or deleted while walking
                total += os.lstat(os.path.join(root, f)).st_blocks * 512
    return total


def timed(name: str, cmd: list[str], env: dict[str, str], work: Path, cwd: Path) -> None:
    peak_disk, done = [du(work)], threading.Event()

    def sample() -> None:
        while not done.wait(1.0):
            peak_disk[0] = max(peak_disk[0], du(work))

    sampler = threading.Thread(target=sample)
    sampler.start()
    start = time.monotonic()
    run = subprocess.run(
        ["/usr/bin/time", "-l", *cmd], env=env, cwd=cwd, stderr=subprocess.PIPE, text=True
    )
    wall = time.monotonic() - start
    done.set()
    sampler.join()
    if run.returncode:
        sys.exit(f"{name} failed:\n{run.stderr[-4000:]}")
    rss = int(re.search(r"(\d+)\s+maximum resident set size", run.stderr).group(1))
    (work / f"{name}.log").write_text(run.stderr)
    disk = peak_disk[0] / 1e9
    print(
        f"{name}: wall {wall:.0f} s, peak RSS {rss / 1e9:.2f} GB, peak disk {disk:.2f} GB",
        flush=True,
    )


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--rows", type=int, required=True)
    ap.add_argument("--work", type=Path, required=True, help="fresh directory; holds every file")
    ap.add_argument("--group", default="Plantae")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument(
        "--repo", type=Path, default=Path(__file__).resolve().parents[1], help="code to measure"
    )
    ap.add_argument("--steps", default="fetch-embeddings,build")
    a = ap.parse_args()
    work, down = a.work.resolve(), a.work.resolve() / "download"
    if not work.exists():
        work.mkdir(parents=True)
        make_inputs(work, a.rows, a.group, a.seed)
        print(f"inputs: {du(work) / 1e9:.2f} GB", flush=True)
    from what_to_id.manifest import WHERE_TO_BLITZ_REF

    (work / "bin").mkdir(exist_ok=True)
    (work / "tmp").mkdir(exist_ok=True)
    git = work / "bin" / "git"  # daily.sh asks git only for the where-to-blitz checkout's commit
    git.write_text(f"#!/bin/sh\necho {WHERE_TO_BLITZ_REF.split('@')[1]}\n")
    git.chmod(0o755)
    env = {
        **os.environ,
        **dict.fromkeys(THREADS, "4"),
        "PATH": f"{work / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "PYTHONPATH": str(a.repo / "src"),
        "PYTHON": sys.executable,
        "TMPDIR": str(work / "tmp"),
        "STATE_DIR": str(work / "state"),
        "OUT_DIR": str(work / "out"),
        "EMBEDDING_BUNDLE": str(work / "bundle"),
        "SHARD_GROUPS": a.group,
        "TODAY": "2026-12-18",
        "BLITZ_D1": "2026-11-01",
        "OFFLINE": "1",
        "WTB_DIR": str(work / "ca"),
        "WHAT_TO_ID_KEY": "ab" * 32,
        "ARMS": "recency,gap_first,similarity,novelty",
    }
    steps = a.steps.split(",")
    if "fetch-embeddings" in steps:
        assemble = [
            sys.executable,
            "-m",
            "what_to_id.assemble_bundle",
            "--pool",
            str(work / "state" / "pool.parquet"),
        ]
        for flag, value in (
            ("base", down / "base"),
            ("deltas", down / "deltas"),
            ("reference-embeddings", down / "reference" / "emb_{group}_bioclip25.npz"),
            ("out", work / "bundle"),
            ("open-pool", down / "open" / "pool.parquet"),
        ):
            assemble += ["--" + flag, str(value)]
        timed("fetch-embeddings", assemble, env, work, a.repo)
        shutil.rmtree(down)  # as fetch_embeddings does, to keep runner disk for the build
    if "build" in steps:
        timed("build", ["bash", "scripts/daily.sh", "build"], env, work, a.repo)
        lists = pd.read_parquet(work / "out" / "final" / "batches.parquet")
        print("lists", hashlib.sha256(lists.to_csv(index=False).encode()).hexdigest()[:16])
        print("served", sha(work / "state" / "served.parquet"))
    print("bundle", sha(work / "bundle" / f"embeddings_{a.group}.npz"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
