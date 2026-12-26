"""No page runs another site's script unless its bytes match a hash: every page shares its origin
with the stored iNaturalist sign in, which any script on it can read."""

import re
from pathlib import Path

from what_to_id import embeddings_page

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
