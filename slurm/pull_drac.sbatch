#!/bin/bash
#SBATCH --job-name=what-to-id-pull
#SBATCH --account=def-bengioy
#SBATCH --cpus-per-task=1
#SBATCH --mem=16G
#SBATCH --time=04:00:00

# Full pool pull on a cluster whose compute nodes reach iNaturalist (Fir, Nibi). The region
# comes from the environment (WHAT_TO_ID_PLACE_ID, WHAT_TO_ID_NOT_IN_PLACE). A pull cut short
# resumes from OUT.parts on the next submit, so submit it in 4 h chunks chained with
# --dependency=afterany (a chunk that hits the limit is the normal case). 4 h is about 4,100
# requests, and iNaturalist asks for under 10,000 a day, so a pool over that size spans days.
# Usage: sbatch --output=RUN/logs/pull-%j.log slurm/pull_drac.sbatch RUN D1 FREEZE OUT [inat args]
set -euo pipefail
RUN="$(realpath "${1:?run directory required}")"
D1="${2:?earliest observed_on required}"
FREEZE="${3:?freeze date required}"
OUT="${4:?output parquet required}"
shift 4
test -d "$RUN/src/what_to_id"
module load StdEnv/2023 gcc arrow python/3.11
virtualenv --no-download "$SLURM_TMPDIR/env"
# shellcheck source=/dev/null
source "$SLURM_TMPDIR/env/bin/activate"
pip install --no-index numpy pandas requests
export PYTHONPATH="$RUN/src${PYTHONPATH:+:$PYTHONPATH}" # keeps the arrow module's pyarrow
export PYTHONUNBUFFERED=1
printf 'place=%s not_in_place=%s freeze=%s\n' \
    "${WHAT_TO_ID_PLACE_ID:-7085}" "${WHAT_TO_ID_NOT_IN_PLACE:-}" "$FREEZE"
python -m what_to_id.inat --d1 "$D1" --freeze "$FREEZE" --out "$OUT" "$@"
