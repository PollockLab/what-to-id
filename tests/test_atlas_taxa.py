"""Taxon text vectors: table from the pool, file layout, manifest entry (fake tower, no torch)."""

import gzip
import json

import numpy as np
import pandas as pd
import pytest

from what_to_id import atlas_taxa
from what_to_id.atlas_index_io import write_manifest

DIMS = 8


def fake_embed(prompts):
    """Deterministic non-unit vectors keyed by the prompt text."""
    out = np.zeros((len(prompts), DIMS), dtype=np.float32)
    for i, prompt in enumerate(prompts):
        out[i] = np.random.default_rng(sum(map(ord, prompt))).standard_normal(DIMS) + 3.0
    return out


@pytest.fixture
def pool(tmp_path):
    path = tmp_path / "pool.parquet"
    pd.DataFrame(
        {
            "taxon_id": [3, 1, 1, 2, 4, 5, None],
            "taxon_name": ["Lobaria  pulmonaria", "Acer", "Acer", "Zea mays", "acer", "Poa", None],
            "common_name": ["Lungwort", None, "Maple", "Corn", "", "", "Ghost"],
        }
    ).to_parquet(path)
    return path


@pytest.fixture
def index(tmp_path):
    out = tmp_path / "idx"
    out.mkdir()
    write_manifest(out, {"version": 2, "dims": DIMS, "parts": []})
    return out


def test_table_is_distinct_sorted_and_prefers_a_common_name(pool):
    assert atlas_taxa.taxa_table(pool) == [
        ("Acer", "Maple"),
        ("Lobaria pulmonaria", "Lungwort"),
        ("Poa", ""),
        ("Zea mays", "Corn"),
    ]


def test_build_writes_consistent_files_and_manifest(pool, index):
    entry = atlas_taxa.build(pool, index, fake_embed)
    manifest = json.loads((index / "manifest.json").read_text())
    assert manifest["version"] == 2 and manifest["taxa"] == entry
    assert entry["count"] == 4 and entry["dims"] == DIMS and entry["prompt"] == "a photo of {}"
    assert entry["names"].startswith("taxa-") and entry["vectors"].startswith("taxa-")
    lines = gzip.decompress((index / entry["names"]).read_bytes()).decode().split("\n")
    assert lines == ["Acer\tMaple", "Lobaria pulmonaria\tLungwort", "Poa\t", "Zea mays\tCorn", ""]
    raw = np.fromfile(index / entry["vectors"], dtype="<f2")
    assert raw.size == 4 * DIMS
    vectors = raw.reshape(4, DIMS).astype(np.float32)
    np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-3)
    want = fake_embed(["a photo of Lobaria pulmonaria"])[0]
    np.testing.assert_allclose(vectors[1], want / np.linalg.norm(want), atol=1e-3)


def test_rebuild_is_deterministic_and_removes_replaced_files(pool, index):
    first = atlas_taxa.build(pool, index, fake_embed)
    assert atlas_taxa.build(pool, index, fake_embed) == first
    assert sorted(p.name for p in index.glob("taxa-*")) == sorted(
        [first["names"], first["vectors"]]
    )
    changed = atlas_taxa.build(pool, index, lambda p: fake_embed(p)[::-1])
    assert changed["vectors"] != first["vectors"] and changed["names"] == first["names"]
    assert sorted(p.name for p in index.glob("taxa-*")) == sorted(
        [changed["names"], changed["vectors"]]
    )
    assert not list(index.glob("*.tmp"))


def test_build_rejects_bad_input(tmp_path, pool, index):
    with pytest.raises(ValueError, match="expected"):
        atlas_taxa.build(pool, index, lambda p: np.ones((len(p), DIMS + 1), "f4"))
    with pytest.raises(ValueError, match="zero-length"):
        atlas_taxa.build(pool, index, lambda p: np.zeros((len(p), DIMS), "f4"))
    empty = tmp_path / "empty.parquet"
    pd.DataFrame({"taxon_name": [None], "common_name": [None]}).to_parquet(empty)
    with pytest.raises(ValueError, match="no taxon_name"):
        atlas_taxa.build(empty, index, fake_embed)
    assert "taxa" not in json.loads((index / "manifest.json").read_text())
    with pytest.raises(FileNotFoundError):
        atlas_taxa.build(pool, tmp_path / "missing", fake_embed)


def test_renames_mix_both_names_in_files_of_their_own(tmp_path, pool, index):
    taxa = atlas_taxa.build(pool, index, fake_embed)
    before = (index / taxa["vectors"]).read_bytes()
    names = tmp_path / "renames.tsv"
    # an unlisted current name and an older name that is itself a listed taxon are left out
    names.write_text("lobaria pulmonaria\tSticta pulmonaria\nNot here\tGone\nAcer\tPoa\n")
    entry = atlas_taxa.renames(names, index, fake_embed)
    manifest = json.loads((index / "manifest.json").read_text())
    assert manifest["renames"] == entry and manifest["taxa"] == taxa and entry["count"] == 1
    assert (index / taxa["vectors"]).read_bytes() == before
    text = gzip.decompress((index / entry["names"]).read_bytes()).decode()
    assert text == "Lobaria pulmonaria\tSticta pulmonaria\tLungwort\n"
    new, old = fake_embed(["a photo of Lobaria pulmonaria", "a photo of Sticta pulmonaria"])
    want = new / np.linalg.norm(new) + old / np.linalg.norm(old)
    got = np.fromfile(index / entry["vectors"], "<f2").astype("f4")
    np.testing.assert_allclose(got, want / np.linalg.norm(want), atol=1e-3)


def test_renames_reject_a_repeated_or_empty_list(tmp_path, pool, index):
    atlas_taxa.build(pool, index, fake_embed)
    names = tmp_path / "renames.tsv"
    names.write_text("Acer\tAcera\nacer\tAcerum\n")
    with pytest.raises(ValueError, match="twice"):
        atlas_taxa.renames(names, index, fake_embed)
    names.write_text("Gone\tOlder\n")
    with pytest.raises(ValueError, match="renames no taxon"):
        atlas_taxa.renames(names, index, fake_embed)
    for bad in ("Acer\tAcera\n\n", "Acer\t\n", "Acer\tAcera\tx\n", "Acer \tAcera\n"):
        names.write_text(bad)
        with pytest.raises(ValueError, match=r"renames.tsv:\d is not"):
            atlas_taxa.renames(names, index, fake_embed)


@pytest.mark.parametrize("names2", [("Quercus rubra", "oak"), ("Aus", "Oaks"), ("Oak", "")])
@pytest.mark.parametrize("common", ["Oak", "Oaks"])
def test_renames_leave_out_a_common_name_another_taxon_has(tmp_path, index, names2, common):
    pool = tmp_path / "shared.parquet"
    pd.DataFrame(
        {"taxon_name": ["Quercus alba", names2[0]], "common_name": [common, names2[1]]}
    ).to_parquet(pool)
    atlas_taxa.build(pool, index, fake_embed)
    names = tmp_path / "renames.tsv"
    names.write_text("Quercus alba\tQuercus candida\n")
    entry = atlas_taxa.renames(names, index, fake_embed)
    text = gzip.decompress((index / entry["names"]).read_bytes()).decode()
    assert text == "Quercus alba\tQuercus candida\t\n"


def test_aliases_give_a_name_on_several_rows_to_the_taxon_asked_for(tmp_path, index):
    pool = tmp_path / "shared.parquet"
    pd.DataFrame(
        {
            "taxon_name": ["Pica hudsonia", "Pica hudsonia minor", "Corvus corax"],
            "common_name": ["Magpie", "Magpie", "Raven"],
        }
    ).to_parquet(pool)
    atlas_taxa.build(pool, index, fake_embed)
    names = tmp_path / "names.tsv"
    names.write_text("Pica hudsonia\tMagpie\nCorvus corax\tBig Crow\nCorvus corax\tMagpies\n")
    entry = atlas_taxa.aliases(names, index)
    text = gzip.decompress((index / entry["names"]).read_bytes()).decode()
    assert text == "Corvus corax\tbig crow\nPica hudsonia\tmagpie\n"


def test_aliases_fold_names_and_drop_the_ambiguous(tmp_path, pool, index):
    taxa = atlas_taxa.build(pool, index, fake_embed)
    names = tmp_path / "fr.tsv"
    names.write_text(
        "acer\tÉrable\nAcer\tPlane\nPoa\tPâturin\nPoa\tErable\nPoa\tFoins\nZea mays\tMaïs d’Inde\n"
        "Lobaria  pulmonaria\tx\nLobaria pulmonaria\tŒil-de-bœuf\nZea mays\tFoin\nGone\tParti\n"
        "Acer\tCorns\nZea mays\tCorn\n"  # listed for Zea mays, so never for Acer
    )
    entry = atlas_taxa.aliases(names, index)
    manifest = json.loads((index / "manifest.json").read_text())
    assert manifest["aliases"] == entry and manifest["taxa"] == taxa and entry["count"] == 4
    text = gzip.decompress((index / entry["names"]).read_bytes()).decode()
    # Erable is first for Acer only, so it is Acer's; foin and foins are nobody's first name
    assert text == (
        "Acer\terable\tplane\nLobaria pulmonaria\toeil de boeuf\n"
        "Poa\tpaturin\nZea mays\tmais d inde\n"
    )
    names.write_text("Gone\tParti\n")
    with pytest.raises(ValueError, match="names no taxon"):
        atlas_taxa.aliases(names, index)
    names.write_text("Acer\n")
    with pytest.raises(ValueError, match=r"fr.tsv:1 is not"):
        atlas_taxa.aliases(names, index)
