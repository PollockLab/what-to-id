"""The Predation page: feeding photos and food-word searches against the metaweb.

food-web.html and eating.html stay as redirects, so the page's earlier addresses and their hashes
keep working. pollination.html is the same template on pollination-metaweb.json and the Visited
flower of observations, with insect cards in place of the evidence cards; each has its own tab.

With WHAT_TO_ID_PLACE_ID=6712 only pollination.html is built, as Canada's: the text says Canada and
a province select narrows the observations (prov= in the hash). Predation is the BC study's page and
stays BC only.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from what_to_id import atlas_search_page, foodweb, page_identify, page_nav
from what_to_id.foodweb_obs import PROVINCES

ASSETS = Path(__file__).parent / "eating_assets"
PAGE_NAME = "predation.html"
OLD_NAMES = ("food-web.html", "eating.html")
OBS_FILE = "foodweb-obs.json"
TEXT_FILE = "foodweb-text.json"
VLM_FILE = "foodweb-vlm.json"
STUDY_FILE = (
    "foodweb-study.json"  # the study's photo list (foodweb_study); the page uses it when present
)
METAWEB_FILE = "metaweb.json"
POLLINATION_NAME = "pollination.html"
POLLINATION_METAWEB = "pollination-metaweb.json"
POLLINATION_OBS = "pollination-obs.json"
REDIRECT = (
    '<!doctype html><meta charset="utf-8"><title>Predation</title>'
    f'<meta http-equiv="refresh" content="0;url={PAGE_NAME}">'
    f"<script>location.replace('{PAGE_NAME}'+location.search+location.hash)</script>"
    f'<a href="{PAGE_NAME}">Predation</a>\n'
)


# the photo-search modules (not its page script) the food_search.js control reuses
SEARCH_SCRIPTS = [v for k, v in atlas_search_page.SCRIPTS.items() if k != "__ATLAS_SEARCH_APP__"]


# the pollination page's words: food_web.js reads these over its predation defaults (W)
WORDS = {
    "eat": "visit flowers of",
    "eats": "visits flowers of",
    "lab": "visits",
    "cap": 25,  # partners the survey network draws, most pairs first
    "ing": "visiting flowers of",
    "pred": "Pollinator",
    "preds": "pollinators",
    "prey": "Plant",
    "web": "the pollination web",
    "kin": "plant",
    "drop": "not known to be a plant",
    "none": "No pair has a photograph yet.",
    "cards": False,  # no marks to confirm, so the network counts only photographed pairs
    "cand": "insect",  # pl() adds the s, so one word
    # step 3 with no card at all: the button hides and this says why
    "nophoto": "No photo of this pair yet.",
    "noquestion": "No photo for this question yet.",
    "tries": [
        ["Western Honey Bee", "a common visitor", {"q": "eats", "x": "Apis mellifera"}],
        ["White Clover", "who visits it", {"q": "eaten", "y": "Trifolium repens"}],
        ["Bombus mixtus on White Clover", "documented",
         {"q": "does", "x": "Bombus mixtus", "y": "Trifolium repens"}],
    ],
}  # fmt: skip
HOW = (
    '<details class="how"><summary>How this is made</summary>\n<p id="src"></p>\n'
    "<p>Pairs are GloBI records of pollinates and visitsFlowersOf in British Columbia, an animal "
    "and a plant. A pair is marked pollinates when any record says the animal pollinates the "
    "plant, and visits when the records only say it visits the flowers, which does not show "
    "pollination. Photographed before counts iNaturalist observations whose "
    "Interaction -> Visited flower of, Nectar Plant or pollinates field names the plant. "
    "An insect card is a record whose animal is above "
    "species or needs ID and whose plant is named: it lists the species GloBI has on that plant "
    "inside the animal's taxon, most records first, and links each to iNaturalist. Export network "
    "is the Food web page's CSV, with "
    "the pollinator in the predator columns and the plant in the prey columns.</p></details>"
)
# (food_web.html text, pollination text), each once in the template
SWAPS = [
    ("Food web: What to ID next", "Pollination: What to ID next"),
    ("<h1>Food web in BC</h1>", "<h1>Pollination in BC</h1>"),
    (
        "Which predator-prey pairs are documented, and which photos could show a new one. Pick a "
        "predator or prey in the web, then mark what you can see in the most promising photos. "
        "Marks stay in this browser for now.",
        "Which pollinators are documented visiting which flowers in BC. Pick a question and "
        "read the predicted web, see which pairs have a photograph, then narrow a record's insect "
        "by the plant it visits.",
    ),
    ('<div class="flow">', '<div class="flow pollen">'),
    (
        '<span>3</span><b class="nost">Evidence search</b>',
        '<span>3</span><b class="nost">Identify the pollinator</b>',
    ),
    (
        "Who is expected to eat whom, from the expert food web (GloBI records stand in for now). "
        "Rows are predators, columns are prey; a darker cell has more records, a green outline "
        "means the pair has a photo. Click a predator for its prey, a prey for its predators, or a "
        "cell for that one pair.",
        "Who is recorded visiting which flowers, from GloBI's pollination records (a stand-in). "
        "Rows are pollinators, columns are plants; a darker cell has more records, a green outline "
        "means the pair has a photo. Click a pollinator for its plants, a plant for its visitors, "
        "or a cell for that one pair.",
    ),
    ("Predicted food web, scrolls sideways", "Predicted pollination web, scrolls sideways"),
    ('<span><i class="g"></i>first photograph, confirmed here</span>', ""),
    (
        '<p class="lead slead">For each photo: is the predator eating, and if so, what? '
        "Some photos were taken outside BC: judge only what the photo shows.</p>",
        '<p class="lead">For each photo: which pollinator is visiting the flower?</p>',
    ),
]


# (BC text, Canada's), after the pollination SWAPS; the note on the photos is the BC study's
CANADA = [
    (" in BC</h1>", " in Canada</h1>"),
    ("visiting which flowers in BC.", "visiting which flowers in Canada."),
    ("records of pollinates and visitsFlowersOf in British Columbia,",
     "records of pollinates and visitsFlowersOf in a box around Canada (it takes in the northern "
     "US),"),
]  # fmt: skip
STUDY_ONLY = r'<details class="about">.*?</details>\n'
PROV = (
    '<p class="prov"><label for="prov">Province or territory</label> <select id="prov">'
    '<option value="">All of Canada</option>{}</select></p>\n'
)


def render(data_url: str = "", kind: str = "predation") -> str:
    """The page; a `data_url` (the atlas index, as for search.html) adds "Search photos".
    kind "pollination" is the other page."""
    html = (ASSETS / "food_web.html").read_text()
    cfg = {
        "obs": OBS_FILE,
        "metaweb": METAWEB_FILE,
        "text": TEXT_FILE,
        "vlm": VLM_FILE,
        "study": STUDY_FILE,
    }
    search = ""
    if kind == "pollination":
        cfg = {"obs": POLLINATION_OBS, "metaweb": POLLINATION_METAWEB, "words": WORDS}
        cfg["csv"] = "pollination-network.csv"
        for old, new in SWAPS:
            assert old in html, old
            html = html.replace(old, new)
        html = re.sub(r'<details class="how">.*?</details>', lambda _: HOW, html, flags=re.S)
    elif data_url:
        cfg["search"] = {"dataUrl": data_url}
        search = "\n".join(p.read_text() for p in [*SEARCH_SCRIPTS, ASSETS / "food_search.js"])
    if kind == "pollination" and foodweb.PLACE_ID != foodweb.BC_PLACE_ID:
        cfg["provinces"] = list(PROVINCES.values())
        for old, new in CANADA:
            html = html.replace(old, new)
        html = re.sub(STUDY_ONLY, "", html, flags=re.S)
        opts = "".join(f'<option value="{n}">{n}</option>' for n in cfg["provinces"])
        html = html.replace('<div class="flow', PROV.format(opts) + '<div class="flow', 1)
    # Identify's iNaturalist app: its redirect page (identify.html) finishes the sign in and
    # returns to the page that started it, so the cards can post IDs
    cfg["oauth"] = page_identify.oauth()
    inat = (page_identify.ASSETS / "identify_inat.js").read_text()
    config = json.dumps(cfg).replace("<", "\\u003c")
    for key, value in {
        "__SITE_CSS__": page_nav.CSS,
        "__SITE_NAV__": page_nav.nav(
            POLLINATION_NAME if kind == "pollination" else PAGE_NAME,
            account=True,
            region="Canada" if "provinces" in cfg else "BC",
        ),
        "__EATING_CSS__": (ASSETS / "eating.css").read_text().rstrip(),
        "__CONFIG__": config,
        "__MAP_GROUPS__": (ASSETS.parent / "map_assets" / "map_groups.js").read_text(),
        "__EATING_PICKER_JS__": (ASSETS / "eating_picker.js").read_text(),
        "__EATING_CORE_JS__": (ASSETS / "eating_core.js").read_text(),
        "__FOOD_LOOP_JS__": (ASSETS / "food_loop.js").read_text(),
        "__FOOD_SEARCH_JS__": search,
        "__INAT_JS__": inat,
        "__EATING_JS__": (ASSETS / "food_web.js").read_text(),
    }.items():
        html = html.replace(key, value)
    return page_nav.bc_links(html) if "provinces" in cfg else html


def build(out_dir: str | Path, data_url: str = "") -> Path | None:
    """predation.html and the food-web.html and eating.html redirects in `out_dir`; None without
    both data files. pollination.html joins them when its two data files are there. Outside BC
    only pollination.html, or None without its data files."""
    out = Path(out_dir)
    if foodweb.PLACE_ID != foodweb.BC_PLACE_ID:
        if not (out / POLLINATION_OBS).exists() or not (out / POLLINATION_METAWEB).exists():
            return None
        (target := out / POLLINATION_NAME).write_text(render(kind="pollination"))
        return target
    if not (out / OBS_FILE).exists() or not (out / METAWEB_FILE).exists():
        return None
    for old in OLD_NAMES:
        (out / old).write_text(REDIRECT)
    pollen = (out / POLLINATION_OBS).exists() and (out / POLLINATION_METAWEB).exists()
    if pollen:
        (out / POLLINATION_NAME).write_text(render(kind="pollination"))
    target = out / PAGE_NAME
    target.write_text(render(data_url))
    return target


if __name__ == "__main__":
    import sys

    out = build(sys.argv[1], *sys.argv[2:3])  # an optional atlas data URL, as for atlas_search_page
    print(out or "needs foodweb-obs.json and metaweb.json in the directory")
