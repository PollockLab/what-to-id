"""Build the tree of life page: one HTML file with every script inlined. Stdlib only.

The page rolls the records that need an ID up iNaturalist's taxonomy and draws them as a radial
tree with an outline beside it. It reads the map's taxa file (pool-taxa.bin, built with ``--tree``)
next to it, and the map's META (ranks, groups, the taxa file name) is copied from ``map.html`` at
build time, so build the map first. It writes nothing but ``tree.html``.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
from html import escape
from pathlib import Path

from what_to_id import page_nav, pool_taxa_prov
from what_to_id.page_identify import fill_region
from what_to_id.site_files import read_meta

HERE = Path(__file__).parent
ASSETS = HERE / "tree_assets"
PAGE_NAME = "tree.html"
SCRIPTS = {
    "__IDENTIFY_FR__": HERE / "identify_assets" / "identify_fr.js",
    "__MAP_FR__": HERE / "map_assets" / "map_fr.js",
    "__TREE_FR__": ASSETS / "tree_fr.js",
    "__IDENTIFY_I18N__": HERE / "identify_assets" / "identify_i18n.js",
    "__MAP_GROUPS__": HERE / "map_assets" / "map_groups.js",
    "__MAP_FILTER__": HERE / "map_assets" / "map_filter.js",
    "__CLADE_COLOUR__": HERE / "map_assets" / "clade_colour.js",
    "__MAP_USER__": HERE
    / "map_assets"
    / "map_user.js",  # inatGate, the throttled iNaturalist reader
    "__MAP_TAXA__": HERE / "map_assets" / "map_taxa.js",
    "__EMBEDDINGS_LAYOUT__": HERE / "embeddings_assets" / "embeddings_layout.js",
    "__FETCH_ONCE__": HERE / "site_assets" / "fetch_once.js",
    "__TREE_MODEL__": ASSETS / "tree_model.js",
    "__TREE_VIEW__": ASSETS / "tree_view.js",
}
KEYS = ("ranks", "taxa", "groups", "group_ids", "names", "place_id", "max_url", "n")


def map_meta(out: Path, keys: tuple[str, ...] = KEYS) -> dict:
    """The ``keys`` of the META object page_map wrote into ``out/map.html``, and its taxon_bytes
    (set only for a map of 65,535 taxa or more) when it has one."""
    page = out / "map.html"
    if not page.exists():
        raise FileNotFoundError(f"{page} is missing: build the map first (what_to_id.page_map)")
    meta = read_meta(page.read_text())
    missing = [k for k in keys if k not in meta]
    if missing:
        raise ValueError(f"{page} META lacks {', '.join(missing)}")
    return {k: meta[k] for k in (*keys, "taxon_bytes") if k in meta}


def pool_date(out: Path) -> str:
    """The day the map's pool stands for (map.html's updated time), or "" when it has none."""
    found = re.search(
        r'<time id="updated" datetime="(\d{4}-\d{2}-\d{2})"', (out / "map.html").read_text()
    )
    return found.group(1) if found else ""


def build(out_dir: str | Path, map_url: str = "map.html") -> Path:
    """Write ``tree.html`` into ``out_dir`` (which holds the built map) and return its path."""
    out = Path(out_dir)
    meta = map_meta(out)
    prov = read_meta((out / "map.html").read_text())  # a pool that names provinces (the national)
    if pool_taxa_prov.KEY in prov.get("files", {}):
        meta |= {"admin1": prov["admin1"], "taxa_prov": prov["files"][pool_taxa_prov.KEY]}
    taxa = out / meta["taxa"]
    rows = json.loads(gzip.decompress(taxa.read_bytes()))
    if rows and len(rows[0]) < 6:
        raise ValueError(f"{taxa} has no record counts: build the map with --tree")
    config = json.dumps({"meta": meta, "mapUrl": map_url}).replace("<", "\\u003c")
    html = (ASSETS / PAGE_NAME).read_text()
    day = pool_date(out)
    region = (
        "BC" if meta.get("place_id") == 7085 else "Canada"
    )  # literal: BC_PLACE_ID follows the env
    for key, value in {
        "__POOL_DATE__": f"The pool is as of {escape(day)}. " if day else "",
        "__TREE_CONFIG__": config,
        "__SITE_CSS__": f"{page_nav.CSS}\n{page_nav.HELP_CSS}",
        "__SELECT_CSS__": (HERE / "map_assets" / "map_select.css").read_text(),
        "__SITE_NAV__": page_nav.nav(PAGE_NAME, menu=True, region=region, extra=page_nav.LNG),
    }.items():
        html = html.replace(key, value)
    for key, path in SCRIPTS.items():
        html = html.replace(key, path.read_text())
    html = fill_region(html, region == "BC")  # after the scripts, which carry it too
    target = out / PAGE_NAME
    target.write_text(html)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m what_to_id.tree_page", description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Site directory holding map.html")
    parser.add_argument("--map-url", default="map.html", help="Map page used by Show on map")
    args = parser.parse_args()
    print(build(args.out, args.map_url))


if __name__ == "__main__":
    main()
