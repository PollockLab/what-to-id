"""What the Canada builds of the photo pages share: their two-language text and the template swaps.

The templates are British Columbia's and stay as they are, so a BC build's bytes never change; a
national build (WHAT_TO_ID_PLACE_ID other than 7085) swaps a few of their sentences."""

# A national page's text that comes in two languages: the twin of the other language is dropped, by
# ?lang=, else the language Identify kept (wtid-lang), else the browser's, as terms_page reads it.
LANG_JS = """(function(){var l;try{l=localStorage.getItem('wtid-lang');}catch(e){}
l=(/[?&]lang=(en|fr)(?:&|$)/.exec(location.search)||[])[1]||l||navigator.language||'';
document.querySelectorAll(/^fr/i.test(l)?'.only-en':'.only-fr').forEach(function(e){e.remove();});})();"""
# the national photo index holds the records with a vector, all observed from this year on
INDEX_SINCE = 2025


def apply(html: str, swaps: tuple[tuple[str, str], ...]) -> str:
    """`html` with each (old, new) swapped, or a clear error when a template's words moved."""
    for old, new in swaps:
        if old not in html:
            raise ValueError(f"page_national: cannot find {old!r}; did its template change?")
        html = html.replace(old, new)
    return html
