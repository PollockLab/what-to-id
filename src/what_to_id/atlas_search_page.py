"""Build the serverless photo-search page: one HTML file with every script inlined.

The page reads the static atlas index (see `atlas_index`) over HTTP Range from ``--data-url``
and asks iNaturalist for photos and names at view time. It writes ``search.html`` and, beside a
national map page, one file of observation ids per province (`province_files`).
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from what_to_id import map_points, page_national, page_nav, pool_first_prov, site_files
from what_to_id.inat import PLACE_ID

HERE = Path(__file__).parent
SCRIPTS = {
    "__IDENTIFY_LINKS__": HERE / "map_assets" / "identify_links.js",
    "__CLIP_TOKENIZER__": HERE / "atlas_assets" / "clip_tokenizer.js",
    "__ATLAS_SEARCH_INDEX__": HERE / "atlas_search_assets" / "atlas_search_index.js",
    "__ATLAS_SEARCH_NEAR__": HERE / "atlas_search_assets" / "atlas_search_near.js",
    "__ATLAS_SEARCH_META__": HERE / "atlas_search_assets" / "atlas_search_meta.js",
    "__ATLAS_SEARCH_ENCODER__": HERE / "atlas_search_assets" / "atlas_search_encoder.js",
    "__ATLAS_SEARCH_APP__": HERE / "atlas_search_assets" / "atlas_search_app.js",
}

# The national page (WHAT_TO_ID_PLACE_ID 6712): Canada's records, the index's limit, and the intro
# in French too.
_SINCE = page_national.INDEX_SINCE
NATIONAL = (
    (
        '<p class="sub">Search the photos of British Columbia observations that still need an ID, '
        "then open the hits in iNaturalist Identify. ",
        '<p class="sub only-fr" lang="fr">Cherchez parmi les photos des observations du Canada qui '
        "attendent encore une identification, puis ouvrez les résultats dans l'outil Identifier "
        f"d'iNaturalist. Seules les observations faites depuis {_SINCE} peuvent être cherchées. La "
        "similarité indique à quel point une photo ressemble à vos mots ou à votre photo, pas à "
        "quel point son identification est sûre. Les noms sont les identifications actuelles "
        "d'iNaturalist. Beaucoup de noms d'espèces fonctionnent en français ; pour décrire une "
        "photo, écrivez en anglais. Le reste de la page est en anglais.</p>\n"
        '<p class="sub only-en">Search the photos of Canadian observations that still need an ID, '
        f"then open the hits in iNaturalist Identify. Only records observed since {_SINCE} can be "
        "searched. ",
    ),
    ('<form class="search"', f'<script>{page_national.LANG_JS}</script>\n<form class="search"'),
)
PROV_NAME = "search-prov.bin"
PROV_KEY = "search_"  # then the state, as `pool_first_prov` names its files


def province_files(site: Path) -> list[list[str]]:
    """Write each province's searchable observation ids beside the map page in ``site`` and return
    ``[name, French name, file]`` per province; nothing for a site without a map page or without
    provinces (BC). The page keeps only these ids when a province is picked.

    A file holds the ids of the pool's records observed since the index's first year, sorted, each
    as its step from the one before in four byte planes (`map_points._planes`), gzipped; it is
    listed as META.files["search_prov=<name>"]. The index has no place of its own, and the pool is
    what the build already holds.
    """
    if not (site / site_files.MAP_NAME).exists():
        return []
    prov = pool_first_prov.read(site)
    if prov is None:
        return []
    meta = site_files.read_meta((site / site_files.MAP_NAME).read_text())
    shards = [
        map_points._decode_shard(
            gzip.decompress((site / s["file"].split("?")[0]).read_bytes()),
            int(s["n"]),
            meta.get("taxon_bytes", 2),
        )
        for s in meta["shards"]
    ]
    ids = np.concatenate([s["id"] for s in shards])
    day = np.concatenate([s["obs"] for s in shards]).astype(np.int64)
    first = (pd.Timestamp(year=_SINCE, month=1, day=1) - pd.Timestamp(meta["day0"])).days
    recent = (day != map_points.NO_DAY) & (day >= first)
    french = (HERE / "identify_assets" / "identify_fr.js").read_text()
    out = []
    for (state, mask), name in zip(pool_first_prov.states(prov), prov[1], strict=True):
        kept = np.sort(ids[mask & recent])
        if name not in map_points.ADMIN1 or not len(kept):
            continue
        blob = map_points._gz(map_points._planes(map_points._step("id", kept)))
        fr = re.search(rf'"{re.escape(name)}":"([^"]+)"', french)
        path = site_files.publish(site, PROV_KEY + state, PROV_NAME, blob)
        out.append([name, fr.group(1) if fr else name, path.name])
    return out


def build(out_dir: str | Path, data_url: str = "atlas/", map_url: str = "map.html") -> Path:
    """Write ``search.html`` into ``out_dir`` and return its path."""
    if not data_url:
        raise ValueError("data_url must not be empty")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    bc = PLACE_ID == 7085
    config = {"dataUrl": data_url, "mapUrl": map_url}
    prov = [] if bc else province_files(out)
    if prov:
        config["prov"] = prov
    config = json.dumps(config).replace("<", "\\u003c")
    html = (HERE / "atlas_search_assets" / "atlas_search.html").read_text()
    if not bc:
        html = page_national.apply(html, NATIONAL)
    html = html.replace("__ATLAS_SEARCH_CONFIG__", config)
    html = html.replace("__SITE_CSS__", f"{page_nav.CSS}\n{page_nav.HELP_CSS}")
    menu = page_nav.nav("search.html", menu=True, region="BC" if bc else "Canada")
    html = html.replace("__SITE_NAV__", menu if bc else page_nav.bc_links(menu))
    for placeholder, path in SCRIPTS.items():
        html = html.replace(placeholder, path.read_text())
    target = out / "search.html"
    target.write_text(html)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m what_to_id.atlas_search_page", description=__doc__
    )
    parser.add_argument("--out", type=Path, required=True, help="Output directory")
    parser.add_argument(
        "--data-url",
        default="atlas/",
        help="Static index base URL (needs CORS and Range), relative or absolute",
    )
    parser.add_argument("--map-url", default="map.html", help="Map page used by Show on map")
    args = parser.parse_args()
    print(build(args.out, args.data_url, args.map_url))


if __name__ == "__main__":
    main()
