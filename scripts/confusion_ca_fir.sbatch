#!/usr/bin/env bash
# Manual Fir job: the national confused pairs tables, as confusion_fir.sbatch does for BC. CPU only.
# SBATCH_ACCOUNT=def-xxx sbatch --output=RUN/slurm-%j.out scripts/confusion_ca_fir.sbatch RUN    (from the repo root)
#SBATCH --time=03:00:00
#SBATCH --mem=64G
#SBATCH --cpus-per-task=8
#SBATCH --job-name=confusion-ca-fir
#
# RUN holds, from the laptop:
#   pool.parquet     the national map pool (scripts/seed_map_pool.py, as map.yml's canada-map job), ranks filled
#   atlas/           manifest.json and the taxa-* files of `python -m what_to_id.atlas_taxa build` on that pool
# The job downloads the Canada base release ($BASE_TAG, the EMBEDDING_RELEASE_CA variable) and the raw deltas
# on atlas-state-ca into RUN/vectors, writes RUN/E.npy (float16, unit rows) and RUN/ids.npy, a later delta winning
# over the base as in assemble_bundle, then runs the fir subcommand, which writes the tables into RUN/atlas.
# Each step is skipped when its output exists; without the taxa files it stops after E.npy.
set -euo pipefail
RUN="$(realpath "${1:?run directory required}")"
BASE_TAG=${BASE_TAG:-embedding-base-ca-2026-12-21}
module purge; module load StdEnv/2023 python/3.11 arrow/17.0.0
virtualenv --no-download "$SLURM_TMPDIR/env"; source "$SLURM_TMPDIR/env/bin/activate"
pip install --no-index -q numpy pandas
export PYTHONPATH=src${PYTHONPATH:+:$PYTHONPATH} OMP_NUM_THREADS=${SLURM_CPUS_PER_TASK:-8} PYTHONUNBUFFERED=1
if [ ! -s "$RUN/ids.npy" ]; then
  python - "$RUN" "$BASE_TAG" <<'PY'
import hashlib, json, sys, urllib.request
from pathlib import Path
import numpy as np

run, tag = Path(sys.argv[1]), sys.argv[2]
rel = "https://github.com/PollockLab/what-to-id/releases/download"
vec = run / "vectors"
vec.mkdir(exist_ok=True)

def get(url, path, sha=None):
    if not path.exists():
        urllib.request.urlretrieve(url, path.with_suffix(".part"))
        path.with_suffix(".part").rename(path)
    if sha and hashlib.sha256(path.read_bytes()).hexdigest() != sha:
        raise SystemExit(f"{path.name}: sha256 mismatch")

get(f"{rel}/{tag}/base_manifest.json", vec / "base_manifest.json")
files = []
for g in json.loads((vec / "base_manifest.json").read_text())["files"].values():
    files += g.get("parts", [g])
for f in files:
    get(f"{rel}/{tag}/{f['file']}", vec / f["file"], f["sha256"])
api = "https://api.github.com/repos/PollockLab/what-to-id/releases/tags/atlas-state-ca"
deltas = sorted(a["name"] for a in json.load(urllib.request.urlopen(api))["assets"]
                if a["name"].startswith("raw-delta-"))
for name in deltas:
    get(f"{rel}/atlas-state-ca/{name}", vec / name)
paths = [vec / f["file"] for f in files] + [vec / n for n in deltas]
parts = []
for p in paths:
    with np.load(p, allow_pickle=False) as z:
        parts.append((z["ids"].astype(np.int64), z["E"]))
ids = np.concatenate([i for i, _ in parts])
E = np.concatenate([e.astype(np.float16) for _, e in parts])
del parts
# later wins: the first occurrence in the reversed order
_, first = np.unique(ids[::-1], return_index=True)
keep = np.sort(len(ids) - 1 - first)
out = np.lib.format.open_memmap(run / "E.npy.part", "w+", np.float16, (len(keep), E.shape[1]))
step = 1 << 18
for s in range(0, len(keep), step):
    x = E[keep[s : s + step]].astype(np.float32)
    out[s : s + len(x)] = x / np.linalg.norm(x, axis=1, keepdims=True).clip(1e-12)
out.flush()
(run / "E.npy.part").rename(run / "E.npy")
np.save(run / "ids.npy", ids[keep])
print(f"{len(keep):,} vectors from {len(files)} base parts and {len(deltas)} deltas ({len(ids) - len(keep):,} replaced)")
PY
fi
if ! ls "$RUN"/atlas/taxa-*.f16 >/dev/null 2>&1; then echo "no taxa files in $RUN/atlas; stopping after the vectors"; exit 0; fi
/usr/bin/time -v python -m what_to_id.confusion fir \
  --emb "$RUN/E.npy" --ids "$RUN/ids.npy" --pool "$RUN/pool.parquet" \
  --taxa-names "$(ls "$RUN"/atlas/taxa-*.tsv.gz)" --taxa-vectors "$(ls "$RUN"/atlas/taxa-*.f16)" \
  --atlas-dir "$RUN/atlas" 2>&1 | grep -vE "^\s+(Page|Socket|Signals|Swaps|File system|Average|Exit|Voluntary|Involuntary|Minor|Major|Percent|System|User time|Command)"
