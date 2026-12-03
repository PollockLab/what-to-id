"""The Leaderboard page: BC's iNaturalist identifiers, ranked by improving IDs.

    python -m what_to_id.page_leaderboard OUT_DIR

Nothing is fetched at build time: the page asks the iNaturalist API itself, so the board is always
current. It reads the visitor's iNaturalist session (identify_inat.js) only to mark their row.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from what_to_id import page_identify, page_nav
from what_to_id.page import GROUP_NAMES
from what_to_id.taxonomy import GROUP_TAXA, PLANT_GROUPS

ASSETS = Path(__file__).parent / "leaderboard_assets"
PAGE_NAME = "leaderboard.html"
BC_PLACE = 7085  # iNaturalist's place id for British Columbia
# the groups the other pages use, as iNaturalist taxon ids (the split plant groups stay Plantae)
GROUPS = [[GROUP_NAMES.get(g, g), t] for g, t in GROUP_TAXA.items() if g not in PLANT_GROUPS]


def render(gap: int = 1000) -> str:
    """The page. `gap` is the least wait in ms between two requests to iNaturalist."""
    cfg = {"place": BC_PLACE, "gap": gap, "groups": sorted(GROUPS)}
    cfg["oauth"] = {"client": page_identify.INAT_CLIENT_ID, "redirect": page_identify.INAT_REDIRECT}
    html = (ASSETS / "leaderboard.html").read_text()
    for key, value in {
        "__SITE_CSS__": page_nav.CSS,
        "__SITE_NAV__": page_nav.nav(PAGE_NAME, account=True),
        "__LB_CSS__": (ASSETS / "leaderboard.css").read_text().rstrip(),
        "__CONFIG__": json.dumps(cfg).replace("<", "\\u003c"),
        "__INAT_JS__": (page_identify.ASSETS / "identify_inat.js").read_text(),
        "__LB_JS__": (ASSETS / "leaderboard.js").read_text(),
    }.items():
        html = html.replace(key, value)
    return html


def build(out_dir: str | Path) -> Path:
    target = Path(out_dir) / PAGE_NAME
    target.write_text(render())
    return target


if __name__ == "__main__":
    print(build(sys.argv[1]))
