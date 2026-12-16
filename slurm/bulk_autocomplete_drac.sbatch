#!/bin/bash
#SBATCH --account=def-bengioy
#SBATCH --time=01:00:00
#SBATCH --requeue
# Submit CPU-only with afterany dependencies, including all registered GPU writers.
set -euo pipefail
umask 077
RUN="$(realpath "${1:?immutable bulk run root required}")"
module load StdEnv/2023 python/3.11
virtualenv --no-download "$SLURM_TMPDIR/autocomplete-env"
source "$SLURM_TMPDIR/autocomplete-env/bin/activate"
pip install --no-index --find-links="$RUN/backfill/wheels" \
    numpy pandas requests scipy 'pillow==11.1.0'
export PYTHONPATH="$RUN/backfill/src${PYTHONPATH:+:$PYTHONPATH}"
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-2}"
export OPENBLAS_NUM_THREADS="$OMP_NUM_THREADS"
export PYTHONUNBUFFERED=1
python -m what_to_id.bulk_autocomplete "$RUN"
