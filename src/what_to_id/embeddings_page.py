"""Build the photo-space page: one HTML file with every script inlined.

Every observation that needs an ID is a point at its position in a 2D layout of the BioCLIP image
embeddings. The page reads the layout parts and the neighbour files from ``--data-url`` (the atlas
repo, see `atlas_index`), joins them by id with the map's pool shards next to it, and asks
iNaturalist for photos and names at view time. It writes nothing but ``embeddings.html``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from what_to_id import page_national, page_nav
from what_to_id.inat import PLACE_ID

HERE = Path(__file__).parent
ASSETS = HERE / "embeddings_assets"
# Same pin as page_map.DECK_JS; not imported because the deploy script runs on a bare python3
DECK_JS = "https://unpkg.com/deck.gl@9.1.14/dist.min.js"
DECK_SRI = "sha384-9Qz9Vg68oxSJ8alpsDVG3eFNLSZ8P16UxKNQyVheKTcnTlbnueGTD7D0MRd6Na0z"
SCRIPTS = {
    "__ATLAS_SEARCH_INDEX__": HERE / "atlas_search_assets" / "atlas_search_index.js",
    "__ATLAS_SEARCH_META__": HERE / "atlas_search_assets" / "atlas_search_meta.js",
    "__MAP_TAXA__": HERE / "map_assets" / "map_taxa.js",
    "__MAP_CHIPS__": HERE / "map_assets" / "map_chips.js",
    "__IDENTIFY_LINKS__": HERE / "map_assets" / "identify_links.js",
    "__SAVED_RECORDS__": HERE / "site_assets" / "saved_records.js",
    "__MAP_RINGS__": HERE / "map_assets" / "map_rings.js",
    "__MAP_AREA__": HERE / "map_assets" / "map_area.js",
    "__MAP_GROUPS__": HERE / "map_assets" / "map_groups.js",
    "__MAP_FILTER__": HERE / "map_assets" / "map_filter.js",
    "__TAXON_TREE__": ASSETS / "taxon_tree.js",
    "__EMBEDDINGS_LAYOUT__": ASSETS / "embeddings_layout.js",
    "__FETCH_ONCE__": HERE / "site_assets" / "fetch_once.js",
    "__SPACE_MASK__": ASSETS / "space_mask.js",
    "__GROUP_BAR__": ASSETS / "group_bar.js",
    "__EMBEDDINGS_SELECT__": ASSETS / "embeddings_select.js",
    "__LIFE_MAP__": ASSETS / "life_map.js",
    "__LIFE_VIEW__": ASSETS / "life_view.js",
    "__EMBEDDINGS_CARD_SIZE__": ASSETS / "embeddings_card_size.js",
    "__EMBEDDINGS_APP__": ASSETS / "embeddings_app.js",
}
PAGE_NAME = "embeddings.html"
# The national page (WHAT_TO_ID_PLACE_ID 6712) says which records it places, in English and French.
NATIONAL = (
    (
        "not read off this plot.</p>",
        'not read off this plot. <span class="only-en">Only records observed since '
        f'{page_national.INDEX_SINCE} are placed here.</span><span class="only-fr" lang="fr">'
        f"Seules les observations faites depuis {page_national.INDEX_SINCE} sont placées ici."
        "</span></p>"
        f"<script>{page_national.LANG_JS}</script>",
    ),
)


def build(
    out_dir: str | Path,
    data_url: str = "atlas/",
    map_url: str = "map.html",
    search_url: str = "search.html",
) -> Path:
    """Write ``embeddings.html`` into ``out_dir`` and return its path."""
    if not data_url:
        raise ValueError("data_url must not be empty")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    config = {"dataUrl": data_url, "mapUrl": map_url, "searchUrl": search_url}
    config["since"] = page_national.INDEX_SINCE
    html = (ASSETS / "embeddings.html").read_text()
    bc = PLACE_ID == 7085
    # the national page cannot know which optional pages were built, so its switcher probes them
    nav = page_nav.nav(
        PAGE_NAME, set(dict(page_nav.PAGES)) if bc else None, region="BC" if bc else "Canada"
    )
    if not bc:
        html = page_national.apply(html, NATIONAL)
    for key, value in {
        "__EMBEDDINGS_CONFIG__": json.dumps(config).replace("<", "\\u003c"),
        "__DECK_JS__": DECK_JS,
        "__DECK_SRI__": DECK_SRI,
        "__SITE_CSS__": page_nav.CSS,
        "__SELECT_CSS__": (HERE / "map_assets" / "map_select.css").read_text(),
        "__SITE_NAV__": nav if bc else page_nav.bc_links(nav),
    }.items():
        html = html.replace(key, value)
    for placeholder, path in SCRIPTS.items():
        html = html.replace(placeholder, path.read_text())
    target = out / PAGE_NAME
    target.write_text(html)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m what_to_id.embeddings_page", description=__doc__
    )
    parser.add_argument("--out", type=Path, required=True, help="Output directory")
    parser.add_argument(
        "--data-url",
        default="atlas/",
        help="Static index base URL (needs CORS and Range), relative or absolute",
    )
    parser.add_argument("--map-url", default="map.html", help="Map page whose pool files it joins")
    args = parser.parse_args()
    print(build(args.out, args.data_url, args.map_url))


if __name__ == "__main__":
    main()
