"""The Canada builds of the photo pages: Canada's words, the index's limit, the deploy check."""

import io
import json
import shutil
import subprocess
import urllib.error
from pathlib import Path

import pytest

from what_to_id import atlas_search_page, embeddings_page, page_national, split_page, terms_page

from .test_site_flip import bc_build, flip

URL = "https://example.org/atlas-ca/"
PAGES = (atlas_search_page, embeddings_page, split_page, terms_page)


def build(out: Path, place: int, index: bool, photo=("search", "embeddings")) -> dict[str, str]:
    """The pages map.yml builds with (index) or without ATLAS_HF_REPO_CA, for BC or for Canada;
    `photo` is what the index check answered."""
    index = index and bool(photo)
    out.mkdir()
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("ROOT_IS_CANADA", "true")
        mp.setattr("what_to_id.page_nav.build_info", lambda: ("abc1234", "2026-12-23"))
        for module in PAGES:
            mp.setattr(module, "PLACE_ID", place, raising=False)
        if index:
            atlas_search_page.build(out, data_url=URL)
            if "embeddings" in photo:
                embeddings_page.build(out, data_url=URL)
        terms_page.build(out)
        split_page.build(out, data_url=URL if index else None)
    return {p.name: p.read_text() for p in out.glob("*.html")}


def test_canada_pages_name_canada_and_the_limit_in_both_languages(tmp_path):
    pages = build(tmp_path / "ca", 6712, index=True)
    search, space = pages["search.html"], pages["embeddings.html"]
    assert "photos of Canadian observations" in search and "observations du Canada" in search
    assert "photos of British Columbia observations" not in search
    for page, en, fr in (
        (search, "Only records observed since 2025 can be searched.", "depuis $1 peuvent"),
        (space, "Only records observed since 2025 are placed here.", "depuis 2025 sont"),
    ):
        assert en in page and fr in page and "\u00a0· Canada</span>" in page
    assert page_national.LANG_JS in space  # search.html reads its French from atlas_search_fr.js
    assert "only records observed since 2025" in pages["explore.html"]
    assert "et l'espace photo ne contiennent que les observations" in pages["explore.html"]
    assert 'id="spnote"' in pages["explore.html"]
    assert "Photo space (BC)" not in pages["terms.html"]  # Canada has its own now


def test_without_the_index_canada_has_no_photo_page_and_says_nothing_of_one(tmp_path):
    pages = build(tmp_path / "ca", 6712, index=False)
    assert not {"search.html", "embeddings.html"} & set(pages)
    assert "since 2025" not in pages["explore.html"] and "spnote" not in pages["explore.html"]
    assert "Photo space (BC)" in pages["terms.html"]


MANIFEST = {
    "refine": {"params": "refine.f32"},
    "parts": [{"name": "base"}, {"name": "delta-1"}],
    "layout": {"parts": [{"name": "layout-base"}]},
}
BOTH = {"search.html", "embeddings.html"}


@pytest.mark.parametrize(
    "manifest,gone,built",
    [
        (MANIFEST, None, BOTH),
        (MANIFEST, "manifest.json", set()),  # no repository, or one not uploaded yet
        ("<html>", None, set()),  # an answer that is no manifest
        (MANIFEST, "delta-1.codes.u8", set()),  # half uploaded
        (MANIFEST, "layout-base.bin", set()),
        ({**MANIFEST, "layout": {"parts": []}}, None, {"search.html"}),
        ({k: v for k, v in MANIFEST.items() if k != "layout"}, None, {"search.html"}),
    ],
)
def test_the_index_decides_which_photo_pages_canada_gets(
    tmp_path, monkeypatch, capsys, manifest, gone, built
):
    asked = []

    def urlopen(req, timeout):
        name = req.full_url.removeprefix(URL)
        asked.append(name)
        assert req.get_method() == ("GET" if name == "manifest.json" else "HEAD")
        if name == gone or asked.count(name) == 1 and name.endswith(".ids.u32"):  # one failure
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", None, None)
        return io.BytesIO(json.dumps(manifest).encode())

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    photo = page_national.index_pages(URL)
    pages = build(tmp_path / "ca", 6712, index=True, photo=photo)
    assert BOTH & set(pages) == built
    explore = pages["explore.html"]
    assert ("Photo space</button>" in explore) == ("embeddings.html" in built)
    assert ("la recherche par photo ne contient que" in explore.lower()) == (len(built) == 1)
    assert ("::warning::" in capsys.readouterr().err) == (built != BOTH)
    if not built:  # the site ATLAS_HF_REPO_CA unset gives, whose root addresses lead to bc/
        assert pages == build(tmp_path / "unset", 6712, index=False)
    if gone:
        assert asked.count(gone) == 2  # asked once more before giving up


def test_a_slow_index_is_given_up_on_and_gets_no_photo_page(monkeypatch, capsys):
    clock = iter(range(0, 10**6, 200))  # each look at the clock is 200 s on
    monkeypatch.setattr("time.monotonic", lambda: next(clock))
    monkeypatch.setattr(
        "urllib.request.urlopen", lambda req, timeout: io.BytesIO(json.dumps(MANIFEST).encode())
    )
    assert page_national.index_pages(URL) == ()
    assert "::warning::" in capsys.readouterr().err


def test_a_bc_build_holds_none_of_the_national_words(tmp_path):
    pages = build(tmp_path / "bc", 7085, index=True)
    for html in pages.values():
        for words in ("only-fr", "spnote", "since 2025", "Canadian observations"):
            assert words not in html


def test_a_template_whose_words_moved_fails_the_build():
    with pytest.raises(ValueError, match="did its template change"):
        page_national.apply("<p>new words</p>", (("old words", "x"),))


@pytest.fixture
def site(tmp_path):
    """The flipped site with Canada's real search and photo-space pages at its root."""
    site = bc_build(tmp_path / "_site")
    flip("move", site)
    for name, html in build(tmp_path / "ca", 6712, index=True).items():
        (site / name).write_text(html)
    return site


def test_the_deploy_check_lets_the_two_real_canada_pages_through(site):
    assert "imilarity" in (site / "search.html").read_text()
    assert "similarity" in (site / "embeddings.html").read_text()
    flip("redirects", site)
    # kept, not a redirect (the language switch has a location.replace of its own)
    assert "+location.search+location.hash)</script>" not in (site / "search.html").read_text()


@pytest.mark.parametrize(
    "name,words",
    [
        ("search.html", "the similarity list"),  # the word outside the photo phrases
        ("search.html", "gap_first"),
        ("embeddings.html", "novelty"),
        ("explore.html", "Similarity shows how closely a photo"),  # the phrases excuse two pages
        ("search.html", "Similarity shows how closely a photo sits in the gap_first list"),
    ],
)
def test_the_deploy_check_still_catches_a_list_name(site, name, words):
    with (site / name).open("a") as f:
        f.write(f"<p>{words}</p>")
    assert flip("redirects", site, check=False) != 0


def test_the_deploy_check_reads_no_page_under_another_folder_as_canadas(site):
    (site / "canada").mkdir()
    shutil.copy(site / "search.html", site / "canada" / "search.html")
    assert subprocess.run(["grep", "-c", "imilarity", site / "search.html"]).returncode == 0
    assert flip("redirects", site, check=False) != 0


def test_the_deploy_check_holds_for_a_site_named_with_a_trailing_slash(site):
    flip("redirects", f"{site}/")
    with (site / "embeddings.html").open("a") as f:
        f.write("<p>the similarity list</p>")
    assert flip("redirects", f"{site}/", check=False) != 0
