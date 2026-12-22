#!/usr/bin/env bash
# The list-name check for the national pollination files, which a plain grep cannot do: they hold other people's
# words (a place name in Saskatchewan says "surprise"), and those cannot carry a list name.
#
#   scripts/pollination_leak_check.sh DIR   # DIR holds pollination.json, pollination-metaweb.json, pollination-obs.json
#
# Read without GloBI's and iNaturalist's own text: taxon and common names, an observation's place, field text and
# photo address. Every key, every other value and any field added later are still read. A file that is not the
# shape foodweb.py, metaweb.py and foodweb_obs.py write fails too.
set -euo pipefail

dir="${1:?usage: pollination_leak_check.sh DIR}"
bad=0

check() {
  local rest
  rest="$(jq -c "$2" "$dir/$1")" && [ -n "$rest" ] || { echo "::error::$1 is not the shape its builder writes"; exit 1; }
  if grep -qiE 'recency|gap_first|gap first|similarity|novelty|surprise' <<<"$rest"; then
    echo "::error::a list name leaked into the national $1"; bad=1
  fi
}

# {name: [[partner, records, kind]]}: the names go, the records and kinds stay
check pollination.json '(.eats, .eatenBy) |= [.[][] | .[1:]]'
# pairs are [name, name, p, kind]; common and parent map a name to a name, rank a name to a rank
check pollination-metaweb.json 'del(.common, .parent) | .pairs |= map(.[2:]) | .rank |= [.[]]'
# t is [name, id, common name], f is [name, id]; at is the observer's place, x a field's text, ph a photo address
check pollination-obs.json '.obs |= map(del(.at, .x, .ph) | .t |= .[1:2] | if has("f") then .f |= .[1:] else . end)'
exit "$bad"
