#!/usr/bin/env bash
# The site's layout once map.yml's ROOT_IS_CANADA is "true": the Canada-wide pages at the root, the British Columbia
# site under bc/.
#
#   scripts/site_flip.sh move SITE             # the BC build in SITE becomes SITE/bc
#   scripts/site_flip.sh redirects SITE        # after the national build: a root redirect for each BC page with no national one
#   scripts/site_flip.sh live URL DIR FILE...  # copy the live site's FILEs into DIR
#   scripts/site_flip.sh keep SITE URL         # site_files keep, for SITE/bc and the national map at SITE
#
# live and keep read URL/bc/ and fall back to URL/, where the deploy before this layout had the BC files. keep needs python3
# with the repo's dependencies; PYTHON names another interpreter.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mode="${1:?usage: site_flip.sh move|redirects|live|keep ...}"
shift

# a page that sends the viewer to $2, with the query (?lang=, the sign-in's ?code=) and the hash (filters, a record)
page() {
  cat > "$1" <<EOF
<!doctype html><meta charset="utf-8"><meta name="robots" content="noindex"><title>What to ID</title>
<script>location.replace('$2'+location.search+location.hash)</script>
<noscript><meta http-equiv="refresh" content="0; url=$2"></noscript>
<p>This page is now at <a href="$2">$2</a>.</p>
EOF
}

case "$mode" in
  move)
    site="${1:?usage: site_flip.sh move SITE}"
    if [ -e "$site/bc" ]; then echo "site_flip: $site/bc is already there" >&2; exit 1; fi
    mv "$site" "$site.bc"
    mkdir "$site"
    mv "$site.bc" "$site/bc"
    ;;
  redirects)
    site="${1:?usage: site_flip.sh redirects SITE}"
    # the national pages lived under canada/ before they took the root; its map and tree only with the national map
    mkdir -p "$site/canada"
    page "$site/canada/index.html" ../
    page "$site/canada/identify.html" ../identify.html
    for name in map tree; do
      if [ -e "$site/$name.html" ]; then page "$site/canada/$name.html" "../$name.html"; fi
    done
    # only where the root has no page: a national page added later takes its redirect's place
    for f in "$site"/bc/*.html; do
      name="$(basename "$f")"
      if [ -e "$f" ] && [ ! -e "$site/$name" ]; then page "$site/$name" "bc/$name"; fi
    done
    # the root pages get map.yml's leak check; bc/ had it before the move (its search pages, added later, say "similarity")
    # and the national pollination files had pollination_leak_check.sh (they hold observers' place names)
    names='recency|gap_first|gap first|similarity|novelty|surprise'
    # Canada's own search.html and embeddings.html say "similarity" of two photos, in these phrases alone: the two
    # pages are checked without them, so the word anywhere else in them, and every other list name, still fails
    photo="Similarity shows how closely a photo|<b>Similarity:</b> cosine between|Similarity is the weaker subject|Similarity '\+c\.score|cosine similarity '\+score"
    leaked=false
    while read -r f; do
      case "$f" in
        "${site%/}/search.html" | "${site%/}/embeddings.html")
          sed -E "s~$photo~~g" "$f" | grep -iE "$names" >/dev/null || continue ;;  # no -q: it would cut sed short
      esac
      echo "$f"; leaked=true
    done < <(grep -ril --exclude-dir=bc --exclude='pollination*.json' -E "$names" "$site" || true)
    if [ "$leaked" = true ]; then
      echo "::error::a list name leaked into the site"; exit 1
    fi
    ;;
  live)
    url="${1%/}" dir="${2:?usage: site_flip.sh live URL DIR FILE...}"
    shift 2
    for f in "$@"; do
      curl -fsS --retry 2 -o "$dir/$f" "$url/bc/$f" || curl -fsS --retry 2 -o "$dir/$f" "$url/$f"
    done
    ;;
  keep)
    site="${1:?usage: site_flip.sh keep SITE URL}" url="${2%/}"
    keep() { PYTHONPATH="$root/src${PYTHONPATH:+:$PYTHONPATH}" "${PYTHON:-python3}" -m what_to_id.site_files keep --site "$1" --url "$2"; }
    keep "$site/bc" "$url/bc/" || keep "$site/bc" "$url/"
    # the root's national map: its live files come from the root once the live root is national (the first deploy copies BC's, once)
    if [ -f "$site/map-meta.json" ]; then keep "$site" "$url/"; fi
    ;;
  *)
    echo "site_flip: unknown mode $mode" >&2; exit 1
    ;;
esac
