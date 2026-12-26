"""No page runs another site's script unless its bytes match a hash: every page shares its origin
with the stored iNaturalist sign in, which any script on it can read."""

import base64
import hashlib
import re
from pathlib import Path

import pytest
import requests

from what_to_id import embeddings_page, page_identify, page_map

from .conftest import SRI

PKG = Path(embeddings_page.__file__).parent
TAG = re.compile(r"<script[^>]*\ssrc=[^>]*>|<link[^>]*stylesheet[^>]*>")


def test_every_script_tag_in_the_templates_carries_a_hash():
    tags = [t for p in PKG.rglob("*.html") for t in TAG.findall(p.read_text())]
    assert len(tags) >= 4
    for tag in tags:
        assert re.search(r'integrity="(__|\{\{)\w+_SRI(__|\}\})" crossorigin="anonymous"', tag), tag


def test_the_hashes_are_sha384():
    assert len(SRI) == 4
    for value in SRI.values():
        assert re.fullmatch(r"sha384-[A-Za-z0-9+/]{64}", value)


def test_a_built_page_holds_the_hash(tmp_path, monkeypatch):
    sri = SRI["embeddings_page", "DECK_SRI"]
    monkeypatch.setattr(embeddings_page, "DECK_SRI", sri)
    html = embeddings_page.build(tmp_path, "https://example.org/atlas/").read_text()
    assert f'src="{embeddings_page.DECK_JS}" integrity="{sri}" crossorigin="anonymous"' in html


def test_the_search_engine_gets_its_second_script_checked():
    js = (PKG / "atlas_search_assets" / "atlas_search_encoder.js").read_text()
    assert "integrity:ORT_MJS_SRI" in js and "wasmPaths={mjs:mjs" in js
    assert "wasmPaths=ORT" not in js


def pinned():
    """Every (url, hash) the pages name."""
    js = (PKG / "atlas_search_assets" / "atlas_search_encoder.js").read_text()
    ort = dict(re.findall(r"var (ORT\w*)='([^']+)'", js))
    return [
        (page_map.MAPLIBRE_JS, SRI["page_map", "MAPLIBRE_SRI"]),
        (page_map.MAPLIBRE_CSS, SRI["page_map", "MAPLIBRE_CSS_SRI"]),
        (page_map.DECK_JS, SRI["page_map", "DECK_SRI"]),
        (embeddings_page.DECK_JS, SRI["embeddings_page", "DECK_SRI"]),
        (page_identify.GOATCOUNTER_JS, page_identify.GOATCOUNTER_SRI),
        (ort["ORT"] + "ort.min.js", ort["ORT_SRI"]),
        (ort["ORT"] + "ort-wasm-simd-threaded.mjs", ort["ORT_MJS_SRI"]),
    ]


@pytest.mark.network
@pytest.mark.parametrize("url,sri", pinned(), ids=lambda v: v.split("/")[-1][:28])
def test_the_file_still_has_the_hash_the_page_names(url, sri):
    res = requests.get(url, timeout=60)
    res.raise_for_status()
    got = "sha384-" + base64.b64encode(hashlib.sha384(res.content).digest()).decode()
    assert got == sri, f"{url} changed: browsers now refuse it"
