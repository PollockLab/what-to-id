#!/bin/bash
#SBATCH --job-name=what-to-id-chain
#SBATCH --account=def-bengioy
#SBATCH --cpus-per-task=1
#SBATCH --mem=16G
#SBATCH --time=00:30:00

# Drives a bulk run from the pool pull to the merged release files, one checked step per job, so
# nothing fans out behind a step that did not leave its output.
# Usage: sbatch --output=RUN/logs/chain-%j.log slurm/bulk_chain_drac.sbatch RUN D1 FREEZE [PHASE]
#   pull    (default) pool/pool.parquet missing: one more pull chunk a day on, then this again.
#           Present: cut the shards, stage shard task 0, then `stage`.
#   stage   photos/0.tar present: the rest of the staging array, encode task 0, then `encode`.
#   encode  results/shard-00000/vectors.npz present: the rest of the encode array, after staging,
#           then bulk_complete_drac.sbatch (audit, retries, merge, release files).
# The region comes from WHAT_TO_ID_PLACE_ID and WHAT_TO_ID_NOT_IN_PLACE, as in pull_drac.sbatch.
set -euo pipefail
RUN="$(realpath "${1:?run directory required}")"
D1="${2:?first observed date required}"
FREEZE="${3:?freeze date required}"
PHASE="${4:-pull}"
PER_TASK=16
POOL="$RUN/pool/pool.parquet"
MANIFEST="$RUN/bulk-inputs/manifest.json"
cd "$RUN"
module load StdEnv/2023 python/3.11

again() { # the next phase, once the jobs it checks have ended however they ended
    sbatch --parsable --dependency="afterany:$1" --output="$RUN/logs/chain-%j.log" \
        slurm/bulk_chain_drac.sbatch "$RUN" "$D1" "$FREEZE" "$2"
}
last() {
    python -c 'import json,sys; n=len(json.load(open(sys.argv[1]))["shards"]); print(-(-n // int(sys.argv[2])) - 1)' \
        "$MANIFEST" "$PER_TASK"
}
stage() { sbatch --parsable --output="$RUN/logs/stage-%A_%a.log" "$@" slurm/bulk_stage_drac.sbatch "$RUN" "$MANIFEST" "$PER_TASK"; }
encode() {
    sbatch --parsable --time=00:30:00 --output="$RUN/logs/%A_%a.out" "$@" \
        slurm/bulk_array_drac.sbatch "$RUN" "$MANIFEST" "$RUN/model" "$PER_TASK"
}

case "$PHASE" in
pull)
    if [ ! -s "$POOL" ]; then
        # shortcut: a fixed 20 h gap keeps the pull near iNaturalist's 10,000 requests a day
        job=$(sbatch --parsable --begin=now+20hours --output="$RUN/logs/pull-%j.log" \
            slurm/pull_drac.sbatch "$RUN" "$D1" "$FREEZE" "$POOL")
        echo "pool not finished: pull $job, then chain $(again "$job" pull)"
        exit 0
    fi
    if [ ! -s "$MANIFEST" ]; then
        module load StdEnv/2023 gcc arrow python/3.11
        virtualenv --no-download "$SLURM_TMPDIR/env"
        # shellcheck source=/dev/null
        source "$SLURM_TMPDIR/env/bin/activate"
        pip install --no-index numpy pandas requests
        export PYTHONPATH="$RUN/src${PYTHONPATH:+:$PYTHONPATH}"
        python -m what_to_id.bulk_embeddings prepare --pool "$POOL" --out "$RUN/bulk-inputs" --shard-size 1024
    fi
    job=$(stage --array=0)
    echo "staging task 0 is $job of 0-$(last), then chain $(again "$job" stage)"
    ;;
stage)
    test -s "$RUN/photos/0.tar" || { echo 'staging task 0 left no photos/0.tar: stopping' >&2; exit 1; }
    first=$(encode --array=0)
    rest=$first # a pool of one task has no rest to stage
    if [ "$(last)" -gt 0 ]; then rest=$(stage --array="1-$(last)%4"); fi
    echo "$rest" >"$RUN/logs/stage-array.job"
    echo "staging $rest, encode task 0 is $first, then chain $(again "$first" encode)"
    ;;
encode)
    # Task 0 exits 2 when photos stay unavailable, so its vectors are the test, not its exit code.
    test -s "$RUN/results/shard-00000/vectors.npz" || { echo 'encode task 0 left no vectors: stopping' >&2; exit 1; }
    after=""
    if [ "$(last)" -gt 0 ]; then
        rest=$(encode --array="1-$(last)%2" --dependency="afterany:$(cat "$RUN/logs/stage-array.job")")
        after="--dependency=afterany:$rest"
        echo "encode $rest"
    fi
    # shellcheck disable=SC2086
    echo "complete $(sbatch --parsable $after --output="$RUN/logs/complete-%j.log" slurm/bulk_complete_drac.sbatch "$RUN")"
    ;;
*)
    echo "unknown phase: $PHASE" >&2
    exit 2
    ;;
esac
