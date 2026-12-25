"""The Identify page: every pool record at its level, as a narrow column of cards.

    python -m what_to_id.page_identify --out SITE_DIR [--map-url map.html] [--study study.json]

It writes identify.html (every script inlined) and reads, at view time, the map's pool shards and
the levels `pool_levels` wrote beside them (pool-levels.bin, pool-levels-looks.bin and, for the
range maps, pool-levels-range.bin when it was written). The selection is the map's: dates, months,
groups, taxa and the rest of the hash, the area (``wtid-area``) and the lasso's ids
(``wtid-keep``), through the same MapFilter the map and the photo space use. With ``--study``
(page_rotation's study.json) the page opens on the Batches tab, which serves the study's batches
as cards.
"""

from __future__ import annotations

import argparse
import gzip
import html as htmllib
import json
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path
from urllib.parse import urljoin

from what_to_id import page_nav, site_files
from what_to_id.inat import PLACE_ID
from what_to_id.page_deal import DEAL
from what_to_id.page_rotation import read_study

# The page's region words, for WHAT_TO_ID_PLACE_ID as the pool was built (7085 is BC, else Canada):
# English, long English, French bare / "in" / "of". The assets carry them as TOKENS.
REGIONS = {
    True: ("BC", "British Columbia", "C.-B.", "en C.-B.", "de la C.-B."),
    False: ("Canada",) * 2 + ("Canada", "au Canada", "du Canada"),
}
TOKENS = ("__REGION__", "__REGION_LONG__", "__FR__", "__IN_FR__", "__OF_FR__")


def _fold(bar: str, upto: int) -> str:
    """Identify's page links stay a Menu button to `upto` px: `bar` is too narrow for the row."""
    return f"""
@media (min-width:900px) and (max-width:{upto}px){{{bar} .hm>button{{display:inline-flex}}
  {bar} .acctw{{display:none}}
  {bar} .hm ul{{display:block!important;position:absolute;padding:4px;background:var(--panel);
    border:1px solid var(--line);box-shadow:var(--shadow)}}
  {bar} .hm ul[hidden]{{display:none!important}}}}"""


# the open compare panel (at most 920px) leaves the bar its full 1100px from 2020px on
FOLD_CSS = _fold(".appbar", 1099) + _fold(".cpon .appbar", 2019)
# the French links leave no room for the account button's second half
FOLD_CSS += "\nhtml[lang=fr] .appbar .acctw{display:none}"
# nor for the full gaps between them: the row wrapped by 3px
FOLD_CSS += "\n@media (min-width:1100px){html[lang=fr] .appbar .hm li a{padding-inline:7px}}"


# The French words only BC's pages show, as the word files mark them: left out of Canada's pages.
BC_WORDS = re.compile(r"(?ms)^// BC only\n.*?^// end BC only\n")


def fill_region(text: str, bc: bool) -> str:
    if not bc:
        text = BC_WORDS.sub("", text)
    for key, value in zip(TOKENS, REGIONS[bc], strict=True):
        if value.endswith("."):  # "C.-B." ending a sentence: its own period is the sentence's
            text = text.replace(key + ".", value)
        text = text.replace(key, value)
    return text


HERE = Path(__file__).parent
ASSETS = HERE / "identify_assets"
PAGE_NAME = "identify.html"
DATES_NAME = "pool-levels-dates.json"  # written by `pool_levels` beside the levels
FIRST_NAME = "pool-levels-first.bin"  # likewise: the first cards, drawn while the pool loads
# BAND in identify_gaps.js: a visitor's first cards come from this many, in their own order
SNAP_N = 120
# The group of records labelled above species whose photo points to one species of the label.
# A placeholder name: rename it here and nowhere else.
NARROW_LABEL = "Narrow it down"
# (level as in identify.LEVEL_NAMES, name, one line for the page)
LEVELS = (
    (
        1,
        "Easy confirms",
        "These match their label best among their species. Confirm many in one go.",
    ),
    (
        5,
        "Might be wrong",
        "The photo is a hard shot, or another species matches it about as well or better."
        " Check whether the label is right.",
    ),
    (
        3,
        NARROW_LABEL,
        "Labelled above species, and the photo points to one species of it. Take it to species.",
    ),
)
# The tab of every record that needs an ID, level or not (hash lvl=all): not a level, so not in
# LEVELS
ALL_TAB = (6, "All needing ID", "Every record that needs an ID, with a level or not, newest first.")
# The kinds a tab shows, in order: Might be wrong (5) lists might-be-mislabelled records by margin,
# then odd shots, then close calls. This order beat interleaving the three by rank on crowd
# corrections (AUC +0.028 [0.013, 0.044], 10-15 to 11-03 BC; in-sample, chosen on that cohort).
MERGE = {5: (5, 4, 2)}
# (level, the kind control's name) for Might be wrong's kinds
KINDS = ((5, "Might be mislabelled"), (4, "Odd shots"), (2, "Close calls"))
# GoatCounter's script, pinned (sha384 of https://gc.zgo.at/count.v4.js on 2026-11-05)
GOATCOUNTER_JS = "https://gc.zgo.at/count.v4.js"
GOATCOUNTER_SRI = "sha384-nRw6qfbWyJha9LhsOtSb2YJDyZdKvvCFh0fJYlkquSFjUxp9FVNugbfy8q1jdxI+"
# The iNaturalist OAuth app (PKCE, no secret) that posts identifications as the viewer.
# iNaturalist app 1180 (public, not a secret). Empty hides Sign in, and the cards keep their
# Identify links. The app's redirect URI must be INAT_REDIRECT exactly.
INAT_CLIENT_ID = "12y4atxyYsJTjY6ZN3K6Q0zDC81Wc5V4Si37A6NHX7w"
INAT_REDIRECT = "https://id.openbiodiversity.ca/identify.html"
# The iNaturalist Traditional Project that collects every observation identified from these
# pages: {"id": its number or slug, "title": its name}. Empty, nothing is added. The project
# must let any user add observations (not curators only).
INAT_PROJECT: dict = {"id": 319905, "title": "ID the Gap"}


LANGS = '<a lang="en" href="#en">English</a></span>'


def no_intro(html: str) -> str:
    """The page without its How it works row (Canada's: the menu's How it works has the steps),
    and without the phone's move of About under it, so About stays beside the count."""
    html, n = re.subn(r'<details id="intro".*?</details>\n?', "", html, count=1, flags=re.S)
    move = "$('intro').querySelector('p').append(' ',$('helpb'));"
    if not n or move not in html:
        raise ValueError("page_identify: cannot find the intro row; did its template change?")
    return html.replace(move, "", 1)


def region_a(attrs: str = "") -> str:
    if page_nav.root_is_canada():
        href, label = "../identify.html", "Canada"
    else:
        href, label = "canada/identify.html", "Canada (preview)"
    return f'<a {attrs}href="{href}" onclick="this.hash=location.hash">{label}</a>'


def region_link() -> str:
    """BC's header link to Canada's Identify page; the hash (level, record) goes along."""
    return (
        region_a('class="rgnl" ')
        + "<style>.rgnl{font-size:12px;color:var(--muted);display:inline-block;padding:11px 2px}"
        "@media (pointer:coarse){.rgnl{padding:14px 6px;min-width:44px;text-align:center}}"
        # phones: no room in the header, so it moves into the Menu and the BC first screen stays put
        "@media (max-width:480px){.rgnl{display:none}}@media (min-width:481px){.rgnm{display:none}}"
        "</style>"
    )


# The root's Identify page was BC's, and links to it live on: one that asks for what the Canada page
# lacks goes on to bc/, with its query. That is a level tab, and every filter when it has no map.
def old_links(has_map: bool, levelled: bool) -> str:
    if has_map and levelled:
        return ""
    keys = "lvl=[1-5]"
    if not has_map:
        keys += (
            "|lvl=all|(by|from|to|months|groups|only|acc|taxa|user|umode|umin|area|park|bcpark"
            "|projects|risk|inv|conf|rg)="
        )
    return (
        f"<script>if(/[#&]({keys})/.test(location.hash))"
        "location.replace('bc/identify.html'+location.search+location.hash);</script>\n"
    )


def oauth() -> dict:
    """The sign-in config of every page that posts IDs (read at build, so tests can patch it)."""
    return {"client": INAT_CLIENT_ID, "redirect": INAT_REDIRECT, "project": INAT_PROJECT}


SCRIPTS = {
    "__IDENTIFY_FR__": ASSETS / "identify_fr.js",
    "__IDENTIFY_I18N__": ASSETS / "identify_i18n.js",
    "__IDENTIFY_SETTINGS__": ASSETS / "identify_settings.js",
    "__ATLAS_SEARCH_META__": HERE / "atlas_search_assets" / "atlas_search_meta.js",
    "__MAP_TAXA__": HERE / "map_assets" / "map_taxa.js",
    "__MAP_CHIPS__": HERE / "map_assets" / "map_chips.js",
    "__IDENTIFY_LINKS__": HERE / "map_assets" / "identify_links.js",
    "__MAP_RINGS__": HERE / "map_assets" / "map_rings.js",
    "__MAP_AREA__": HERE / "map_assets" / "map_area.js",
    "__TAXON_TREE__": HERE / "embeddings_assets" / "taxon_tree.js",
    "__GROUP_LIST__": HERE / "map_assets" / "group_list.js",
    "__MAP_HIST__": HERE / "map_assets" / "map_hist.js",
    "__MAP_TIME__": HERE / "map_assets" / "map_time.js",
    "__MAP_GROUPS__": HERE / "map_assets" / "map_groups.js",
    "__MAP_FILTER__": HERE / "map_assets" / "map_filter.js",
    "__EMBEDDINGS_LAYOUT__": HERE / "embeddings_assets" / "embeddings_layout.js",
    "__FETCH_ONCE__": HERE / "site_assets" / "fetch_once.js",
    "__SPACE_MASK__": HERE / "embeddings_assets" / "space_mask.js",
    "__IDENTIFY_RANGES__": ASSETS / "identify_ranges.js",
    "__MAP_USER__": HERE / "map_assets" / "map_user.js",
    "__MAP_PROJECTS__": HERE / "map_assets" / "map_projects.js",
    "__MAP_ONLY__": HERE / "map_assets" / "map_only.js",
    "__IDENTIFY_ONLY__": ASSETS / "identify_only.js",
    "__IDENTIFY_UNCONFIRMED__": ASSETS / "identify_unconfirmed.js",
    "__IDENTIFY_COMPARE_TEXT__": ASSETS / "identify_compare_text.js",
    "__IDENTIFY_ZOOM__": ASSETS / "identify_zoom.js",
    "__IDENTIFY_REFS__": ASSETS / "identify_refs.js",
    "__IDENTIFY_WHY__": ASSETS / "identify_why.js",
    "__IDENTIFY_COMPARE__": ASSETS / "identify_compare.js",
    "__IDENTIFY_STUDY__": ASSETS / "identify_study.js",
    "__IDENTIFY_INAT__": ASSETS / "identify_inat.js",
    "__IDENTIFY_NARROW__": ASSETS / "identify_narrow.js",
    "__IDENTIFY_GAPS__": ASSETS / "identify_gaps.js",
    "__IDENTIFY_WWW__": ASSETS / "identify_www.js",
    "__IDENTIFY_PROGRESS__": ASSETS / "identify_progress.js",
    "__IDENTIFY_FLOW__": ASSETS / "identify_flow.js",
    "__IDENTIFY_CARD__": ASSETS / "identify_card.js",
    "__IDENTIFY_WHERE__": ASSETS / "identify_where.js",
    "__GROUP_ICONS__": ASSETS / "group_icons.js",
    "__IDENTIFY_SUGGEST__": ASSETS / "identify_suggest.js",
    "__IDENTIFY_BAR__": ASSETS / "identify_bar.js",
    "__IDENTIFY_SHELL__": ASSETS / "identify_shell.js",
    "__IDENTIFY_DECODE__": ASSETS / "identify_decode.js",
    "__IDENTIFY_AGREE__": ASSETS / "identify_agree.js",
    "__IDENTIFY_PHOTOS__": ASSETS / "identify_photos.js",
    "__IDENTIFY_BATCH__": ASSETS / "identify_batch.js",
    "__IDENTIFY_LIST__": ASSETS / "identify_list.js",
    "__IDENTIFY_LISTED__": ASSETS / "identify_listed.js",
    "__IDENTIFY_POOL__": ASSETS / "identify_pool.js",
    "__IDENTIFY_TABS__": ASSETS / "identify_tabs.js",
    "__IDENTIFY_APP__": ASSETS / "identify_app.js",
}


def _day(iso: str | None) -> str | None:
    if not iso:
        return None
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%B %Y}"


def analytics(code: str | None) -> str:
    """GoatCounter's counting script for site ``code`` (``<code>.goatcounter.com``), or nothing."""
    if not code:
        return ""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,49}", code):
        raise ValueError(f"not a GoatCounter site code: {code!r}")
    return (
        # the counter sends location.search with every hit: no page view on the ?code=… return
        "<script>if(/[?&]code=/.test(location.search))window.goatcounter={no_onload:true};</script>"
        f'<script data-goatcounter="https://{code}.goatcounter.com/count" '
        """data-goatcounter-settings='{"allow_frame":true}' async """
        f'src="{GOATCOUNTER_JS}" integrity="{GOATCOUNTER_SRI}" crossorigin="anonymous"></script>'
    )


def render(
    map_url: str = "map.html",
    dates: dict | None = None,
    first: str | None = None,
    goatcounter: str | None = None,
    study: str | None = None,
    snap: list[dict] | None = None,
    has_map: bool = True,
    levelled: bool = True,
    similar: str | None = None,
) -> str:
    """The page; `dates` is `pool_levels.scoring_dates` output, for the About; `first` the URL of
    the first cards beside the map, None without them; `goatcounter` a GoatCounter site code,
    None for no counting; `study` the URL of the study file, None for no Batches tab; `snap` the
    default list's first observations as `snapshot` returns them; `has_map` False for a site
    with no map or levels (Batches only); `levelled` False for a pool no record of which has a
    level yet (no embeddings): the level tabs are left out until they have records; `similar` the
    URL of the look-alikes file (look_alikes.py), None to ask iNaturalist for them all."""
    bc = PLACE_ID == 7085
    photos, scored = _day((dates or {}).get("photos")), _day((dates or {}).get("scored"))
    when = f"Photos downloaded on {photos}" if photos else ""
    if scored:
        when = f"{when}, scored on {scored}" if when else f"Scored on {scored}"
    updated = _day((dates or {}).get("updated"))
    if (
        when and updated
    ):  # the daily run: without it the page reads as last touched on the dates above
        when = f"{when}. Updated daily with new records, last on {updated}"
    no_score = (  # the daily run scores new records, so "not in the download" no longer explains it
        # Canada's table holds records of every year
        "the record has no score yet (its photo has not been scored, or it is new and the "
        "daily update has not reached it)"
        if not bc
        else "the record has no score yet (new records are scored in the daily update, which can "
        "take a day or two to reach them)"
        if updated
        else f"the record was not in the {photos or 'last'} photo download "
        "(most were added after it)"
    )
    html = (ASSETS / PAGE_NAME).read_text()
    # the page fetches these same origin with default credentials: as=fetch crossorigin matches.
    # A script writes them, as Batches (#lvl=b) reads neither
    urls = [urljoin(map_url, f) for f in (site_files.META_NAME if has_map else None, first) if f]
    preload = (
        "<script>if(!/[#&]lvl=b(&|$)/.test(location.hash))"
        + json.dumps(urls).replace("</", "<\\/")
        + ".forEach(function(u){var l=document.createElement('link');l.rel='preload';l.as='fetch';"
        "l.crossOrigin='';l.href=u;document.head.appendChild(l);});</script>"
        if urls  # no map, no map-meta.json
        else ""
    ) + (
        # cold phones pay a handshake per origin before the first cards' API call and photos
        '<link rel="preconnect" href="https://api.inaturalist.org" crossorigin>'
        '<link rel="preconnect" href="https://inaturalist-open-data.s3.amazonaws.com">'
        '<link rel="preconnect" href="https://static.inaturalist.org">'
    )
    for key, value in {
        "__PRELOADS__": preload,
        "__SITE_CSS__": f"{page_nav.CSS}\n{page_nav.HELP_CSS}{FOLD_CSS}",
        "__SITE_NAV__": page_nav.help_bar(region="BC" if bc else "Canada").replace(
            "· BC<"
            if bc
            else '<span class="site-bc">\u00a0· BC</span>',  # Canada shows on a phone too
            "· __REGION__<" if bc else "\u00a0· __REGION__",
        ),
        "__IDENTIFY_RANGES_CSS__": (ASSETS / "identify_ranges.css").read_text().rstrip(),
        "__MAP_AREA_CSS__": (HERE / "map_assets" / "map_area.css").read_text().rstrip(),
        "__MAP_PANELS_CSS__": (HERE / "map_assets" / "map_panels.css").read_text().rstrip(),
        "__IDENTIFY_COMPARE_CSS__": (ASSETS / "identify_compare.css").read_text().rstrip(),
        "__IDENTIFY_UI_CSS__": (ASSETS / "identify_ui.css").read_text().rstrip(),
        "__IDENTIFY_SHELL_CSS__": (ASSETS / "identify_shell.css").read_text().rstrip(),
        "__IDENTIFY_BAR_CSS__": (ASSETS / "identify_bar.css").read_text().rstrip(),
        "__IDENTIFY_SUGGEST_CSS__": (ASSETS / "identify_suggest.css").read_text().rstrip(),
        "__CONFIG__": json.dumps(
            {
                "map": has_map,
                "keys": "" if bc else "-ca",  # Batches storage key suffix
                "bc": bc,  # off: the BC-only lists (at risk, introduced, parks) are hidden
                "place": PLACE_ID,
                "mapUrl": map_url,
                "levels": (*LEVELS, ALL_TAB) if levelled else (ALL_TAB,),
                "merge": MERGE,
                "kinds": KINDS,
                "first": first,
                "study": study and urljoin(map_url, study),
                "deal": DEAL,
                "oauth": oauth(),
                "snap": snap or [],
                "similar": similar and urljoin(map_url, similar),
            }
        ).replace("<", "\\u003c"),
        **{f"__LEVEL_{n}__": name for n, name, _ in LEVELS},
        "__SCORING_DATES__": f"{when}." if when else "",
        "__NO_SCORE__": no_score,
        "__ANALYTICS__": analytics(goatcounter),
    }.items():
        html = html.replace(key, value)
    for key, path in SCRIPTS.items():
        html = html.replace(key, path.read_text())
    if not bc:
        html = page_nav.bc_links(html)
        if page_nav.root_is_canada():
            html = html.replace("<title>", old_links(has_map, levelled) + "<title>", 1)
    if bc:  # Canada reaches BC by the province pick in Where
        html = html.replace(LANGS, LANGS + region_link(), 1)
        menu = '<ul id="hmenu" hidden>'
        html = html.replace(menu, f'{menu}<li class="rgnm">{region_a()}</li>', 1)
    else:
        html = no_intro(html)
    return fill_region(html, bc)  # last: scripts and French carry the tokens


def _place(text: str) -> str:
    """A place name as `place` in atlas_search_meta.js shows it."""
    text = re.sub(r", CA-[A-Z]{2}-[A-Z]{2}(?=,|$)", "", htmllib.unescape(text))
    return re.sub(r", CA-([A-Z]{2})(?=,|$)", r", \1", text)


def snapshot(first: Path, fetch: Callable[[list[int]], list[dict]]) -> list[dict]:
    """The observations of the first SNAP_N cards a cold load draws (no filter, no saved tab:
    `first()` in identify_app.js) from `fetch` (ids -> iNaturalist API v1 results), in the
    compact shape `keep()` in identify_card.js stores, so their photos paint before the API
    answers; the page still checks each. Empty when the fetch fails."""
    s = json.loads(gzip.decompress(first.read_bytes()))["s"][""]
    # none with records: Might be wrong, or All needing ID in an unlevelled pool (BC's has no 6)
    other = ALL_TAB[0] if len(s["total"]) > 6 and not any(s["total"][1:6]) else LEVELS[1][0]
    lv = next((lv for lv, *_ in LEVELS if s["total"][lv]), other)
    lv = MERGE.get(lv, (lv,))[0]  # a tab of several kinds opens on its first kind's list
    try:
        got = fetch([r[0] for r in s["rows"][lv][:SNAP_N]])
    except Exception as e:  # any failure: the page asks iNaturalist itself, as without it
        print(f"page_identify: no snapshot of the first cards: {e}")
        return []
    out = []
    for o in got:
        if o.get("quality_grade") != "needs_id":
            continue
        t, ph = o.get("taxon"), (o.get("photos") or [{}])[0].get("url")
        keys = ("id", "name", "preferred_common_name", "rank_level")
        out.append(
            {
                "s": 1,
                "id": o["id"],
                "quality_grade": o["quality_grade"],
                "observed_on": o.get("observed_on"),
                "place_guess": _place(o.get("place_guess") or "") or None,
                "photos": [{"url": ph}] if ph else [],
                "taxon": t and {k: t.get(k) for k in keys},
                "identifications": [
                    {
                        "current": d.get("current"),
                        "taxon": d.get("taxon") and {"rank_level": d["taxon"].get("rank_level")},
                    }
                    for d in o.get("identifications") or []
                ],
            }
        )
    return out


def _levelled(first: Path) -> bool:
    """Whether any pool record has a level, from the first cards file's per-level totals (1 to 5:
    level 6, All needing ID, counts every record)."""
    return any(json.loads(gzip.decompress(first.read_bytes()))["s"][""]["total"][1:6])


def _publish_study(out: Path, study: dict) -> str:
    """The study less its methods as one hashed file, the same bytes for every viewer; its name."""
    blob = json.dumps(
        {k: study[k] for k in ("build", "day", "names", "lists")}, separators=(",", ":")
    ).encode()
    if (
        out / site_files.MAP_NAME
    ).exists():  # listed in META.files, so `keep` carries it across deploys
        return site_files.publish(out, "study", "study.json", blob).name
    name = site_files.hashed("study.json", blob)
    (out / name).write_bytes(blob)
    return name


def build(
    out_dir: str | Path,
    map_url: str = "map.html",
    goatcounter: str | None = None,
    study: str | Path | None = None,
    fetch: Callable[[list[int]], list[dict]] | None = None,
) -> Path:
    """Write ``identify.html`` into ``out_dir`` and return its path; ``study`` a study.json;
    ``fetch`` (ids -> iNaturalist observations) snapshots the first cards, None for none."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    target = out / PAGE_NAME
    dates = out / DATES_NAME
    has_map = (out / site_files.MAP_NAME).exists()
    first = has_map and site_files.path(out, "first")
    similar = has_map and site_files.path(out, "similar")
    name = study and _publish_study(out, read_study(study))
    html = render(
        map_url,
        json.loads(dates.read_text()) if dates.exists() else None,
        first.name if first else None,
        goatcounter,
        name,
        snapshot(first, fetch) if first and fetch else None,
        has_map,
        not first or _levelled(first),
        similar.name if similar else None,
    )
    target.write_text(html)
    return target


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m what_to_id.page_identify", description=__doc__)
    p.add_argument("--out", type=Path, required=True, help="site directory")
    p.add_argument("--map-url", default="map.html", help="map page whose pool files it reads")
    p.add_argument(
        "--goatcounter",
        help="GoatCounter site code; counts page views and clicks (none: no counting)",
    )
    p.add_argument("--study", type=Path, help="study.json (page_rotation); adds the Batches tab")
    a = p.parse_args(argv)
    from what_to_id.inat import fetch_by_ids  # requests and pandas: the build's, not render's

    path = build(a.out, a.map_url, a.goatcounter, a.study, fetch_by_ids)
    print(f"page_identify: wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
