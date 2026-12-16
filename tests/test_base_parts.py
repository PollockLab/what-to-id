"""The base release splits into parts that assemble exactly like the single file."""

import json

import numpy as np
import pandas as pd
import pytest

from what_to_id.arms import load_embeddings
from what_to_id.artifacts import load_bundle
from what_to_id.assemble_bundle import assemble
from what_to_id.base_parts import build, main
from what_to_id.manifest import sha256_file

from .conftest import make_pool

DIM = 8


@pytest.fixture
def setup(tmp_path):
    pool = make_pool(60, groups=["Aves", "Insecta"])
    pool.to_parquet(tmp_path / "pool.parquet", index=False)
    ids = pool["id"].to_numpy()[:-4]  # the last rows are never encoded
    E = np.random.default_rng(0).normal(size=(len(ids), DIM)).astype(np.float32)
    (tmp_path / "done").mkdir()
    np.save(tmp_path / "done" / "ids.npy", ids)
    np.save(tmp_path / "done" / "E.npy", E)
    ref = tmp_path / "ref"
    ref.mkdir()
    for group in ("Aves", "Insecta"):
        np.savez(ref / f"emb_{group}_bioclip25.npz", ids=np.arange(3), E=np.eye(DIM)[:3])
    return tmp_path, str(ref / "emb_{group}_bioclip25.npz")


def _bundle(tmp, reference, base, name):
    deltas = tmp / "deltas"
    deltas.mkdir(exist_ok=True)
    assemble(tmp / "pool.parquet", base, deltas, reference, tmp / name, max_uncovered_share=0.5)
    candidates, _ = load_bundle(tmp / name)
    return {g: load_embeddings(p)[:2] for g, p in candidates.items()}


def test_split_assembles_like_single_file(setup):
    tmp, reference = setup
    whole = build(tmp / "pool.parquet", [tmp / "done"], tmp / "whole")
    split = build(tmp / "pool.parquet", [tmp / "done"], tmp / "split", max_bytes=4096 + 10 * 24)
    assert not list((tmp / "whole").glob("base_*.*.npz"))
    parts = split["files"]["Aves"]["parts"]
    assert len(parts) > 1 and sum(p["rows"] for p in parts) == split["files"]["Aves"]["rows"]
    for p in parts:
        assert p["sha256"] == sha256_file(tmp / "split" / p["file"])
    assert whole["files"]["Aves"]["rows"] == split["files"]["Aves"]["rows"]
    assert (
        whole["files"]["Aves"]["missing_from_base"] + whole["files"]["Insecta"]["missing_from_base"]
        == 4
    )
    a, b = _bundle(tmp, reference, tmp / "whole", "a"), _bundle(tmp, reference, tmp / "split", "b")
    assert a.keys() == b.keys()
    for g in a:
        np.testing.assert_array_equal(a[g][0], b[g][0])
        np.testing.assert_array_equal(a[g][1], b[g][1])


def test_manifest_and_npz_dtype(setup):
    tmp, _ = setup
    main(["--pool", str(tmp / "pool.parquet"), "--src", str(tmp / "done"), "--out", str(tmp / "o")])
    manifest = json.loads((tmp / "o" / "base_manifest.json").read_text())
    assert manifest["dtype"] == "float16" and manifest["model"] == "bioclip25"
    entry = manifest["files"]["Insecta"]
    assert entry["file"] == "base_Insecta.npz" and entry["sha256"] == sha256_file(
        tmp / "o" / entry["file"]
    )
    with np.load(tmp / "o" / entry["file"]) as z:
        assert z["E"].dtype == np.float16 and list(z["ids"]) == sorted(z["ids"])


def test_rejects_duplicate_ids_and_tiny_max_bytes(setup):
    tmp, _ = setup
    done = tmp / "done"
    with pytest.raises(ValueError, match="duplicate"):
        build(tmp / "pool.parquet", [done, done], tmp / "o")
    with pytest.raises(ValueError, match="max-bytes"):
        build(tmp / "pool.parquet", [done], tmp / "o", max_bytes=100)


def test_emb_writes_the_reference_files_embed_writes(setup):
    tmp, _ = setup
    assert (
        main(
            [
                "--pool",
                str(tmp / "pool.parquet"),
                "--src",
                str(tmp / "done"),
                "--out",
                str(tmp / "emb"),
                "--emb",
            ]
        )
        == 0
    )
    pool = pd.read_parquet(tmp / "pool.parquet").set_index("id")
    done = np.load(tmp / "done" / "ids.npy")
    seen = 0
    for group in ("Aves", "Insecta"):
        with np.load(tmp / "emb" / f"emb_{group}_bioclip25.npz") as z:
            assert z["E"].dtype == np.float32 and list(z["ids"]) == sorted(z["ids"])
            assert set(pool.loc[z["ids"], "iconic_taxon"]) == {group}
            assert np.array_equal(z["lat"], pool.loc[z["ids"], "lat"].to_numpy())
            seen += len(z["ids"])
    assert seen == len(done)
