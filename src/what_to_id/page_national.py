"""What the Canada builds of the photo pages share: their two-language text and the template swaps.

The templates are British Columbia's and stay as they are, so a BC build's bytes never change; a
national build (WHAT_TO_ID_PLACE_ID other than 7085) swaps a few of their sentences.

    python -m what_to_id.page_national DATA_URL    # the photo pages the index there can serve
"""

import json
import sys
import time
import urllib.request

from what_to_id.inat import USER_AGENT

# A national page's text that comes in two languages: the twin of the other language is dropped, by
# ?lang=, else the language Identify kept (wtid-lang), else the browser's, as terms_page reads it.
LANG_JS = """(function(){var l;try{l=localStorage.getItem('wtid-lang');}catch(e){}
l=(/[?&]lang=(en|fr)(?:&|$)/.exec(location.search)||[])[1]||l||navigator.language||'';
document.querySelectorAll(/^fr/i.test(l)?'.only-en':'.only-fr').forEach(function(e){e.remove();});})();"""
# the national photo index holds the records with a vector, all observed from this year on
INDEX_SINCE = 2025
# the check of a slow index stops here, so it cannot hold up the deploy
CHECK_SECONDS = 300


def apply(html: str, swaps: tuple[tuple[str, str], ...]) -> str:
    """`html` with each (old, new) swapped, or a clear error when a template's words moved."""
    for old, new in swaps:
        if old not in html:
            raise ValueError(f"page_national: cannot find {old!r}; did its template change?")
        html = html.replace(old, new)
    return html


def _ask(url: str, method: str = "GET", tries: int = 2) -> bytes:
    """What `url` answers, asked once more after a failure; a HEAD's answer is empty."""
    req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read() if method == "GET" else b""
    except OSError:
        if tries < 2:
            raise
        return _ask(url, method, tries - 1)


def index_pages(data_url: str) -> tuple[str, ...]:
    """The photo pages the index at `data_url` can serve: search and embeddings, search alone
    (no layout), or none (no manifest, or a file it names is missing), with a warning.

    The pages read the index in the browser, so they build whatever it holds; map.yml asks here
    first. The files are those `atlas_sync.sh push` wants before it uploads a manifest."""
    base = data_url.rstrip("/") + "/"
    try:
        manifest = json.loads(_ask(base + "manifest.json"))
        parts = (".offsets.u32", ".ids.u32", ".codes.u8", ".refine.u8")
        layout = [p["name"] + ".bin" for p in (manifest.get("layout") or {}).get("parts") or []]
        files = ["centroids.f16", "opq.f16", "pq.f32", manifest["refine"]["params"]]
        files += [p["name"] + ext for p in manifest["parts"] for ext in parts]
        end = time.monotonic() + CHECK_SECONDS
        for name in files + layout:
            if time.monotonic() > end:
                raise TimeoutError(f"its files took over {CHECK_SECONDS} s to answer")
            _ask(base + name, "HEAD")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        warn = f"::warning::no national photo pages: the index at {base} is not whole ({e!r})"
        print(warn, file=sys.stderr)  # stdout is the answer
        return ()
    if not layout:
        print("::warning::no national Photo space: the index has no layout", file=sys.stderr)
        return ("search",)
    return ("search", "embeddings")


if __name__ == "__main__":
    print(" ".join(index_pages(sys.argv[1])))
