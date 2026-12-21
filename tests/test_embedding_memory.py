import weakref
import zipfile

import numpy as np
import pandas as pd
import pytest

from what_to_id.arms import Novelty, Similarity, _EmbeddingStore, load_embeddings
from what_to_id.batches import build_batches
from what_to_id.embed import save_embeddings
from what_to_id.signals import batch_signals

from .conftest import make_pool


def test_store_releases_previous_file(tmp_path):
    paths = {group: tmp_path / f"{group}.npz" for group in ("Aves", "Insecta")}
    for path in paths.values():
        np.savez(path, ids=[1, 2], E=np.eye(2))
    store = _EmbeddingStore(paths)
    first = store.lookup("Aves")
    references = [weakref.ref(array) for array in first]
    del first
    store.lookup("Insecta")
    assert all(reference() is None for reference in references)
    np.testing.assert_array_equal(store.lookup("Aves")[1], np.eye(2))


def test_build_lists_share_one_loaded_copy(tmp_path):
    from what_to_id.cli import _make_arms

    path = tmp_path / "Aves.npz"
    np.savez(path, ids=[1, 2], E=np.eye(2))
    arms = _make_arms(["similarity", "novelty", "recency"], 2, {"Aves": path}, {"Aves": path})
    assert arms["similarity"]._lookup("Aves")[1] is arms["novelty"]._pool.lookup("Aves")[1]


def test_store_keeps_only_the_asked_rows(tmp_path):
    path = tmp_path / "Aves.npz"
    np.savez(path, ids=[5, 3, 9, 1], E=np.eye(4))
    ids, E = _EmbeddingStore({"Aves": path}, keep=np.array([9, 5, 7])).lookup("Aves")
    np.testing.assert_array_equal(ids, [5, 9])
    np.testing.assert_array_equal(E, np.eye(4, dtype=np.float32)[[0, 2]])
    assert _EmbeddingStore({"Aves": path}, keep=np.array([], dtype=np.int64)).lookup("Aves")[
        1
    ].shape == (0, 4)


@pytest.mark.parametrize("dtype", [np.float16, np.float32, np.float64])
def test_kept_rows_equal_the_whole_load_and_unkept_rows_are_still_validated(tmp_path, dtype):
    rng = np.random.default_rng(0)  # signed axis rows: unit norm in float16 too
    E = (np.eye(3)[rng.integers(0, 3, 20_000)] * rng.choice([-1, 1], (20_000, 1))).astype(dtype)
    ids = np.arange(len(E))[::-1]
    path = tmp_path / "e.npz"
    np.savez_compressed(path, ids=ids, E=E)
    keep = np.array([19_999, 8191, 8192, 0, -5])
    whole_ids, whole, _ = load_embeddings(path)
    np.testing.assert_array_equal(whole, E.astype(np.float32))
    kept_ids, kept, _ = load_embeddings(path, keep)
    np.testing.assert_array_equal(kept_ids, whole_ids[np.isin(whole_ids, keep)])
    np.testing.assert_array_equal(kept, whole[np.isin(whole_ids, keep)])
    E[10_000] = 0
    np.savez_compressed(path, ids=ids, E=E)
    with pytest.raises(ValueError, match="unit norm"):
        load_embeddings(path, keep)


@pytest.mark.parametrize("bad_value", [None, np.nan, 2.0])
def test_validation_bounds_workspace_and_checks_last_chunk(tmp_path, monkeypatch, bad_value):
    E = np.zeros((8193, 2), dtype=np.float32)
    E[:, 0] = 1
    if bad_value is not None:
        E[-1, 0] = bad_value
    path = tmp_path / "e.npz"
    np.savez(path, ids=np.arange(len(E)), E=E)
    original = np.linalg.norm
    sizes = []

    def bounded_norm(X, *args, **kwargs):
        sizes.append(len(X))
        assert len(X) <= 8192
        return original(X, *args, **kwargs)

    monkeypatch.setattr(np.linalg, "norm", bounded_norm)
    if bad_value is None:
        np.testing.assert_array_equal(load_embeddings(path)[1], E)
        assert sizes == [8192, 1]
    else:
        with pytest.raises(ValueError, match="finite|unit norm"):
            load_embeddings(path)


@pytest.mark.labelfirst
def test_multigroup_selection_and_signals_match_separate_group_builds(tmp_path):
    import labelfirst

    assert callable(labelfirst.CoreSet)
    pool = make_pool(40, groups=["Aves", "Insecta"])
    pool["cell_score"] = np.linspace(0, 1, len(pool))
    candidates, references = {}, {}
    for group, rows in pool.groupby("iconic_taxon"):
        vectors = np.random.default_rng(12).normal(size=(len(rows), 16)).astype(np.float32)
        vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
        candidates[group], references[group] = (
            tmp_path / f"e_{group}.npz",
            tmp_path / f"r_{group}.npz",
        )
        np.savez(candidates[group], ids=rows["id"].to_numpy(), E=vectors)
        np.savez(references[group], ids=np.arange(3), E=vectors[:3])
    assignment = pd.DataFrame({"id": pool["id"], "arm": ["similarity", "novelty"] * 20})

    def build(rows):
        arms = {
            "similarity": Similarity(candidates, batch_size=4),
            "novelty": Novelty(candidates, references),
        }
        batches = build_batches(rows, assignment, arms, size=4, seed=3)
        return batches, batch_signals(batches, candidates, references)

    all_batches, all_signals = build(pool)
    separate = [build(rows) for _, rows in pool.groupby("iconic_taxon")]
    for actual, expected in (
        (all_batches, pd.concat([item[0] for item in separate])),
        (all_signals, pd.concat([item[1] for item in separate])),
    ):
        order = ["batch_id", "position"] if "position" in actual else ["batch_id"]
        pd.testing.assert_frame_equal(
            actual.sort_values(order).reset_index(drop=True),
            expected.sort_values(order).reset_index(drop=True),
            check_exact=True,
        )


@pytest.mark.parametrize("n", [0, 1, 8192, 8193])
def test_blockwise_save_is_byte_identical_to_saving_the_array(tmp_path, n):
    E = np.random.default_rng(1).normal(size=(8200, 3)).astype(np.float32)
    np.lib.format.open_memmap(tmp_path / "scratch.npy", mode="w+", dtype=np.float32, shape=E.shape)[
        :
    ] = E  # the scratch holds more rows than n, as after compaction
    ids, lat = np.arange(n), np.zeros(n)
    kwargs = dict(ids=ids, lat=lat, lon=lat, backbone="b", emb_device="d", failed_ids=[])
    save_embeddings(tmp_path / "a.npz", E=E[:n], **kwargs)
    save_embeddings(tmp_path / "b.npz", E=(tmp_path / "scratch.npy", n), **kwargs)
    with zipfile.ZipFile(tmp_path / "a.npz") as a, zipfile.ZipFile(tmp_path / "b.npz") as b:
        # members, not file bytes: zip entries carry a timestamp
        fields = [
            [(i.filename, i.compress_type, i.CRC, i.compress_size) for i in z.infolist()]
            for z in (a, b)
        ]
        assert fields[0] == fields[1]
        assert a.read("E.npy") == b.read("E.npy")


def test_ids_only_load_keeps_ids_and_width_and_still_validates(tmp_path):
    path = tmp_path / "e.npz"
    E = np.eye(3, dtype=np.float32)
    np.savez(path, ids=[7, 5, 9], E=E)
    ids, empty, _ = load_embeddings(path, vectors=False)
    np.testing.assert_array_equal(ids, [7, 5, 9])
    assert empty.shape == (0, 3)
    E[1] = 0
    np.savez(path, ids=[7, 5, 9], E=E)
    with pytest.raises(ValueError, match="unit norm"):
        load_embeddings(path, vectors=False)
