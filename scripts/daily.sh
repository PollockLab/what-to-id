#!/usr/bin/env bash
# One daily build of the study data Identify serves (study.json). GitHub Actions (.github/workflows/daily.yml) runs
# exactly these steps, and so can a laptop:
#
#   scripts/daily.sh pull    when the release holds no pool yet (or FULL_PULL=true), pull the
#                            whole pool and upload it; it takes hours, so it runs as its own job
#   scripts/daily.sh fetch   download the pool and served log from the pool-state release
#   scripts/daily.sh build   load the prepared pool, build, drop identified records, rebuild,
#                            keep the day's pool and build record, check for leaks, replay
#   scripts/daily.sh save    upload the state and study.json back to the release
#
# A pool too large for one runner builds in shards. SHARD_GROUPS (a comma list of taxon groups,
# e.g. Plantae or Aves,Mammalia) restricts fetch-embeddings and build to those groups' records and
# leaves the shard's public files in $OUT/shard; a shard does not update the pool, so every
# shard starts from the same one:
#
#   scripts/daily.sh update    pull the records created since the pool's newest, once, before the shards
#   scripts/daily.sh publish-pool   upload the updated pool, so every shard fetches the same one
#   scripts/daily.sh combine   join the shards in SHARD_DIRS (each a shard's $OUT/shard) into the
#                              one build's state and study.json, for save
#
# build needs WHAT_TO_ID_KEY (the private list key) and WTB_DIR (where-to-blitz's
# cluster_results/ca, checked out at the commit in what_to_id.manifest.WHERE_TO_BLITZ_REF).
# OFFLINE=1 skips the two iNaturalist calls, to rehearse the rest on a saved pool.
# Nothing here may print the key or anything that maps list letters to lists.
set -euo pipefail
cd "$(dirname "$0")/.."

STATE=${STATE_DIR:-state}
OUT=${OUT_DIR:-out}
TODAY=${TODAY:-$(date -u +%F)}
D1=${D1:-2025-01-01}
STATE_TAG=${STATE_TAG:-pool-state}
MAX_BATCHES=${MAX_BATCHES:-20}
ARMS=${ARMS:-recency,gap_first,similarity,novelty}
EMBEDDING_BUNDLE=${EMBEDDING_BUNDLE:-data/embedding-bundle}
PY=${PYTHON:-python}
export PYTHONPATH="src${PYTHONPATH:+:$PYTHONPATH}"

die() {
  echo "daily: $*" >&2
  exit 1
}

state_release_exists() {
  local response
  if response=$(gh api --include --silent "repos/$1/releases/tags/$STATE_TAG" 2>&1); then
    return 0
  fi
  if grep -Eq '^HTTP/[0-9.]+ 404([[:space:]]|$)' <<<"$response"; then
    return 1
  fi
  die "cannot read $1 release $STATE_TAG; refusing to assume this is the first build"
}

fetch() {
  local state_repo=${STATE_REPO:-${GITHUB_REPOSITORY:-PollockLab/what-to-id}}
  mkdir -p "$STATE"
  if ! state_release_exists "$state_repo"; then
    echo "no $STATE_TAG release yet: the first build pulls the whole pool"
    return
  fi
  local assets
  assets=$(gh release view "$STATE_TAG" --repo "$state_repo" --json assets --jq '.assets[].name')
  for f in pool.parquet served.parquet bundle-eligibility.json taxon_status.parquet; do
    if grep -qx "$f" <<<"$assets"; then
      gh release download "$STATE_TAG" --repo "$state_repo" -D "$STATE" -p "$f" --clobber
    fi
  done
  if grep -q '^build-.*\.json$' <<<"$assets" && [ ! -s "$STATE/served.parquet" ]; then
    die "the release holds earlier builds but no served log; restore served.parquet before building"
  fi
  ls -la "$STATE"
}

# A pull cut short resumes from its checkpoints in $STATE/pool.parquet.parts/, frozen on the day
# it started; the build's incremental update then catches up from the pool's newest record.
pull() {
  local state_repo=${STATE_REPO:-${GITHUB_REPOSITORY:-PollockLab/what-to-id}}
  local parts="$STATE/pool.parquet.parts"
  if [ "${FULL_PULL:-}" = true ]; then
    rm -rf "$parts"
  elif state_release_exists "$state_repo"; then
    local assets
    assets=$(gh release view "$STATE_TAG" --repo "$state_repo" --json assets --jq '.assets[].name')
    if grep -qx pool.parquet <<<"$assets"; then
      echo "the release already holds a pool; the build updates it"
      return
    fi
  fi
  mkdir -p "$STATE"
  if [ -s "$parts/params.json" ]; then
    TODAY=$($PY -c 'import json, sys; print(json.load(open(sys.argv[1]))["freeze"])' "$parts/params.json")
    echo "resuming the pull frozen on $TODAY"
  fi
  update_pool
  upload_state "$STATE/pool.parquet"
}

update_pool() {
  if [ "${OFFLINE:-}" = 1 ]; then
    [ -s "$STATE/pool.parquet" ] || die "OFFLINE=1 needs a saved $STATE/pool.parquet"
  elif [ "${FULL_PULL:-}" = true ] || [ ! -s "$STATE/pool.parquet" ]; then
    $PY -m what_to_id.inat --d1 "$D1" --freeze "$TODAY" --out "$STATE/pool.parquet"
  else
    $PY -m what_to_id.pool_state update --pool "$STATE/pool.parquet" --d1 "$D1"
  fi
}

# Today's bundle: the base release's float16 vectors plus the atlas-state raw deltas, for
# today's pool. Records the atlas has not embedded yet wait for a later day; records that left the
# map pool (Needs ID) never will, so they do not fail the build.
fetch_embeddings() {
  : "${EMBEDDING_RELEASE:?set EMBEDDING_RELEASE to the base embedding release tag}"
  local source_repo=${EMBEDDING_REPO:-${GITHUB_REPOSITORY:-PollockLab/what-to-id}}
  local atlas_repo=${ATLAS_REPO:-PollockLab/what-to-id}
  [ ! -e "$EMBEDDING_BUNDLE" ] || die "embedding destination exists; use a fresh EMBEDDING_BUNDLE path"
  local downloads="${EMBEDDING_BUNDLE}.download"
  # Not a ${REFERENCE_EMBEDDINGS:-...} default: the } of {group} would end the expansion.
  local reference="$downloads/reference/emb_{group}_bioclip25.npz"
  reference=${REFERENCE_EMBEDDINGS:-$reference}
  [ ! -e "$downloads" ] || die "embedding download destination exists; use a fresh path"
  mkdir -p "$STATE" "$downloads/base" "$downloads/deltas" "$downloads/reference" "$downloads/open"
  local pool="$STATE/pool.parquet" base=(-p 'base_*') references=(-p 'emb_*_bioclip25.npz')
  if [ -n "${SHARD_GROUPS:-}" ]; then
    pool="$downloads/pool.parquet"
    if ! shard_pool "$STATE/pool.parquet" "$pool"; then
      rm -rf "$downloads"
      return
    fi
    base=(-p base_manifest.json)
    references=()
    local group
    for group in ${SHARD_GROUPS//,/ }; do
      base+=(-p "base_$group.*") # base_Plantae.npz, or its parts base_Plantae.0.npz, ...
      references+=(-p "emb_${group}_bioclip25.npz")
    done
  else
    update_pool
  fi
  gh release download "$EMBEDDING_RELEASE" --repo "$source_repo" -D "$downloads/base" "${base[@]}"
  gh release download "$EMBEDDING_RELEASE" --repo "$source_repo" -D "$downloads/reference" "${references[@]}"
  # A new atlas release has no raw deltas yet: the base alone must then cover the pool, which
  # assemble_bundle checks. Any other failure to read the release stops the build.
  if raw_deltas_exist "${ATLAS_TAG:-atlas-state}" "$atlas_repo"; then
    gh release download "${ATLAS_TAG:-atlas-state}" --repo "$atlas_repo" -D "$downloads/deltas" -p 'raw-delta-*.npz'
  else
    echo "::warning::no raw deltas on ${ATLAS_TAG:-atlas-state}; the base must cover the pool"
  fi
  gh release download "${MAP_TAG:-map-state}" --repo "$atlas_repo" -D "$downloads/open" -p pool.parquet
  $PY -m what_to_id.assemble_bundle --pool "$pool" \
    --base "$downloads/base" --deltas "$downloads/deltas" \
    --reference-embeddings "$reference" \
    --out "$EMBEDDING_BUNDLE" --open-pool "$downloads/open/pool.parquet"
  rm -rf "$downloads" # Keep runner disk for the build.
}

# True when release $1 of repo $2 holds raw-delta-*.npz; false when it is missing or holds none.
raw_deltas_exist() {
  local assets
  if ! assets=$(gh release view "$1" --repo "$2" --json assets --jq '.assets[].name' 2>&1); then
    grep -q 'release not found' <<<"$assets" || die "cannot read $2 release $1: $assets"
    return 1
  fi
  grep -Eq '^raw-delta-.*\.npz$' <<<"$assets"
}

# The rows of SHARD_GROUPS in pool $1, written to $2. False, with a notice, when there are none.
shard_pool() {
  [ -s "$1" ] || die "SHARD_GROUPS needs the pool $1; fetch it (and update it) first"
  local status=0
  $PY -m what_to_id.shards pool --pool "$1" --groups "$SHARD_GROUPS" --out "$2" || status=$?
  [ "$status" != 3 ] || echo "daily: no pool records in $SHARD_GROUPS, nothing to build for this shard"
  [ "$status" = 0 ] || [ "$status" = 3 ] || exit "$status"
  return "$status"
}

taxon_status() {
  if [ "${OFFLINE:-}" != 1 ]; then
    # A sidecar for the read-back: a failed fill must not stop the build, and the next run resumes it.
    $PY -m what_to_id.taxon_status --pool "$STATE/pool.parquet" --out "$STATE/taxon_status.parquet" \
      --budget "${TAXON_STATUS_BUDGET:-1500}" \
      || echo "::warning::taxon status fill failed; the next run resumes it"
  fi
}

prepare_build_pool() {
  $PY -m what_to_id.pool_state prepared --pool "$pool" \
    --prepared-pool "$EMBEDDING_BUNDLE/pool.parquet" "${eligibility_args[@]}"
}

embedding_args() {
  EMBEDDING_ARGS=()
  case ",$ARMS," in
    *,similarity,*|*,novelty,*)
      [ -s "$EMBEDDING_BUNDLE/embedding_bundle.json" ] || die "embedding lists require a prepared EMBEDDING_BUNDLE"
      $PY -m what_to_id.artifacts verify "$EMBEDDING_BUNDLE"
      EMBEDDING_ARGS=(--embedding-bundle "$EMBEDDING_BUNDLE")
      ;;
  esac
}

check_wtb() {
  [ -n "${WTB_DIR:-}" ] || die "set WTB_DIR to where-to-blitz's cluster_results/ca"
  [ -f "$WTB_DIR/provenance.json" ] || die "$WTB_DIR has no provenance.json"
  local want have
  want=$($PY -c "from what_to_id.manifest import WHERE_TO_BLITZ_REF as r; print(r.split('@')[1])")
  have=$(git -C "$WTB_DIR" rev-parse HEAD)
  [ "$want" = "$have" ] || die "where-to-blitz is at $have, the code expects $want"
}

check_leaks() {
  local site="$OUT/final/site"
  [ -s "$site/study.json" ] || die "no study data was built"
  if find "$site" -type f ! -name '*.html' ! -name 'pool*.bin' ! -name bc-parks.bin ! -name map-meta.json ! -name study.json | grep -q .; then
    die "the site must hold only HTML pages, the map's pool*.bin files, its bc-parks.bin, map-meta.json and study.json"
  fi
  if grep -ril -E 'recency|gap_first|gap first|similarity|novelty|surprise' "$site"; then
    die "a list name leaked into the site"
  fi
  if grep -rlF "$WHAT_TO_ID_KEY" "$site" "$STATE"; then
    die "the list key leaked into a file that is published or uploaded"
  fi
  $PY - "$STATE/served.parquet" "$STATE/days/build-$TODAY.json" <<'EOF'
import json, sys
import pandas as pd
served = pd.read_parquet(sys.argv[1])
assert "arm" not in served.columns, "the served log names lists"
record = json.load(open(sys.argv[2]))
for k in ("arm_labels", "batches"):
    assert k not in record, f"the build record carries {k}"
EOF
}

build() {
  [ -n "${WHAT_TO_ID_KEY:-}" ] || die "WHAT_TO_ID_KEY is not set"
  : "${BLITZ_D1:?set BLITZ_D1, the blitz start date (YYYY-MM-DD)}"
  check_wtb
  if [ -n "${SHARD_GROUPS:-}" ]; then
    rm -rf "$OUT/shard"
    mkdir -p "$OUT/shard"
    echo "$SHARD_GROUPS" >"$OUT/shard/groups"
    # Which state pool this shard started from: combine refuses shards that did not share one.
    $PY -c 'import sys; from what_to_id.manifest import sha256_file; print(sha256_file(sys.argv[1]))' \
      "$STATE/pool.parquet" >"$OUT/shard/start-pool.sha256"
    shard_pool "$STATE/pool.parquet" "$STATE/shard-pool.parquet" || return 0
  fi
  embedding_args

  mkdir -p "$STATE/days"
  local eligibility_args=()
  local pool="$STATE/pool.parquet"
  if [ "${#EMBEDDING_ARGS[@]}" -gt 0 ]; then
    [ -s "$EMBEDDING_BUNDLE/pool.parquet" ] || die "bundle has no prepared pool; repack it"
    # The bundle's pool is today's pool minus the records not yet embedded. Serve that from a
    # separate build pool so the state pool keeps the uncovered records for a later day.
    eligibility_args=(--eligibility "$STATE/bundle-eligibility.json")
    pool="$STATE/build-pool.parquet"
    prepare_build_pool
  elif [ -z "${SHARD_GROUPS:-}" ]; then
    update_pool
  fi
  local build_pool="$pool"
  if [ -n "${SHARD_GROUPS:-}" ]; then
    build_pool="$STATE/shard-pool.parquet"
    shard_pool "$pool" "$build_pool" || return 0
  else
    taxon_status
  fi

  local common=(--pool "$build_pool" --freeze "$TODAY" --d1 "$BLITZ_D1"
    --arms "$ARMS" --design rotation --max-batches "$MAX_BATCHES" --key-env WHAT_TO_ID_KEY
    --webapp-dir "$WTB_DIR" "${EMBEDDING_ARGS[@]}")
  rm -rf "$OUT/draft" "$OUT/final" "$OUT/ordering-cache"
  mkdir -p "$OUT/ordering-cache"
  chmod 700 "$OUT/ordering-cache"
  $PY -m what_to_id.cli build "${common[@]}" --out "$OUT/draft" --ordering-cache "$OUT/ordering-cache"
  if [ "${OFFLINE:-}" != 1 ]; then
    $PY -m what_to_id.pool_state refresh --pool "$STATE/pool.parquet" --ids "$OUT/draft/batches.parquet" "${eligibility_args[@]}"
    [ "$pool" = "$STATE/pool.parquet" ] || prepare_build_pool # drop the records just closed
  fi
  if [ -n "${SHARD_GROUPS:-}" ]; then
    # This shard's rows of the state pool, less the records just closed: combine drops those.
    shard_pool "$STATE/pool.parquet" "$OUT/shard/state-pool.parquet" || return 0
    shard_pool "$pool" "$build_pool" || return 0
  fi
  $PY -m what_to_id.cli build "${common[@]}" --out "$OUT/final" --ordering-cache "$OUT/ordering-cache" --served-log "$STATE/served.parquet"

  # The day's exact inputs, kept so this build can be rerun later.
  cp "$build_pool" "$STATE/days/pool-$TODAY.parquet"
  cp "$OUT/final/build_record.json" "$STATE/days/build-$TODAY.json"
  check_leaks
  $PY -m what_to_id.replay --pool "$STATE/days/pool-$TODAY.parquet" \
    --record "$STATE/days/build-$TODAY.json" --served-log "$STATE/served.parquet" \
    --webapp-dir "$WTB_DIR" --key-env WHAT_TO_ID_KEY "${EMBEDDING_ARGS[@]}"
  if [ -n "${SHARD_GROUPS:-}" ]; then
    # What combine reads. Nothing here names a list: the manifest and the batches stay behind.
    cp "$STATE/days/pool-$TODAY.parquet" "$OUT/shard/pool.parquet"
    cp "$STATE/days/build-$TODAY.json" "$OUT/shard/build.json"
    cp "$STATE/served.parquet" "$OUT/shard/served.parquet"
  fi
}

# The state pool here must be the one the shards started from: fetch (and update) it the same way.
combine() {
  [ -n "${WHAT_TO_ID_KEY:-}" ] || die "WHAT_TO_ID_KEY is not set"
  : "${SHARD_DIRS:?set SHARD_DIRS to the out/shard directory of each shard build}"
  local dirs
  read -r -a dirs <<<"$SHARD_DIRS"
  rm -rf "$OUT/final"
  $PY -m what_to_id.shards combine --state "$STATE" --site "$OUT/final/site" --freeze "$TODAY" \
    --key-env WHAT_TO_ID_KEY "${dirs[@]}"
  taxon_status
  check_leaks
}

save() {
  local files=("$STATE/pool.parquet" "$STATE/served.parquet"
    "$STATE/days/pool-$TODAY.parquet" "$STATE/days/build-$TODAY.json")
  if [ -f "$STATE/bundle-eligibility.json" ]; then
    files+=("$STATE/bundle-eligibility.json")
  fi
  if [ -f "$STATE/taxon_status.parquet" ]; then
    files+=("$STATE/taxon_status.parquet")
  fi
  for f in "${files[@]}"; do
    [ -s "$f" ] || die "missing $f; run build first"
  done
  # The study data rides on the release too: map.yml, the only Pages deployer, builds it into Identify.
  [ -s "$OUT/final/site/study.json" ] || die "missing $OUT/final/site/study.json; run build first"
  files+=("$OUT/final/site/study.json")
  upload_state "${files[@]}"
}

upload_state() {
  local state_repo=${STATE_REPO:-${GITHUB_REPOSITORY:-PollockLab/what-to-id}}
  if ! state_release_exists "$state_repo"; then
    gh release create "$STATE_TAG" --repo "$state_repo" \
      --prerelease --latest=false --title "Daily pool state" \
      --notes "Pool, served log (list letters only), taxon status, and each day's pool and build record, kept between daily builds."
  fi
  local attempt
  for attempt in 1 2 3; do
    if gh release upload "$STATE_TAG" "$@" --repo "$state_repo" --clobber; then
      return
    fi
    echo "upload failed (attempt $attempt), retrying"
    sleep $((attempt * 30))
  done
  die "could not save the state to the $STATE_TAG release"
}

case "${1:-}" in
  pull) pull ;;
  fetch) fetch ;;
  update) update_pool ;;
  publish-pool) upload_state "$STATE/pool.parquet" ;;
  fetch-embeddings) fetch_embeddings ;;
  build) build ;;
  combine) combine ;;
  save) save ;;
  *) die "usage: scripts/daily.sh pull|fetch|update|publish-pool|fetch-embeddings|build|combine|save" ;;
esac
