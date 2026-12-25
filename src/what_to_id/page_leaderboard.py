"""The Leaderboard page: the build's place (BC or Canada), identifiers ranked by improving IDs.

    python -m what_to_id.page_leaderboard OUT_DIR

Nothing is fetched at build time: the page asks the iNaturalist API itself, so the board is always
current. It reads the visitor's iNaturalist session (identify_inat.js) only to mark their row.
"""

from __future__ import annotations

import json
import sys
from html import escape
from pathlib import Path

from what_to_id import page_identify, page_nav
from what_to_id.inat import PLACE_ID
from what_to_id.map_points import PROVINCES
from what_to_id.page import GROUP_NAMES
from what_to_id.taxonomy import GROUP_TAXA, PLANT_GROUPS

ASSETS = Path(__file__).parent / "leaderboard_assets"
PAGE_NAME = "leaderboard.html"
# the groups the other pages use, as iNaturalist taxon ids (the split plant groups stay Plantae)
GROUPS = [[GROUP_NAMES.get(g, g), t] for g, t in GROUP_TAXA.items() if g not in PLANT_GROUPS]


PROV = (
    '<label>Province or territory <select id="prov"><option value="">All of Canada</option>'
    "</select></label>\n"
)


def project_note() -> str:
    """Where the IDs made from these pages can be seen on iNaturalist; nothing with no project."""
    project = page_identify.INAT_PROJECT
    if not project:
        return ""
    url = f"https://www.inaturalist.org/projects/{escape(str(project['id']), quote=True)}"
    return (
        '<p class="lead" id="via">The board counts every ID, wherever it was made. Observations '
        f'identified from this site are collected in <a data-raw href="{url}" target="_blank" '
        f'rel="noopener">{escape(project["title"])}</a> on iNaturalist.</p>'
    )


def render(gap: int = 1000) -> str:
    """The page. `gap` is the least wait in ms between two requests to iNaturalist."""
    bc = PLACE_ID == 7085
    cfg = {"place": PLACE_ID, "gap": gap, "groups": sorted(GROUPS)}
    cfg["oauth"] = page_identify.oauth()
    if not bc:  # the national board narrows to a province or territory, as Identify's Where does
        cfg["provs"] = [[n, p] for n, p in PROVINCES.items()]
    html = (ASSETS / "leaderboard.html").read_text()
    for key, value in {
        "__SITE_CSS__": page_nav.CSS + page_nav.HELP_CSS,  # HELP_CSS styles the language links
        "__SITE_NAV__": page_nav.nav(
            PAGE_NAME, account=True, region="BC" if bc else "Canada", extra=page_nav.LNG
        ),
        "__PROV__": "" if bc else PROV,
        "__PROJECT__": project_note(),
        "__LB_CSS__": (ASSETS / "leaderboard.css").read_text().rstrip(),
        "__CONFIG__": json.dumps(cfg).replace("<", "\\u003c"),
        "__INAT_JS__": "\n".join(
            p.read_text()
            for p in (
                page_identify.ASSETS / "identify_fr.js",
                ASSETS / "leaderboard_fr.js",
                page_identify.ASSETS / "identify_i18n.js",
                page_identify.ASSETS / "identify_inat.js",
            )
        ),
        "__LB_JS__": (ASSETS / "leaderboard.js").read_text(),
    }.items():
        html = html.replace(key, value)
    html = page_identify.fill_region(html, bc)
    return html if bc else page_nav.bc_links(html)


def build(out_dir: str | Path) -> Path:
    target = Path(out_dir) / PAGE_NAME
    target.write_text(render())
    return target


if __name__ == "__main__":
    print(build(sys.argv[1]))
