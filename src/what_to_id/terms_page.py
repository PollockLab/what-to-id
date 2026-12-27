"""The How it works page, terms.html: the glossary's terms and each view's own explanation.

    python -m what_to_id.terms_page --out SITE_DIR [--data-url URL] [--study study.json]

The only way in is the More link of a toggletip (glossary.py), so it has no tab. The view
explanations are read from the templates of their pages at build time, never retyped.
"""

from __future__ import annotations

import argparse
import json
import re
from html import escape
from pathlib import Path

from what_to_id import page_identify, page_nav, terms_methods
from what_to_id.glossary import GLOSSARY
from what_to_id.inat import PLACE_ID
from what_to_id.page_method import METHOD_CSS, METHOD_JS
from what_to_id.page_rotation import read_study

HERE = Path(__file__).parent
TOC_CSS = (HERE / "terms_assets/toc.css").read_text()
TOC_JS = (HERE / "terms_assets/toc.js").read_text()
# A first photo and the Batches notice in French, folded; it opens by itself for a French reader.
FRENCH = (HERE / "terms_assets/french.html").read_text()
FRENCH_JS = """(function(){var l;try{l=localStorage.getItem('wtid-lang');}catch(e){}
l=(/[?&]lang=(en|fr)(?:&|$)/.exec(location.search)||[])[1]||l||navigator.language||'';
if(!/^fr/i.test(l))return;document.getElementById('fr').open=true;
if(location.hash==='#study')location.replace('#fr-study');})();"""
PAGE_NAME = "terms.html"
# Labels the key does not give, after "id" is read as "ID". Levels use the Identify names.
LABELS = {
    "research-grade": "Research Grade",
    "globi": "GloBI",
    "match-n": "Match number",
    "observer-filter": "Only records the user observed",
    "my-taxa": "Only the user's genera",
    "my-taxa-first": "Your genera first",
    "not-identified-by-me": "Hide records the user identified",
    "all-of-bc": "All of BC",
    "best-match": "Best match",
    **{
        "level-" + re.sub("[^a-z]+", "-", name.lower()).strip("-"): name
        for _, name, _ in page_identify.LEVELS
    },
    # keys from the earlier five levels: the first is a tab, the rest Might be wrong's kinds
    "level-clear-matches": page_identify.LEVELS[0][1],
    "level-might-be-mislabelled": "Might be mislabelled",
    "level-odd-shots": "Odd shots",
    "level-close-calls": "Close calls",
}
GROUPS = {
    "Records": [
        *("needs-id", "research-grade", "left-needs-id", "batch", "identify-only"),
        "identify-keys",
        *("location-hidden", "location-uncertain", "location-accuracy"),
        *("observed", "uploaded", "seasonality", "introduced", "threatened", "agreeing-ids"),
    ],
    "Levels": [  # the tabs in Identify's order, each kind under its tab
        *("levels", "level-clear-matches", "level-might-be-wrong"),
        *("level-might-be-mislabelled", "level-odd-shots", "level-close-calls"),
        "level-narrow-it-down",
    ],
    "Map filters": [
        *(
            "your-selection",
            "life-groups",
            "taxa-filter",
            "observer-filter",
            "my-taxa-first",
            "my-taxa",
            "not-identified-by-me",
        ),
        *("colour-by-levels", "colour-by-groups", "in-view", "all-of-bc", "your-groups"),
    ],
    "Views": [
        *("photo-space", "taxonomy", "confused-pairs", "closest-matches", "match-n", "cosine"),
        *("clade", "globi", "backlog-per-identifier", "share-needing-id", "identified-to-rank"),
    ],
    "Prioritize": ["level-order", "best-match", "survey-days"],
}
CSS = (
    """
body{margin:0;background:var(--bg);color:var(--ink);
  font:16px/1.55 Inter,system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:55ch;margin:0 auto;padding:16px}  /* about 75 characters a line */
main p,main dd,main li{text-wrap:pretty}
h1{font-size:28px;line-height:1.2;margin:8px 0}h2{font-size:22px;line-height:1.25;margin:32px 0 8px}
h3{font-size:18px;margin:24px 0 6px}
a{color:var(--bar)}dt{font-weight:650;margin-top:10px;scroll-margin-top:16px}dd{margin:2px 0 0}
code{font-size:14px;word-break:break-all}ol.refs{padding-left:20px}ol.refs li{margin:4px 0}
.use{border:1px solid var(--line);border-left:4px solid var(--bar);padding:2px 12px;margin:12px 0}
table.eval{border-collapse:collapse;font-size:15px;font-variant-numeric:tabular-nums}
figure,.evalwrap{margin:12px 0;overflow-x:auto}
figure svg{width:100%;min-width:560px;height:auto;font-size:14px;fill:var(--ink)}
figcaption{font-size:15px;color:var(--muted,inherit)}
table.eval th,table.eval td{border-bottom:1px solid var(--line);padding:4px 8px;text-align:left}
dt:target{background:var(--chip);outline:3px solid var(--bar);outline-offset:2px;border-radius:3px;
  margin-inline:-6px;padding:2px 6px}
.how{--mut:var(--muted);--acc:var(--bar)}
#fr>summary{cursor:pointer;font-weight:650;padding:10px 0}
@media print{#toc,.anc,#fr>summary{display:none!important}
.doc{display:block!important;padding:0!important}main{max-width:none!important;padding:0!important}}
""".strip()
    + "\n"
    + TOC_CSS.strip()
)
START = """<h2 id="start">Identify a first photo</h2>
<ol>
<li>Open <a href="identify.html#lvl=b">Batches</a> and pick a group you know.</li>
<li>Open a photo. Its current label and similar species show beside it, with reference photos.</li>
<li>Agree with the label if you recognise the species, or give your own name. A genus or a family
helps when the photo does not show the species.</li>
<li>Skip the photo if you cannot tell.</li>
</ol>"""
# The steps Identify's own How it works row gives, for a site whose Identify has no such row.
STEP = "<ol>\n<li>Sign in on Identify, so your IDs count for the project.</li>\n"
STEP_FR = "<ol>\n<li>Connectez-vous pour que vos identifications comptent pour le projet.</li>\n"
BATCH = (
    "<li>Skip",
    "<li>Or open the whole batch on iNaturalist and come back here after.</li>\n<li>Skip",
)
BATCH_FR = (
    "<li>Passez",
    "<li>Ou ouvrez tout le lot sur iNaturalist, puis revenez ici.</li>\n<li>Passez",
)
# Linked from Batches on Identify: what the study changes, records and asks.
STUDY = """<h2 id="study">How Batches rotates</h2>
<p><a href="identify.html#lvl=b">Batches</a> on Identify serves records in a rotation. The
records are split by chance into lists, and each list puts its records in its own order. Your
browser takes the lists in a random order, drawn once, and each press of Next batch shows a
batch from the list you have had least so far, over all groups and days. Within a list your
browser starts at a random batch, also drawn once. Nothing else is randomized.</p>
<p>What is recorded: the identifications people make, which are public on iNaturalist, and the
batches your browser was served, which stay in your browser unless you press Download my
batches. The site also keeps anonymous counts of use with GoatCounter, such as how many batches
and cards were served and which tabs were opened. A count never holds a login or a record.
__SIGN_IN__</p>
<p>Taking part is just identifying as usual. There is nothing to sign up for, and you can stop
at any time.</p>"""
# The "How the test works" fold stays hidden while the pre-registration is on hold.
SHOW_TEST_FOLD = False
# Shown only while Identify offers Sign in (page_identify.INAT_CLIENT_ID).
SIGN_IN = (
    "If you sign in with iNaturalist, you stay signed in on this browser until you sign out or"
    " iNaturalist's token expires, after about a day, and the IDs you post from a card go straight"
    " to iNaturalist. If you tick Keep me signed in on this device, this browser also keeps a key"
    " to your iNaturalist account, which does not expire by itself. The site sends that key only to"
    " iNaturalist, to renew your sign-in. Signing out deletes it here and asks"
    " iNaturalist to cancel it. After 30 days without a visit it is no longer used, and your next"
    " visit does the same. Some browsers, such as Safari, delete it sooner without cancelling it."
    " You can cancel it yourself in your iNaturalist account settings. Do not tick the box on"
    " a shared computer."
)
SIGN_IN_FR = (
    "Si vous vous connectez avec iNaturalist, votre session reste ouverte dans ce navigateur"
    " jusqu'à ce que vous vous déconnectiez ou que le jeton d'iNaturalist expire, après environ un"
    " jour, et les identifications que vous publiez à partir d'une carte vont directement sur"
    " iNaturalist. Si vous cochez Rester connecté sur cet appareil, ce navigateur conserve aussi"
    " une clé de votre compte iNaturalist, qui n'expire pas d'elle-même. Le site n'envoie cette clé"
    " qu'à iNaturalist, pour renouveler votre connexion. La déconnexion l'efface ici et demande à"
    " iNaturalist de l'annuler. Après 30 jours sans visite, elle n'est plus utilisée, et votre"
    " visite suivante fait de même. Certains navigateurs, comme Safari, l'effacent plus tôt sans"
    " l'annuler. Vous pouvez l'annuler vous-même dans les paramètres de votre compte iNaturalist."
    " Ne cochez pas la case sur un ordinateur partagé."
)


def label(key: str) -> str:
    return LABELS.get(key) or re.sub(r"\bid(s?)\b", r"ID\1", key.replace("-", " ").capitalize())


def index(body: str) -> tuple[str, str]:
    """(body, toc): every h2 and h3 gets an id (existing ones kept) and a hover anchor link."""
    seen = set(re.findall(r'\bid="([^"]+)"', body))
    entries = []

    def head(m: re.Match) -> str:
        tag, attrs, inner = m.groups()
        text = re.sub(r"<[^>]+>", "", inner)
        found = re.search(r'id="([^"]+)"', attrs)
        slug = found.group(1) if found else re.sub("[^a-z0-9]+", "-", text.lower()).strip("-")
        while not found and slug in seen:
            slug += "-section"
        seen.add(slug)
        entries.append((int(tag[1]) - 2, slug, text))
        link = f'<a class="anc" href="#{slug}" aria-label="Link to {escape(text)}">#</a>'
        return f'<{tag} id="{slug}">{inner}{link}</{tag}>'

    body = re.sub(r"<(h[23])((?: id=\"[^\"]+\")?)>(.*?)</\1>", head, body, flags=re.S)
    items, depth = "<ol>", 0  # an h3 list nests inside the h2 entry before it
    for i, (level, slug, text) in enumerate(entries):
        if i:
            items += "<ol>" if level > depth else "</li></ol></li>" if level < depth else "</li>"
        depth = level
        items += f'<li><a href="#{slug}">{text}</a>'
    return body, items + "</li></ol>" * (depth + 1)


def _cut(source: str, pattern: str) -> str:
    """The first group of `pattern` in `source`, or a clear error when the template moved."""
    m = re.search(pattern, source, re.S)
    if not m:
        raise ValueError(f"terms_page: cannot find {pattern!r}; did its template change?")
    return m.group(1).strip()


def views(
    dates: dict | None = None, region: str = "BC", space: bool = False
) -> list[tuple[str, str, str]]:
    """(id, heading, html) of each explanation, copied from its page's template. The national
    page (`region` Canada) marks the views only BC has: the photo space too, unless `space` says
    the national one was built."""
    bc = "" if region == "BC" else " (BC)"
    identify = _cut(
        page_identify.render(dates=dates),
        r'<details class="about" id="about"><summary>About</summary>(.*?)</details>',
    )
    confusion = _cut(
        (HERE / "confusion_assets/confusion.html").read_text(),
        r"<summary>How this list is made</summary>(.*?)</details>",
    )
    confusion = re.sub(r"<dt>Built</dt><dd>__BUILT__</dd>\s*", "", confusion)  # set per build
    tree = _cut((HERE / "tree_assets/tree.html").read_text(), r'<p id="about" hidden>(.*?)</p>')
    tree = tree.replace("__POOL_DATE__", "").replace("__REGION__", region)  # set per build
    honest = _cut(
        (HERE / "embeddings_assets/embeddings.html").read_text(),
        r'<p class="note" id="honest">(.*?)</p>',
    )
    honest = honest.replace('<span id="fid"></span> ', "")  # filled by the page's script
    return [
        ("identify", "Identify", identify),
        ("confused-pairs-method", f"Confused pairs{bc}: how this list is made", confusion),
        ("taxonomy-about", "Taxonomy", f"<p>{tree}</p>"),
        ("photo-space-honest", f"Photo space{'' if space else bc}", f"<p>{honest}</p>"),
    ]


def render(
    dates: dict | None = None,
    manifest: dict | None = None,
    data_url: str | None = None,
    study: dict | None = None,
    space: bool = False,
) -> str:
    """The page; ``study`` (page_rotation's study.json) adds the test's fold under The study, and
    ``space`` says the site has its own photo space (see `views`)."""
    region = "BC" if PLACE_ID == 7085 else "Canada"
    terms = []
    for group, keys in GROUPS.items():
        items = []
        for k in keys:
            use = GLOSSARY[k][1]
            text = escape(page_nav.worded(k, region)) + (f" {escape(use)}" if use else "")
            name = label(k).replace("All of BC", f"All of {region}")
            items.append(f'<dt id="{k}">{escape(name)}</dt><dd>{text}</dd>')
        terms.append(f"<h3>{escape(group)}</h3>\n<dl>{''.join(items)}</dl>")
    fold = (
        # the fold's heading and references ids would repeat the Methods section's
        study["methods"]
        .replace('<h3 id="methods">', '<h3 id="study-methods">')
        .replace('"methods-refs"', '"study-methods-refs"')
        .replace('"#methods-refs"', '"#study-methods-refs"')
        + f"<style>{METHOD_CSS}</style><script>{METHOD_JS}</script>"
        if SHOW_TEST_FOLD and study and study.get("methods")
        else ""
    )
    how = "\n".join(
        f'<section id="{i}"><h3>{escape(h)}</h3>\n{body}</section>'
        for i, h, body in views(dates, region, space)
    )
    body = (
        '<h1 class="vh">How it works</h1>\n'
        '<h2 id="about">What to ID</h2>\n'
        "<p>What to ID helps iNaturalist identifiers choose which records that need an ID to work "
        "on next. This site orders the records. The IDs go to iNaturalist, from here if you are "
        "signed in, otherwise on the record's own page. Batches serves records in a rotation of "
        "lists, each with its own order, taken in turn.</p>\n"
        f"{START}\n"
        f"<h2>How each view works</h2>\n{how}\n"
        '<h2 id="glossary">Glossary</h2>\n'
        '<div id="find" hidden><label for="find-q">Find a term</label>'
        '<input id="find-q" type="search" autocomplete="off">'
        '<p id="find-n" role="status"></p></div>\n'
        f'<div id="glossary-list">{chr(10).join(terms)}</div>\n'
        f"{STUDY.replace('__SIGN_IN__', SIGN_IN if page_identify.INAT_CLIENT_ID else '')}\n{fold}\n"
        '<h2 id="methods">Methods</h2>\n'
        f"{terms_methods.render(manifest, data_url, dates, region)}\n"
        f'<p>Planning a bioblitz? See <a href="{page_nav.BLITZ}" target="_blank" rel="noopener">'
        'Where to Blitz\u00a0<span aria-hidden="true">\u2197</span>'
        '<span class="site-vh"> (opens in a new tab)</span></a>.</p>\n'
    )
    body, toc = index(body)
    french = FRENCH.replace("__SIGN_IN_FR__", SIGN_IN_FR if page_identify.INAT_CLIENT_ID else "")
    if region != "BC":  # Canada's Identify has no steps of its own: all of them are here
        body, french = body.replace("<ol>\n", STEP, 1), french.replace("<ol>\n", STEP_FR, 1)
        body, french = body.replace(*BATCH), french.replace(*BATCH_FR)
    body = body.replace("</h1>\n", f"</h1>\n{french}<script>{FRENCH_JS}</script>\n", 1)
    html = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        "<title>How it works</title>\n"
        f"<style>\n{page_nav.CSS}\n{page_nav.HELP_CSS}\n{CSS}\n</style></head>"
        "<body data-anchors>\n"
        f'{page_nav.nav(PAGE_NAME, region=region)}<div class="doc">\n'
        f'<details id="toc"><summary>On this page</summary><nav aria-label="On this page">{toc}'
        f'</nav></details>\n<main id="main-content">\n{body}</main></div>\n'
        f"{page_nav.footer()}<script>{TOC_JS}</script></body></html>\n"
    )
    return html if region == "BC" else page_nav.bc_links(html)


def build(
    out_dir: str | Path, data_url: str | None = None, study: str | Path | None = None
) -> Path:
    """Write ``terms.html`` into ``out_dir`` and return its path; ``study`` a study.json."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    dates = out / page_identify.DATES_NAME
    manifest = terms_methods.fetch_manifest(data_url) if data_url else None
    target = out / PAGE_NAME
    target.write_text(
        render(
            json.loads(dates.read_text()) if dates.exists() else None,
            manifest,
            data_url,
            read_study(study) if study else None,
            (out / "embeddings.html").exists(),
        )
    )
    return target


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m what_to_id.terms_page", description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="site directory")
    parser.add_argument("--data-url", help="atlas base URL holding manifest.json, for Methods")
    parser.add_argument("--study", type=Path, help="study.json (page_rotation), for The study")
    args = parser.parse_args()
    print(build(args.out, args.data_url, args.study))


if __name__ == "__main__":
    main()
