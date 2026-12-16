#!/bin/bash
#SBATCH --job-name=what-to-id-complete
#SBATCH --account=def-bengioy
#SBATCH --cpus-per-task=2
#SBATCH --mem=64G
#SBATCH --time=03:00:00

# Audits the encode results, retries the array tasks the audit names (twice at most), then merges
# the vectors into RUN/completed and writes the release files: the float16 base parts in RUN/base,
# or with BULK_AS_REFERENCE=1 the reference sample's emb_ files in RUN/reference-embeddings.
# Usage: sbatch --output=RUN/logs/complete-%j.log slurm/bulk_complete_drac.sbatch RUN
# RUN/bulk-gate.json holds the checks to read before publishing; this job does not publish.
# Reference sample: a second run directory whose pool is the newest Research Grade rows, through
# the same chain with BULK_AS_REFERENCE=1 exported:
#   P=$(sbatch --parsable --output=REF/logs/pull-%j.log slurm/pull_drac.sbatch REF D1 FREEZE \
#       REF/pool/pool.parquet --quality research --cap-pages 5)   # 1,000 per taxon group
#   BULK_AS_REFERENCE=1 sbatch --dependency=afterany:$P --output=REF/logs/chain-%j.log \
#       slurm/bulk_chain_drac.sbatch REF D1 FREEZE
set -euo pipefail
RUN="$(realpath "${1:?run directory required}")"
MANIFEST="$RUN/bulk-inputs/manifest.json"
SOURCE="$RUN/src/what_to_id"
PER_TASK=16
cd "$RUN"
module load StdEnv/2023 gcc arrow python/3.11
virtualenv --no-download "$SLURM_TMPDIR/env"
# shellcheck source=/dev/null
source "$SLURM_TMPDIR/env/bin/activate"
pip install --no-index --find-links="$RUN/wheels" numpy pandas requests
export PYTHONPATH="$RUN/src${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONUNBUFFERED=1

if [ ! -s "$SOURCE/runtime-identity.json" ]; then
    # The audit holds every shard to one runtime: the packages the first encode job froze.
    python - "$SOURCE/runtime-identity.json" "$RUN"/logs/environment-*.txt <<'PY'
import json
import sys

want = {"torch", "torchvision", "open_clip_torch", "pillow", "numpy"}
found = {}
for line in open(sys.argv[2]):
    name, _, version = line.strip().partition("==")
    name = name.lower().replace("-", "_")
    if name in want and version:
        found[name] = version
if set(found) != want:
    sys.exit(f"environment freeze lacks {sorted(want - set(found))}")
json.dump({"device": "cuda", "packages": found}, open(sys.argv[1], "w"), indent=2)
PY
fi

status=0
python -m what_to_id.bulk_completion --manifest "$MANIFEST" --results "$RUN/results" \
    --photos "$RUN/photos" --source "$SOURCE" --audit-only --out "$RUN/logs/completion-audit.json" || status=$?
if [ "$status" = 2 ]; then
    tries=$(cat "$RUN/logs/complete-tries" 2>/dev/null || echo 0)
    tasks=$(python -c 'import json,sys; print(",".join(map(str, json.load(open(sys.argv[1]))["retry_tasks"])))' \
        "$RUN/logs/completion-audit.json")
    if [ "$tries" -ge 2 ]; then
        echo "tasks $tasks still need a retry after $tries rounds: stopping" >&2
        exit 1
    fi
    echo $((tries + 1)) >"$RUN/logs/complete-tries"
    staged=$(sbatch --parsable --array="$tasks%4" --output="$RUN/logs/stage-%A_%a.log" \
        slurm/bulk_stage_drac.sbatch "$RUN" "$MANIFEST" "$PER_TASK")
    encoded=$(sbatch --parsable --array="$tasks%2" --time=00:30:00 --dependency="afterany:$staged" \
        --output="$RUN/logs/%A_%a.out" slurm/bulk_array_drac.sbatch "$RUN" "$MANIFEST" "$RUN/model" "$PER_TASK")
    again=$(sbatch --parsable --dependency="afterany:$encoded" --output="$RUN/logs/complete-%j.log" \
        slurm/bulk_complete_drac.sbatch "$RUN")
    echo "retry round $((tries + 1)) for tasks $tasks: stage $staged, encode $encoded, then complete $again"
    exit 0
fi
[ "$status" = 0 ] || { echo "audit is blocked, see logs/completion-audit.json" >&2; exit 1; }

python -m what_to_id.bulk_completion --manifest "$MANIFEST" --results "$RUN/results" \
    --photos "$RUN/photos" --source "$SOURCE" --out "$RUN/completed"
if [ "${BULK_AS_REFERENCE:-}" = 1 ]; then
    python -m what_to_id.base_parts --pool "$RUN/pool/pool.parquet" --src "$RUN/completed" \
        --out "$RUN/reference-embeddings" --emb
else
    python -m what_to_id.base_parts --pool "$RUN/pool/pool.parquet" --src "$RUN/completed" --out "$RUN/base" \
        --source "Fir H100 bulk encode, $(basename "$RUN")" \
        --pool-filter "place ${WHAT_TO_ID_PLACE_ID:-7085} not_in_place ${WHAT_TO_ID_NOT_IN_PLACE:-none}"
fi

python - "$RUN" <<'PY'
import json
import sys
from pathlib import Path

import numpy as np

run = Path(sys.argv[1])
done = json.loads((run / "completed/COMPLETE.json").read_text())
E = np.load(run / "completed/E.npy", mmap_mode="r")
norms = np.linalg.norm(np.asarray(E[:: max(1, len(E) // 100_000)], dtype=np.float64), axis=1)
share = done["unavailable_count"] / max(1, done["target_count"])
gate = {
    "target": done["target_count"],
    "encoded": done["encoded_count"],
    "unavailable": done["unavailable_count"],
    "unavailable_share": share,
    "unavailable_under_1_percent": share < 0.01,
    "every_row_accounted": done["encoded_count"] + done["unavailable_count"] == done["target_count"],
    "norm_min": float(norms.min()) if len(norms) else None,
    "norm_max": float(norms.max()) if len(norms) else None,
    "unit_norm": bool(len(norms) and np.allclose(norms, 1, atol=1e-4)),
}
manifest = run / "base/base_manifest.json"
if manifest.exists():
    gate["missing_from_base"] = {
        g: f["missing_from_base"] for g, f in json.loads(manifest.read_text())["files"].items()
    }
(run / "bulk-gate.json").write_text(json.dumps(gate, indent=1))
print(json.dumps(gate, indent=1))
PY
