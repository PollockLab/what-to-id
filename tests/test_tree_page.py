"""The tree of life page: one self-contained file, the map's META copied in, clear errors."""

import gzip
import json
import re

import numpy as np
import pytest

from what_to_id import page_nav, split_page, tree_page
from what_to_id.map_points import encode_points
from what_to_id.page_map import render_map

from .embeddings_fixture import TREE, pool_frame


def write_site(root, tree=TREE, pool=None, place_id=7085):
    blobs, meta = encode_points(pool_frame(np.arange(1, 301)) if pool is None else pool, tree)
    for name, blob in blobs.items():
        (root / name).write_bytes(blob)
    (root / "map.html").write_text(render_map(meta, freeze=None, place_id=place_id))
    return meta


def test_build_inlines_everything_and_copies_the_map_meta(tmp_path):
    meta = write_site(tmp_path)
    html = tree_page.build(tmp_path).read_text()
    assert not re.findall(r"__[A-Z_]+__", html)
    assert "<script src=" not in html
    # the landing page's header, not the old tab row
    assert 'id="hmbtn"' in html and '<nav class="site-nav"' not in html
    assert page_nav.HELP_CSS in html
    cfg = json.loads(re.search(r"var CFG=(.*?);</script>", html).group(1))
    assert cfg["meta"]["taxa"] == meta["taxa"] and cfg["mapUrl"] == "map.html"
    assert cfg["meta"]["group_ids"] == meta["group_ids"]


def test_the_national_tree_names_canada_where_the_bc_tree_names_bc(tmp_path):
    for name, place in (("bc", 7085), ("ca", 6712)):
        (tmp_path / name).mkdir()
        write_site(tmp_path / name, place_id=place)
    bc, ca = (tree_page.build(tmp_path / d).read_text() for d in ("bc", "ca"))
    assert "Every observation in BC that" in bc and "\u00a0· BC</span>" in bc
    assert "Every observation in Canada that" in ca and "\u00a0· Canada</span>" in ca
    assert "identifiers in Canada" in ca and "identifiers in BC" not in ca


def test_without_the_map_it_says_to_build_the_map_first(tmp_path):
    with pytest.raises(FileNotFoundError, match="build the map first"):
        tree_page.build(tmp_path)


def test_a_taxa_file_without_counts_is_refused(tmp_path):
    meta = write_site(tmp_path)
    taxa = tmp_path / meta["taxa"].split("?")[0]
    rows = [r[:5] for r in json.loads(gzip.decompress(taxa.read_bytes()))]
    taxa.write_bytes(gzip.compress(json.dumps(rows).encode()))
    with pytest.raises(ValueError, match="--tree"):
        tree_page.build(tmp_path)


def test_the_tree_is_reached_through_explore_not_its_own_tab():
    assert 'href="tree.html"' not in page_nav.nav("explore.html", {"tree.html", "explore.html"})
    assert 'href="tree.html"' not in page_nav.nav("map.html")


def test_the_split_page_offers_the_tree_only_once_it_is_built(tmp_path):
    html = split_page.build(tmp_path).read_text()
    assert 'data-p="tree"' not in html and 'href="tree.html"' not in html and "tree:null" in html
    write_site(tmp_path)
    tree_page.build(tmp_path)
    html = split_page.build(tmp_path).read_text()
    assert 'data-p="tree"' in html and 'tree:"tree.html"' in html


def test_the_split_page_links_an_optional_page_only_once_it_is_built(tmp_path):
    assert 'href="confusion.html"' not in split_page.build(tmp_path).read_text()
    (tmp_path / "confusion.html").write_text("<html></html>")
    assert 'href="confusion.html"' in split_page.build(tmp_path).read_text()


def test_the_old_split_page_forwards_to_explore_with_its_hash(tmp_path):
    split_page.build(tmp_path)
    old = (tmp_path / "split.html").read_text()
    assert "location.replace('explore.html'+location.search+location.hash)" in old


def test_the_about_text_names_the_pool_date_when_the_map_has_one(tmp_path):
    meta = write_site(tmp_path)
    (tmp_path / "map.html").write_text(render_map(meta, freeze="2026-11-17"))
    assert (
        "The pool is as of 2026-11-17. Every observation" in tree_page.build(tmp_path).read_text()
    )


def test_the_about_text_has_no_pool_date_without_one(tmp_path):
    write_site(tmp_path)
    html = tree_page.build(tmp_path).read_text()
    assert "The pool is as of" not in html and '<p id="about" hidden>Every observation' in html
