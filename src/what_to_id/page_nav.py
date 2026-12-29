"""Site header and view switcher shared by every published page. Stdlib only.

scripts/atlas_page.sh runs on a bare python3, so this must not import numpy, pandas or page_map.
`CSS` holds the colour tokens and the shell rules; `nav` returns the skip link, the header and the
script that points the switcher at what the viewer has open, then the toggletips (`explain`).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import UTC, datetime
from html import escape
from pathlib import Path

from what_to_id.glossary import GLOSSARY

# (file, label), one tab per job: Identify, Confused pairs (confusion.html), Predation, Pollination,
# Leaderboard, then Methods.
# Identify holds the map, the photo space and the taxonomy behind its What and Where panels, as
# the full-screen explore.html; that page and map.html, embeddings.html, tree.html and
# search.html keep their URLs and mark Identify as current. Without identify.html the Identify
# tab falls back to the map. Confused pairs exists only when the atlas manifest lists its table,
# and Predation, Pollination and Leaderboard only when their pages were built. The brand links to
# index.html, a copy of the landing page.
PAGES = (
    ("identify.html", "Identify"),
    ("confusion.html", "Confused pairs"),
    ("predation.html", "Predation"),
    ("pollination.html", "Pollination"),
    ("leaderboard.html", "Leaderboard"),
    ("terms.html", "How it works"),
)
OPTIONAL = {"confusion.html", "predation.html", "pollination.html", "leaderboard.html"}
NATIONAL_PAGES = {"explore.html", "leaderboard.html", "pollination.html", "terms.html"}
EXPLORE = "identify.html"
BLITZ = "https://pollocklab.github.io/where-to-blitz/"
SITE = ("https://openbiodiversity.ca/", "openbiodiversity.ca")  # the top-right link
# the site's contour mark, inlined (64x44 PNG) because pages are self-contained
SITE_MARK = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAEAAAAAsCAYAAADVX77/AAAABGdBTUEAALGPC/xhBQAAACBjSFJNAAB6JgAAgIQA"
    "APoAAACA6AAAdTAAAOpgAAA6mAAAF3CculE8AAAAeGVYSWZNTQAqAAAACAAEARoABQAAAAEAAAA+ARsABQAAAAEA"
    "AABGASgAAwAAAAEAAgAAh2kABAAAAAEAAABOAAAAAAAAAGAAAAABAAAAYAAAAAEAA6ABAAMAAAABAAEAAKACAAQA"
    "AAABAAAAQKADAAQAAAABAAAALAAAAADGQQAMAAAACXBIWXMAAA7EAAAOxAGVKw4bAAACmmlUWHRYTUw6Y29tLmFk"
    "b2JlLnhtcAAAAAAAPHg6eG1wbWV0YSB4bWxuczp4PSJhZG9iZTpuczptZXRhLyIgeDp4bXB0az0iWE1QIENvcmUg"
    "Ni4wLjAiPgogICA8cmRmOlJERiB4bWxuczpyZGY9Imh0dHA6Ly93d3cudzMub3JnLzE5OTkvMDIvMjItcmRmLXN5"
    "bnRheC1ucyMiPgogICAgICA8cmRmOkRlc2NyaXB0aW9uIHJkZjphYm91dD0iIgogICAgICAgICAgICB4bWxuczp0"
    "aWZmPSJodHRwOi8vbnMuYWRvYmUuY29tL3RpZmYvMS4wLyIKICAgICAgICAgICAgeG1sbnM6ZXhpZj0iaHR0cDov"
    "L25zLmFkb2JlLmNvbS9leGlmLzEuMC8iPgogICAgICAgICA8dGlmZjpYUmVzb2x1dGlvbj45NjwvdGlmZjpYUmVz"
    "b2x1dGlvbj4KICAgICAgICAgPHRpZmY6WVJlc29sdXRpb24+OTY8L3RpZmY6WVJlc29sdXRpb24+CiAgICAgICAg"
    "IDx0aWZmOlJlc29sdXRpb25Vbml0PjI8L3RpZmY6UmVzb2x1dGlvblVuaXQ+CiAgICAgICAgIDxleGlmOlBpeGVs"
    "WURpbWVuc2lvbj41OTA8L2V4aWY6UGl4ZWxZRGltZW5zaW9uPgogICAgICAgICA8ZXhpZjpQaXhlbFhEaW1lbnNp"
    "b24+ODU1PC9leGlmOlBpeGVsWERpbWVuc2lvbj4KICAgICAgICAgPGV4aWY6Q29sb3JTcGFjZT4xPC9leGlmOkNv"
    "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"
)
# a term another site explains better links there instead of to terms.html
MORE_LINKS = {"survey-days": BLITZ + "?res=25000&goal=cl"}  # its checklist layer

CSS = """
:root{--bg:#fdfdfb;color-scheme:light;--panel:#fff;--ink:#1a2e1a;--muted:#4f5f4b;--line:#dce5d8;--border:#7d8c79;
  --bar:#2d5a27;--total:#d1e7d1;--share:#c2410c;--chip:#f1f7f1;--on:#2d5a27;--onink:#fff;
--warn:#8a4b00;--warnbg:#fdf0dc;--good:#1a7f37;
  --shadow:0 4px 16px rgba(20,40,17,.16);accent-color:var(--on);caret-color:var(--bar);
  text-underline-offset:.18em;scrollbar-color:var(--line) transparent}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;
  --bg:#121a11;--panel:#1a2419;
  --ink:#f1f7f1;--muted:#b9c7b5;--line:#33402f;--border:#70826c;--bar:#8fc48a;--total:#2a3d27;
--share:#fb923c;--chip:#222e20;--on:#b8d8b8;
  --onink:#0a1409;--warn:#ffc27a;--warnbg:#3a2a14;--good:#57d17a;
  --shadow:0 4px 16px rgba(0,0,0,.5)}}
:root[data-theme="dark"]{color-scheme:dark;--bg:#121a11;--panel:#1a2419;--ink:#f1f7f1;--muted:#b9c7b5;--line:#33402f;
  --border:#70826c;--bar:#8fc48a;--total:#2a3d27;--share:#fb923c;--chip:#222e20;--on:#b8d8b8;
--onink:#0a1409;--warn:#ffc27a;
  --warnbg:#3a2a14;--good:#57d17a;--shadow:0 4px 16px rgba(0,0,0,.5)}
/* the type scale: from body size up a step is 2 px or more, so a heading stands off its text */
:root{--fs-meta:12px;--fs-label:13px;--fs-body:14px;--fs-title:16px;--fs-head:18px;--fs-display:22px}
/* a finger's smallest target, set only for a coarse pointer: a mouse keeps the compact sizes */
@media (pointer:coarse){:root{--tap:44px}}
html{-webkit-text-size-adjust:100%}
h1,h2,h3{text-wrap:balance}
::selection{background:var(--total);color:var(--ink)}
:focus-visible{outline:3px solid var(--bar);outline-offset:2px}
::placeholder{color:var(--muted);opacity:1}  /* the browser's grey is under 4.5:1 on dark panels */
@media (prefers-reduced-motion:reduce){*,::before,::after{
  transition-duration:.01ms!important;animation-duration:.01ms!important;
  scroll-behavior:auto!important}}
.site-skip{position:absolute;left:8px;top:8px;z-index:100;transform:translateY(-200%);
padding:12px 14px;
  background:var(--panel);color:var(--ink);border:1px solid var(--border);border-radius:6px}
.site-skip:focus{transform:none}
.site-hdr{grid-area:nav;min-width:0}
.site-crumb{display:inline-flex;align-items:center;gap:6px;flex:0 1 auto;min-width:0}
.site-up-a{position:relative;display:inline-flex;align-items:center;gap:5px;min-height:26px;
  margin-left:-6px;padding:0 6px;border:1px solid transparent;border-radius:6px;
  background:transparent;color:var(--muted);font-size:var(--fs-meta);font-weight:500;
  text-decoration:none;white-space:nowrap;
  transition:border-color .15s,background-color .15s,color .15s,transform .1s}
.site-up-a::after{content:"";position:absolute;inset:-9px -2px}
.site-up-a:hover,.site-up-a:focus-visible{background:var(--chip);border-color:var(--line);color:var(--ink)}
.site-up-a:focus-visible{outline-offset:1px}
.site-up-a:active{transform:scale(.98)}
.site-up-a svg{flex:none;color:var(--muted);
  transition:transform .15s cubic-bezier(.22,1,.36,1),color .15s}
.site-up-a:hover svg{transform:translateX(-2px);color:var(--ink)}
.site-up-a .site-mark{display:block;height:14px;margin-right:0}
.site-sep{color:var(--border);font-size:var(--fs-meta);line-height:1;user-select:none}
.site-up-bar{background:var(--chip);border-bottom:1px solid var(--line);
  font:12px/1.4 Inter,system-ui,-apple-system,"Segoe UI",sans-serif;padding:2px 16px;
  display:flex;align-items:center;justify-content:flex-end}
.site-up-bar.site-up--c{max-width:1100px;margin:0 auto;padding:2px 12px;
  background:transparent;border-bottom:0}
.site-up-bar[hidden]{display:none}
.site-up-sdm{margin-left:0;margin-right:-6px;padding:0 6px;max-width:min(80vw,360px);
  color:var(--bar);font-weight:600}
.site-up-sdm i{min-width:0;overflow:hidden;text-overflow:ellipsis}
.site-up-sdm:hover svg{transform:translate(1px,-1px);color:var(--bar)}
@media (max-width:480px){.site-up-sdm .site-up-lbl{display:none}}
@media (pointer:coarse){.site-up-a::after{inset:-10px -16px -10px -8px}}
@media (max-width:899px){.site-up-txt{display:none}}
@media (max-width:640px){.site-crumb{gap:4px}.site-up-a{margin-left:-2px;padding:0 2px}
  .site-up-a svg,.site-sep{display:none}.site-up-a .site-mark{height:13px}}
@media (max-width:480px){.site-crumb{gap:3px}.site-up-a{margin-left:0;padding:0}}
.cpon .appbar .site-up-txt{display:none}
@media (min-width:1100px){html[lang=fr] .appbar .site-up-txt{display:none}}
@media (min-width:481px){.site-up--m{display:none}}
.site-shell{grid-area:nav;min-width:0;display:flex;align-items:center;gap:0 16px;padding:0 16px;
  background:var(--panel);color:var(--ink);border-bottom:1px solid var(--line);
  font:14px/1.4 Inter,system-ui,-apple-system,"Segoe UI",sans-serif}
.site-brand{display:inline-flex;align-items:center;min-height:44px;font-weight:700;font-size:var(--fs-title);
  color:var(--ink);text-decoration:none;white-space:nowrap}
.site-nav{position:relative;display:flex;flex:1 1 auto;min-width:0;gap:0 4px;
  overflow-x:auto;scrollbar-width:none}
.site-nav::-webkit-scrollbar{display:none}
.site-nav a{display:inline-flex;align-items:center;min-height:44px;padding:0 12px;
color:var(--muted);
  text-decoration:none;border-bottom:3px solid transparent;white-space:nowrap}
.site-nav a:hover{color:var(--ink);background:var(--chip)}
.site-nav a[aria-current="page"]{color:var(--ink);font-weight:650;border-bottom-color:var(--on)}
.site-nav .ext{margin-left:auto;font-size:.875em}
.infob{display:inline-flex;align-items:center;justify-content:center;flex:none;width:28px;
height:28px;padding:0;border:1px solid var(--border);border-radius:999px;background:var(--panel);
color:var(--ink);cursor:pointer}
.infob:hover{border-color:var(--ink)}
@media (pointer:coarse){.infob{width:var(--tap);height:var(--tap)}}
.infob svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2.2;
stroke-linecap:round}
.site-mark{height:16px;width:auto;margin-right:6px;vertical-align:middle}
@media (max-width:480px){.site-nav .ext{display:none}}
.site-vh{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);
white-space:nowrap}
.acct{position:relative;flex:none;display:flex;align-items:center;margin-left:auto}
.site-nav~.acct{margin-left:0}
.acct:empty{display:none}
.acctb{position:relative;display:inline-flex;align-items:center;gap:6px;min-height:36px;
padding:0 14px;font:inherit;font-weight:600;color:var(--ink);background:var(--panel);
border:1px solid var(--border);border-radius:999px;cursor:pointer;white-space:nowrap;
list-style:none}
.acctu{max-width:min(10em,30vw);overflow:hidden;text-overflow:ellipsis}
.acctb::-webkit-details-marker{display:none}
.acctb::after{content:"";position:absolute;inset:-5px 0}  /* drawn 36px, 44px to tap */
.acctb:hover,.acctm[open]>.acctb{border-color:var(--ink)}
.acctk{position:relative;z-index:1;min-width:20px;padding:0 6px;border-radius:999px;
background:var(--on);color:var(--onink);font-size:12px;text-align:center}
.acctn{position:absolute;right:0;top:100%;z-index:60;margin-top:4px;padding:6px 10px;
border-radius:6px;background:var(--warnbg);color:var(--warn);font-size:13px;
width:max-content;box-sizing:border-box;max-width:min(26em,calc(100vw - 24px))}
.acctp{position:absolute;right:0;top:100%;z-index:60;margin-top:4px;padding:4px;min-width:14em;
width:max-content;box-sizing:border-box;max-width:min(23em,calc(100vw - 24px));
display:flex;flex-direction:column;background:var(--panel);border:1px solid var(--line);
border-radius:12px;box-shadow:var(--shadow)}
.acctp>*{display:flex;align-items:center;min-height:44px;padding:0 12px;border-radius:6px;
font:inherit;color:var(--ink);text-decoration:none;background:none;border:0;text-align:left;
cursor:pointer;padding-block:6px}
.acctp>span{color:var(--muted);font-size:13px;cursor:default}.acctp>#acctkeep{min-height:0;
padding:0 12px 10px 40px;margin-top:-6px}  /* under the words of the box it explains */
.acctp>a:hover,.acctp>button:hover,.acctp>label:hover{background:var(--chip)}
.acctp label input{flex:none;width:20px;height:20px;margin:0 8px 0 0;accent-color:var(--on)}
.acctp>.acctgo,.acctp>.acctgo:hover{justify-content:center;margin:0 8px 8px;font-weight:600;
color:var(--onink);background:var(--on)}.acctm[open]~.acctn{display:none}
@media (max-width:640px){.acctb{padding:0 10px}}
[data-acct=out] .idpick,[data-acct=out] .acts,[data-acct=out] .post{display:none}
.embed .site-hdr,.embed .site-shell,.embed .site-skip,.embed .site-held,.embed .site-up-bar,
.embed .site-up-a,.embed .site-sep,.framed .site-up-bar,.framed .site-up-a,.framed .site-sep,
.framed .site-nav .ext{display:none}
.site-held{max-width:1100px;margin:4px auto;padding:0 12px;font-size:13px;color:var(--muted)}
@media (max-width:640px){.site-shell{padding:0 8px;gap:0 8px}.site-nav a{padding:0 9px}
.site-nav{--fade:linear-gradient(90deg,transparent,#000 16px,#000 calc(100% - 16px),transparent);
-webkit-mask-image:var(--fade);mask-image:var(--fade)}}
@media (max-width:480px){.site-bc:not(.site-ca){display:none}}
.site-prov{max-width:1100px;margin:24px auto 0;padding:8px 12px 16px;font-size:12px;
color:var(--muted)}
@media (forced-colors:active){.site-nav a[aria-current="page"]{border-bottom-color:Highlight}
.site-up-a{border-color:LinkText}
[aria-selected="true"],[aria-pressed="true"],[aria-checked="true"]{outline:3px solid Highlight;
outline-offset:-3px}}
@media print{.site-skip,.site-hdr,.site-up-bar,.site-up-a,.site-sep,.site-shell,.appbar,.hm,.acct,
.site-held{display:none!important}
h1,h2,h3{break-after:avoid}tr,figure,.card,.use{break-inside:avoid}}
""".strip()

# Points the switcher at what is open: the map keeps record=, the photo pages keep id=. One group
# (g= on Confused pairs, a lone picked groups= on Explore) travels between the two. The filters ride
# every link through carry.js. Rewrites on hover, focus, touch and click because
# history.replaceState fires no event.
JS = """
(function(){var n=document.querySelector('.site-nav');if(!n)return;
function ctx(){var h=new URLSearchParams(location.hash.slice(1)),
gs=(h.get('groups')||'').split(',');
return{grp:h.get('g')||(gs.length===1&&/^[^-]/.test(gs[0])?gs[0]:''),rec:+(h.get('record')||h.get('id'))||0,
g0:h.has('groups')};}
function sync(){var c=ctx();n.querySelectorAll('a[data-view]').forEach(function(a){
var b=a.dataset.base,v=a.dataset.view,p=[];
if(v==='explore'){if(c.rec)p.push('id='+c.rec);if(c.grp&&!c.g0)p.push('groups='+encodeURIComponent(c.grp));}
else if(v==='group'&&c.grp)p.push('g='+encodeURIComponent(c.grp));
a.setAttribute('href',b+(p.length?'#'+p.join('&'):''));WtidCarry.link(a);});}
['mouseover','focusin','touchstart',
'click'].forEach(function(e){n.addEventListener(e,sync,true);});
var cur=n.querySelector('[aria-current]');
if(cur)n.scrollLeft+=cur.getBoundingClientRect().left-n.getBoundingClientRect().left-
(n.clientWidth-cur.offsetWidth)/2;
addEventListener('hashchange',sync);sync();
if(n.hasAttribute('data-probe'))n.querySelectorAll('a[data-optional],a[data-fallback]').forEach(function(a){
fetch(a.dataset.base,{method:'HEAD'}).then(function(r){if(r.ok)return;
if(a.dataset.fallback){a.dataset.base=a.dataset.fallback;a.dataset.view='';
a.href=a.dataset.base;}else a.remove();
}).catch(function(){});});})();
""".strip()

# The shared filter state (site_assets/carry.js), on every page nav or the Help bar draws.
CARRY = (Path(__file__).parent / "site_assets" / "carry.js").read_text().strip()

# The toggletips (site_assets/explain.js) and the glossary go on every page nav draws.
_EXPLAIN = Path(__file__).parent / "site_assets"


def root_is_canada() -> bool:
    """map.yml's ROOT_IS_CANADA: the root is the Canada site, the BC site under bc/."""
    return os.environ.get("ROOT_IS_CANADA") == "true"


def bc_base() -> str:
    """Where the national pages find BC's: one folder up from canada/, else bc/."""
    return "bc/" if root_is_canada() else "../"


def bc_links(html: str) -> str:
    """A national page with its links to BC's pages one up from canada/, or at bc/ labelled (BC)."""
    ca = {"confusion.html"} if os.environ.get("NATIONAL_CONFUSION") == "true" else set()  # map.yml
    for page, label, _ in HELP_LINKS:
        if page not in NATIONAL_PAGES | ca:  # no href=: the glossary's JSON (More links) too
            html = html.replace(f'"{page}', f'"{bc_base()}{page}')
            mark = root_is_canada() and page != "predation.html"  # no national one to tell from
            html = html.replace(f">{label}</a>", f">{label}{' (BC)' * mark}</a>")
    return html


def build_info() -> tuple[str, str]:
    """(git short sha or "", build date as YYYY-MM-DD in UTC) at build time.

    The sha comes from GITHUB_SHA in CI, else from git in the source folder; without either (an
    sdist, no git on PATH) it is empty and the footer shows the date alone."""
    sha = os.environ.get("GITHUB_SHA", "")[:7]
    if not sha:
        try:
            sha = subprocess.run(
                ["git", "-C", str(Path(__file__).parent), "rev-parse", "--short=7", "HEAD"],
                capture_output=True,
                text=True,
                timeout=5,
                check=True,
            ).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            sha = ""
    return sha, datetime.now(UTC).strftime("%Y-%m-%d")


def footer() -> str:
    """The provenance line shared by the built pages that scroll: build commit and date."""
    sha, day = build_info()
    code = f" <code>{escape(sha)}</code>," if sha else ","
    return f'<footer class="site-prov">What to ID, build{code} {day}</footer>\n'


# Entries about BC itself (its lists), which stay BC's on the national pages.
BC_ONLY: set[str] = set()
# The At risk sentence on the national pages: their list uses NatureServe N-ranks, not BC's S-ranks.
NATIONAL = {
    "threatened": "A species at risk, listed in Canada or ranked N1-N3 by NatureServe Canada."
}


def worded(key: str, region: str = "BC") -> str:
    """A glossary definition naming `region` where it says BC (the national pages pass Canada)."""
    d = GLOSSARY[key][0]
    return (region == "Canada" and NATIONAL.get(key)) or (
        d if key in BC_ONLY else re.sub(r"\bBC\b", region, d)
    )


def explain(region: str = "BC") -> str:
    """The toggletips' style, the glossary as JSON and the script, for the end of the header."""
    linked = {
        k: (worded(k, region), u, MORE_LINKS[k], "Open the where-to-blitz map")
        if k in MORE_LINKS
        else (worded(k, region), u, f"terms.html#{k}")
        for k, (_, u) in GLOSSARY.items()
    }
    data = json.dumps(linked, separators=(",", ":")).replace("<", "\\u003c")
    return (
        f"<style>{(_EXPLAIN / 'explain.css').read_text().strip()}</style>\n"
        f'<script type="application/json" id="explain-data">{data}</script>\n'
        f"<script>{(_EXPLAIN / 'explain.js').read_text().strip()}</script>\n"
    )


_EXPLORE_OF = ("explore.html", "map.html", "embeddings.html", "tree.html", "search.html")
_SKIP = (
    "onclick=\"event.preventDefault();var m=document.getElementById('main-content')"
    "||document.querySelector('main');m.tabIndex=-1;m.focus()\""
)


# Hides the parent-site switcher inside any iframe (even without ?embed=1), carries the chosen
# language (?lang=fr / ?lang=en) on every openbiodiversity.ca link, exposes WtidParent for
# contextual deep-links to openbiodiversity.ca/#sdm-explorer, and when framed inside
# openbiodiversity.ca syncs live hash state and in-app SDM navigation via origin-checked messages.
PARENT_JS = (
    "(function(){var f=0;try{f=window.self!==window.top;}catch(e){f=1;}"
    "if(f)document.documentElement.classList.add('framed');"
    f"var u={json.dumps(SITE[0])},cur=null,lastH=null;"
    "function parentOrigin(){if(!f)return '';try{var r=new URL(document.referrer);"
    "if(r.origin==='https://openbiodiversity.ca'||"
    "r.origin==='https://www.openbiodiversity.ca')return r.origin;"
    "if((location.hostname==='127.0.0.1'||location.hostname==='localhost')&&"
    "(r.hostname==='127.0.0.1'||r.hostname==='localhost'))return r.origin;}catch(e){}return '';}"
    "var po=parentOrigin();"
    "function postState(){if(!po)return;var h=location.hash||'';if(h===lastH)return;lastH=h;"
    "try{window.parent.postMessage({type:'wtid:state',hash:h},po);}catch(e){}}"
    "if(po){var rs=history.replaceState;history.replaceState=function(){"
    "var r=rs.apply(this,arguments);postState();return r;};"
    "addEventListener('hashchange',postState);postState();}"
    "function lang(){var q=/[?&]lang=(en|fr)\\b/.exec(location.search),"
    "l=document.documentElement.lang,k='';"
    "try{k=localStorage.getItem('wtid-lang')||'';}catch(e){}"
    "return q?q[1]:l==='fr'?'fr':k==='fr'||k==='en'?k:'';}"
    "function sdmUrl(slug,lat,lon,view){var c=lang(),p=['sp='+encodeURIComponent(slug)];"
    "if(view&&view!=='suitability')p.push('view='+encodeURIComponent(view));"
    "if(typeof lat==='number'&&typeof lon==='number'&&isFinite(lat)&&isFinite(lon))"
    "p.push('at=7/'+lat.toFixed(3)+'/'+lon.toFixed(3),'pt='+lat.toFixed(3)+','+lon.toFixed(3));"
    "if(c)p.push('lang='+c);return u+'#sdm-explorer?'+p.join('&');}"
    "function openSdm(slug,lat,lon,view){if(!po||!slug)return false;"
    "var m={type:'wtid:open-sdm',slug:slug};"
    "if(typeof lat==='number'&&typeof lon==='number'&&isFinite(lat)&&isFinite(lon))"
    "{m.lat=lat;m.lon=lon;}"
    "if(view&&view!=='suitability')m.view=view;"
    "try{window.parent.postMessage(m,po);return true;}catch(e){return false;}}"
    "function drawCtx(){var box=document.getElementById('site-up-ctx');if(!box)return;"
    "if(!cur){box.hidden=true;box.textContent='';return;}"
    "var a=document.createElement('a');a.className='site-up-a site-up-sdm';"
    "a.href=sdmUrl(cur.slug,cur.lat,cur.lon);a.target='_blank';a.rel='noopener';"
    "a.title='Explore habitat map on openbiodiversity.ca';"
    "var lb=document.createElement('span');lb.className='site-up-lbl';"
    "lb.textContent='Habitat model';"
    "var sep=document.createElement('span');sep.className='site-up-lbl';"
    "sep.setAttribute('aria-hidden','true');sep.textContent=' · ';"
    "var sp=document.createElement('i');sp.setAttribute('data-raw','');"
    "sp.textContent=cur.name||cur.slug;"
    "a.append(lb,sep,sp);"
    'a.insertAdjacentHTML(\'beforeend\',\'<svg viewBox="0 0 24 24" width="12" height="12" '
    'fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true"><path d="M7 17L17 7M9 7h8v8"/></svg>\');'
    "box.replaceChildren(a);box.hidden=false;}"
    "function sync(){var c=lang(),p=c?'?lang='+c:'';"
    "document.querySelectorAll('a.site-up-a:not(.site-up-sdm),a.ext[href^=\"'+u+'\"]').forEach("
    "function(a){a.setAttribute('href',u+p);});"
    "if(cur){var a=document.querySelector('a.site-up-sdm');"
    "if(a)a.setAttribute('href',sdmUrl(cur.slug,cur.lat,cur.lon));}}"
    "window.WtidParent={sdmUrl:sdmUrl,openSdm:openSdm,sdm:function(slug,name,lat,lon){"
    "cur=slug?{slug:slug,name:name,lat:lat,lon:lon}:null;drawCtx();}};"
    "sync();if(document.readyState==='loading')addEventListener('DOMContentLoaded',sync);"
    "new MutationObserver(sync).observe(document.documentElement,"
    "{attributes:true,attributeFilter:['lang']});})();"
)


def _parent_link(*, mobile_only: bool = False) -> str:
    """Minimal inline parent-site link back to openbiodiversity.ca, hidden when embedded/framed."""
    m = " site-up--m" if mobile_only else ""
    arrow = (
        '<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" '
        'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<path d="M15 6l-6 6 6 6"/></svg>'
    )
    return (
        f'<a class="site-up-a{m}" href="{SITE[0]}" title="Switch to {SITE[1]}" '
        f'aria-label="Switch to {SITE[1]}">'
        f'{arrow}<img class="site-mark" src="{SITE_MARK}" alt="">'
        f'<span class="site-up-txt">{SITE[1]}</span></a>'
        f'<span class="site-sep{m}" aria-hidden="true">/</span>'
    )


def _sdm_ctx_bar(*, contained: bool = False) -> str:
    """Contextual habitat-model strip shown only while a single modelled species is active."""
    cls = "site-up-bar" + (" site-up--c" if contained else "")
    return f'<div class="{cls}" id="site-up-ctx" hidden></div>\n'


def nav(
    current: str,
    available: set[str] | None = None,
    *,
    base: str = "",
    extra: str = "",
    menu: bool = False,
    account: bool = False,
    region: str = "BC",
) -> str:
    """Skip link, brand and switcher with `current` marked. `available` lists the built pages.

    With `available=None` the page cannot know which optional pages exist, so the script drops
    the ones that answer 404. `base` prefixes the links of a page served from another folder.
    `extra` is html placed at the end of the header row (the split page's view switch and counts).
    `menu` swaps the switcher for Identify's page links (without `current`), so every header reads
    as Identify's. `account` adds the slot for the iNaturalist account control (identify_inat.js).
    `region` is the place the brand and the glossary name (BC, or Canada on the national pages).
    """
    if menu:
        skip = {current} | (OPTIONAL - (available or OPTIONAL))
        return (
            f'<a class="site-skip" href="#main-content" {_SKIP}>Skip to content</a>\n'
            f'<div class="site-hdr">'
            f'<div class="site-shell"><span class="site-crumb">{_parent_link()}'
            f'<a class="site-brand" href="{escape(base)}index.html">'
            f'What to ID<span class="site-bc{" site-ca" * (region == "Canada")}">'
            f"\u00a0· {region}</span></a></span>{extra}"
            f"{_help_menu(base, skip)}</div>{_sdm_ctx_bar()}</div>\n"
            f"<script>{PARENT_JS}\n{CARRY}\n{HELP_JS}</script>\n" + explain(region)
        )
    links = []
    here = EXPLORE if current in _EXPLORE_OF else current
    for page, label in PAGES:
        if available is not None and page not in available and page != here:
            continue
        href = base + page
        attrs = ' aria-current="page"' if page == here else ""
        if page == EXPLORE and available is not None and page not in available:
            href = base + "map.html"
        elif page == EXPLORE:
            attrs += f' data-view="explore" data-fallback="{escape(base)}map.html"'
        if page in OPTIONAL:
            attrs += " data-optional"
        if page == "confusion.html":
            attrs += ' data-view="group"'
        attrs += f' data-base="{escape(href)}"'
        links.append(f'<a href="{escape(href)}"{attrs}>{escape(label)}</a>')
    links.append(
        f'<a class="ext" href="{SITE[0]}" target="_blank" rel="noopener">'
        f'<img class="site-mark" src="{SITE_MARK}" alt="">{SITE[1]}\u00a0'
        '<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" '
        'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<path d="M7 17L17 7M9 7h8v8"/></svg>'
        '<span class="site-vh"> (opens in a new tab)</span></a>'
    )
    flags = " data-probe" if available is None else ""
    return (
        f'<a class="site-skip" href="#main-content" {_SKIP}>Skip to content</a>\n'
        f'<div class="site-hdr">'
        f'<div class="site-shell"><span class="site-crumb">{_parent_link(mobile_only=True)}'
        f'<a class="site-brand" href="{escape(base)}index.html">'
        f'What to ID<span class="site-bc">\u00a0· {region}</span></a></span>'
        f'<nav class="site-nav" aria-label="Views"{flags}>{"".join(links)}</nav>{extra}'
        f"{ACCOUNT if account else ''}"
        "</div></div>\n"
        f"<script>{PARENT_JS}\n{CARRY}\n{JS}</script>\n" + explain(region)
    )


# Identify is the whole app, so it swaps the view switcher for a wordmark and links to the other
# pages: the views, then the help. They sit in the header from 900 px and fold into a Menu button
# below. Confused pairs drops out when it answers 404, Explore shows only when it answers (the
# same HEAD check the switcher uses).
HELP_LINKS = (
    ("explore.html", "Explore", " data-show hidden"),
    ("confusion.html", "Confused pairs", " data-drop"),
    ("predation.html", "Predation", " data-drop"),
    ("pollination.html", "Pollination", " data-drop"),
    ("leaderboard.html", "Leaderboard", " data-drop"),
    ("terms.html", "How it works", ""),
)
HELP_CSS = """
.appbar{max-width:1100px;margin:0 auto;padding:0 12px;display:flex;align-items:center;
  justify-content:space-between;gap:8px;min-height:44px;
  font:14px/1.4 Inter,system-ui,-apple-system,"Segoe UI",sans-serif}
.appbar .site-brand{color:var(--ink);white-space:normal;min-width:0}  /* wraps before Sign in */
.appbar .acct~.hm{margin-left:0}
/* room for the account on a phone: Menu keeps its icon and its name */
@media (max-width:480px){.appbar{gap:4px;padding:0 8px}.bl{column-gap:6px}
.appbar .acctb{padding:0 8px}.appbar .hm>button{padding:0 6px}
.appbar .acct:not(:empty)~.hm>button>span{position:absolute;width:1px;height:1px;overflow:hidden;
clip-path:inset(50%)}
/* Menu sits right of the account: align its popover to the bar's edge, not off screen */
.appbar{position:relative}.appbar .acct{position:static}.appbar .acctp,.appbar .acctn{right:12px}
.appbar .acctp{top:auto}}
.bl{display:flex;align-items:baseline;flex-wrap:wrap;column-gap:12px;min-width:0}
.lng{font-size:12px;color:var(--muted)}
.lng a{color:var(--muted);text-decoration:underline;display:inline-block;padding:11px 2px}
.lng a:not([href]){text-decoration:none;color:var(--ink)}
.hm{position:relative}
.site-shell>.hm{margin-left:auto}  /* a header with no bar between: the links keep to the right */
.hm>button{display:inline-flex;align-items:center;gap:6px;min-height:44px;padding:0 10px;
  font:inherit;color:var(--ink);background:none;border:0;border-radius:6px;cursor:pointer}
.hm>button:hover,.hm>button[aria-expanded=true]{background:var(--chip)}
.hm svg{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round}
.hm ul{position:absolute;right:0;top:100%;z-index:60;margin:0;padding:4px;list-style:none;
  min-width:11em;background:var(--panel);border:1px solid var(--line);border-radius:12px;
  box-shadow:var(--shadow)}
.hm li a{display:flex;align-items:center;min-height:44px;padding:0 12px;border-radius:6px;
  color:var(--ink);text-decoration:none;white-space:nowrap}
.hm li a:hover{background:var(--chip)}
.hm [hidden]{display:none!important}
@media (pointer:coarse){.lng a{padding-block:calc((var(--tap) - 1.4em)/2)}
  .hm>button{min-width:var(--tap);justify-content:center}}
@media (min-width:900px){.hm>button{display:none}
  .hm ul,.hm ul[hidden]{display:flex!important;position:static;gap:2px;min-width:0;padding:0;
    background:none;border:0;box-shadow:none}
  .hm li a{padding:0 10px}}
/* in a frame the host page has the header; the account stays, it is the only way to sign in */
.embed .appbar>:not(.acct),.embed .appbar:not(:has(.acct:not(:empty))){display:none}
.embed .appbar{max-width:none;min-height:36px;padding:4px clamp(12px,1.5vw,24px) 0;
  justify-content:flex-end}
""".strip()
HELP_JS = """
(function(){var b=document.getElementById('hmbtn'),m=document.getElementById('hmenu');if(!b)return;
function set(o){m.hidden=!o;b.setAttribute('aria-expanded',String(o));}
b.onclick=function(){set(m.hidden);};
document.addEventListener('keydown',function(e){if(e.key==='Escape'&&!m.hidden){set(false);b.focus();}});
document.addEventListener('click',function(e){if(!m.hidden&&!b.parentNode.contains(e.target))set(false);});
m.addEventListener('focusout',function(e){if(e.relatedTarget&&!b.parentNode.contains(e.relatedTarget))set(false);});
m.querySelectorAll('a[data-drop],a[data-show]').forEach(function(a){
fetch(a.getAttribute('href'),{method:'HEAD'}).then(function(r){
if(r.ok)a.parentNode.hidden=false;else if(a.hasAttribute('data-drop'))a.parentNode.remove();
}).catch(function(){});});})();
""".strip()


ACCOUNT = '<span id="acct" class="acct"></span>'  # filled by IdentifyInat.account, top right
LNG = '<span class="lng"><a lang="fr" href="#fr">Français</a><span aria-hidden="true"> | </span>'
LNG += '<a lang="en" href="#en">English</a></span>'  # the language links, wired by identify_i18n.js


def _help_menu(base: str = "", skip: frozenset[str] | set[str] = frozenset()) -> str:
    """The Menu button and its list of the other pages, without the pages in `skip`."""
    items = "".join(
        f"<li{' hidden' if 'hidden' in flags else ''}>"
        f'<a href="{escape(base + page)}"{flags.replace(" hidden", "")}>{label}</a></li>'
        for page, label, flags in HELP_LINKS
        if page not in skip
    )
    icon = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>'
    return (
        f'<nav class="hm" aria-label="Pages"><button type="button" id="hmbtn" '
        f'aria-expanded="false" aria-controls="hmenu">{icon}<span>Menu</span></button>'
        f'<ul id="hmenu" hidden>{items}</ul></nav>'
    )


def help_bar(base: str = "", region: str = "BC") -> str:
    """Skip link, wordmark and the page links, for the page that is the whole app (Identify).

    `region` names the pool's place in the glossary, as in `nav`."""
    return (
        f'<a class="site-skip" href="#main-content" {_SKIP}>Skip to content</a>\n'
        f'<header class="appbar"><div class="bl"><span class="site-crumb">{_parent_link()}'
        f'<a class="site-brand" href="{escape(base)}index.html">'
        'What to ID<span class="site-bc">\u00a0· BC</span></a></span>'
        f"{LNG}</div>{ACCOUNT}{_help_menu(base)}</header>\n"
        f"{_sdm_ctx_bar(contained=True)}"
        f"<script>{PARENT_JS}\n{CARRY}\n{HELP_JS}</script>\n" + explain(region)
    )
