"""Build the split page: Identify, the map, the photo space and the tree side by side, in step.

Each page runs in an iframe (``?embed=1`` hides its header) and reports selection changes to this
page by postMessage; this page relays them to the other frames, which apply them in place. A click
on a pane's button shows or hides it beside the others (a phone shows one at a time). With no
``?view=`` it opens Identify and the map, or without ``identify.html`` in ``out_dir`` the map and
the tree, or without ``tree.html`` too the map and the photo space (with ``embeddings.html``),
so build those pages first.
It writes ``explore.html``, plus ``split.html`` and ``levels.html``, which forward old links to it.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from what_to_id import page_national, page_nav
from what_to_id.embeddings_page import ASSETS, HERE
from what_to_id.inat import PLACE_ID
from what_to_id.page_identify import LEVELS, MERGE, fill_region

PAGE_NAME = "explore.html"
# the page was split.html; old links and bookmarks forward here with their query and hash
OLD_NAME = "split.html"
FORWARD = (
    '<!doctype html><meta charset="utf-8"><title>Explore</title>'
    f"<script>location.replace('{PAGE_NAME}'+location.search+location.hash)</script>"
    f'<a href="{PAGE_NAME}">Explore</a>'
)
# the Identify levels page (retired) was levels.html; its #level= and #out= have no Explore
# equivalent and drop, its #g= is Explore's groups=
LEVELS_NAME = "levels.html"
LEVELS_FORWARD = (
    '<!doctype html><meta charset="utf-8"><title>Explore</title>'
    f"<script>location.replace('{PAGE_NAME}?view=identify-map'+(function(){{"
    "var t=location.hash.slice(1).split('&')"
    ".filter(function(x){return x&&!/^(level|out)=/.test(x);})"
    ".map(function(x){return x.replace(/^g=/,'groups=');});return t.length?'#'+t.join('&'):'';})())"
    "</script>"
    f'<a href="{PAGE_NAME}?view=identify-map">Explore</a>'
)
SCRIPTS = {
    "__I18N__": HERE / "identify_assets" / "identify_fr.js",
    "__EXPLORE_FR__": ASSETS / "explore_fr.js",
    "__I18N_JS__": HERE / "identify_assets" / "identify_i18n.js",
    "__MAP_GROUPS__": HERE / "map_assets" / "map_groups.js",
    "__MAP_FILTER__": HERE / "map_assets" / "map_filter.js",
    "__STATE_BAR__": ASSETS / "state_bar.js",
    "__CLIP_TOKENIZER__": HERE / "atlas_assets" / "clip_tokenizer.js",
    "__ATLAS_SEARCH_INDEX__": HERE / "atlas_search_assets" / "atlas_search_index.js",
    "__ATLAS_SEARCH_META__": HERE / "atlas_search_assets" / "atlas_search_meta.js",
    "__ATLAS_SEARCH_ENCODER__": HERE / "atlas_search_assets" / "atlas_search_encoder.js",
}
# One toggle per pane; a phone holds one pane, so there a toggle picks it.
IDENTIFY_BUTTON = '<button type="button" data-p="identify">Identify</button>'
TREE_BUTTON = '<button type="button" data-p="tree" data-explain="taxonomy">Taxonomy</button>'
SPACE_BUTTON = (
    '<button type="button" data-p="space" data-explain="photo-space">Photo space</button>'
)
# the note's words about the photo space, which a site built without it drops
SPACE_NOTES = (
    " and the photo space's lasso",
    ", or the photo space's points when the map is hidden",
)
# the box's photo-search words, dropped on a site without a search index; the map's picks stay
PHOTO_SEARCH = (
    ('aria-label="Search taxa and photos"', 'aria-label="Search taxa, places and people"'),
    (
        'placeholder="Taxon, or describe a photo" title="A taxon name, or a photo described in '
        'words, as a hummingbird at a flower"',
        'placeholder="Taxon, place or person"',
    ),
    ('<button type="submit">Search</button>', ""),
    (", the photo search", ""),
)
# The national photo space joins the whole national pool, untried on a phone: under 800 px it has
# no button, and a link that asks for it gets a line saying why (map.yml builds it with the index).
NARROW_SPACE = (
    (
        "if(!FILES.space)delete FILES.space;",
        "if(FILES.space&&innerWidth<800){delete FILES.space;"
        # gone with its pane, or widening the window would show a button that opens nothing
        "document.querySelector('.seg [data-p=space]').remove();if(/space|side/.test(want||''))"
        "document.getElementById('spnote').hidden=false;}",
    ),
    (
        '<p id="frnote"',
        '<p id="spnote" class="frnote" hidden><span class="only-en">Photo space needs a screen '
        "800 px wide or more. The photo search works on this one.</span>"
        '<span class="only-fr" lang="fr">L\'espace photo demande un écran d\'au moins 800 px de '
        "large. La recherche par photo fonctionne sur celui-ci.</span></p>"
        '<p id="frnote"',
    ),
    ("</style>", "@media (max-width:799px){.seg [data-p=space]{display:none}}\n</style>"),
)
# the two-language text is the note's limit below, and with the photo space NARROW_SPACE's line
LANG = (('<p id="frnote"', f'<script>{page_national.LANG_JS}</script>\n<p id="frnote"'),)
NOTE_END = "its Show on map sends its taxon to the map."
BACK = '<a id="xback" class="back" href="identify.html">Show cards</a>'
BAR = (
    '<div class="xbar" id="xbar">'
    + BACK
    + '<span class="counts" id="counts" aria-live="polite"></span>'
    '<form id="sf" role="search"><input id="sq" type="search" aria-label="Search taxa and photos" '
    'role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="sg" '
    'autocomplete="off" spellcheck="false" '
    'placeholder="Taxon, or describe a photo" title="A taxon name, or a photo described in words, '
    'as a hummingbird at a flower">'
    '<ul id="sg" role="listbox" hidden></ul>'
    '<button type="submit">Search</button></form>'
    '<span id="sm" class="counts" aria-live="polite"></span>'
    f'<span class="seg" role="group" aria-label="View">{IDENTIFY_BUTTON}'
    f'<button type="button" data-p="map">Map</button>{SPACE_BUTTON}{TREE_BUTTON}</span>'
    '<button type="button" class="infob" id="i" aria-expanded="false" aria-controls="note" '
    'aria-label="About this view"><svg viewBox="0 0 24 24" aria-hidden="true">'
    '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5h.01"/></svg></button>'
    '<p class="note" id="note" hidden>Click a pane to show or hide it beside the others; the last '
    "one stays. On a phone a click shows that pane alone. "
    "The panes share one selection: change a filter in any and the others follow. Dates, months, "
    "show only, groups, taxa, the photo search and the map's area and the photo space's lasso "
    "travel across; projects stay with the map. The taxonomy counts what the map shows, or the "
    "photo space's points when the map is hidden, and its Show on map sends its taxon to the map."
    "</p></div>"
)


def build(
    out_dir: str | Path,
    map_url: str = "map.html",
    space_url: str = "embeddings.html",
    data_url: str | None = "atlas/",
    tree_url: str = "tree.html",
    identify_url: str = "identify.html",
) -> Path:
    """Write ``explore.html`` and the ``split.html``, ``levels.html`` forwards; ``data_url`` None
    for a site with no photo-search index."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    html = (ASSETS / "split.html").read_text()
    has_tree = (out / tree_url).exists()
    has_identify = (out / identify_url).exists()
    has_space = (out / space_url).exists()
    # explore.html is written last, so an optional page missing here is missing from the site
    pages = {p for p, _ in page_nav.PAGES if p not in page_nav.OPTIONAL or (out / p).exists()}
    bar = BAR if has_tree else BAR.replace(TREE_BUTTON, "")
    bar = bar if has_identify else bar.replace(IDENTIFY_BUTTON, "").replace(BACK, "")
    for drop in () if has_space else (SPACE_BUTTON, *SPACE_NOTES):
        bar = bar.replace(drop, "")
    for old, new in () if data_url else PHOTO_SEARCH:
        bar = bar.replace(old, new)
    bc = PLACE_ID == 7085  # the national build (canada-map) links BC's own pages, built elsewhere
    if not bc and has_space:
        html = page_national.apply(html, NARROW_SPACE)
    if not bc and data_url:  # the national index's limit, in the note behind the i button
        html = page_national.apply(html, LANG)
        en = "search and the photo space hold" if has_space else "search holds"
        fr = "et l'espace photo ne contiennent" if has_space else "ne contient"
        since = (
            f'{NOTE_END}<span class="only-en"> The photo {en} only records observed since '
            f'{page_national.INDEX_SINCE}.</span><span class="only-fr" lang="fr"> La recherche '
            f"par photo {fr} que les observations faites depuis {page_national.INDEX_SINCE}.</span>"
        )
        bar = page_national.apply(bar, ((NOTE_END, since),))
    for key, value in {
        "__SITE_CSS__": f"{page_nav.CSS}\n{page_nav.HELP_CSS}",
        "__SITE_NAV__": page_nav.nav(
            PAGE_NAME,
            pages if bc else None,
            extra=page_nav.LNG + bar,
            menu=True,
            region="BC" if bc else "Canada",
        ),
        "__IDENTIFY_FILE__": json.dumps(identify_url if has_identify else None),
        "__MAP_FILE__": json.dumps(map_url),
        "__SPACE_FILE__": json.dumps(space_url if has_space else None),
        "__TREE_FILE__": json.dumps(tree_url if has_tree else None),
        "__DATA_URL__": json.dumps(data_url),
        # [tab, name, the levels it shows]: the map colours and picks dots by Identify's tabs
        "__LEVELS__": json.dumps([[n, name, MERGE.get(n, (n,))] for n, name, _ in LEVELS]),
    }.items():
        html = html.replace(key, value)
    for key, path in SCRIPTS.items():
        html = html.replace(key, path.read_text())
    html = fill_region(html, bc)  # the French words carry the region as tokens
    target = out / PAGE_NAME
    target.write_text(html if bc else page_nav.bc_links(html))
    (out / OLD_NAME).write_text(FORWARD)
    (out / LEVELS_NAME).write_text(LEVELS_FORWARD)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m what_to_id.split_page", description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Output directory")
    parser.add_argument(
        "--data-url", help="Static photo-search index base URL; without it, no photo search"
    )
    args = parser.parse_args()
    print(build(args.out, data_url=args.data_url))


if __name__ == "__main__":
    main()
