"""Completion cannot hide missing rows, corrupt vectors or changed cache identity."""

import json

import numpy as np
import pandas as pd
import pytest

from what_to_id import bulk_completion as completion
from what_to_id import bulk_embeddings as bulk
from what_to_id.manifest import sha256_file
from what_to_id.staging import staged_rows_digest


def write_json(path, value):
    path.write_text(json.dumps(value))


def trusted_csv(path, rows):
    rows.to_csv(path, index=False)
    path.with_name(path.name + ".sha256").write_text(sha256_file(path))


@pytest.fixture
def run(tmp_path):
    pool = tmp_path / "pool.csv"
    rows = pd.DataFrame({"id": [1, 2, 3], "photo_url": [f"https://x.test/{i}" for i in (1, 2, 3)]})
    rows.to_csv(pool, index=False)
    manifest = bulk.prepare(pool, tmp_path / "inputs", 3)
    photos, results, source = (tmp_path / name for name in ("photos", "results", "source"))
    for directory in (photos, results, source):
        directory.mkdir()
    for name in ("embed.py", "bulk_embeddings.py"):
        (source / name).write_text(f"# frozen {name}\n")
    runtime = {"device": "cuda", "packages": dict.fromkeys(completion._PACKAGES, "1.0")}
    write_json(source / "runtime-identity.json", runtime)
    (photos / "0.tar").write_bytes(b"staged archive")
    write_json(
        photos / "0.json", {"expected": 3, "rows_sha256": staged_rows_digest(rows), "failures": []}
    )
    shard = results / "shard-00000"
    shard.mkdir()
    vectors = np.full((3, 1024), 1 / 32, dtype=np.float32)
    np.savez_compressed(
        shard / "vectors.npz", ids=rows.id.to_numpy(), E=vectors, backbone="bioclip25"
    )
    spec = json.loads(manifest.read_text())["shards"][0]
    state = {
        "identity": {
            "manifest_sha256": sha256_file(manifest),
            "model_revision": bulk.MODEL_REVISION,
            "model_sha256": bulk.MODEL_HASHES,
            "runtime": runtime,
            "encoder_source_sha256": {
                name: sha256_file(source / name) for name in ("embed.py", "bulk_embeddings.py")
            },
            "preprocessing": completion._PREPROCESSING,
            "batch": 32,
            "shard_index": 0,
            "shard_input_sha256": spec["sha256"],
        },
        "vectors_file": "vectors.npz",
        "vectors_sha256": sha256_file(shard / "vectors.npz"),
        "completed_count": 3,
        "status": "complete",
        "failures": {},
        "photos_sha256": dict.fromkeys(("1", "2", "3"), "a" * 64),
    }
    write_json(shard / "state.json", state)
    return manifest, results, photos, source


def state_path(run):
    return run[1] / "shard-00000" / "state.json"


def change_state(run, modify):
    path = state_path(run)
    state = json.loads(path.read_text())
    modify(state)
    write_json(path, state)


def replace_vectors(run, ids, vectors):
    path = state_path(run).parent / "vectors.npz"
    np.savez_compressed(path, ids=ids, E=vectors, backbone="bioclip25")
    change_state(run, lambda state: state.update(vectors_sha256=sha256_file(path)))


def partial(run, error="photo missing from offline cache", staged=True):
    replace_vectors(run, np.array([1, 2]), np.full((2, 1024), 1 / 32, dtype=np.float32))

    def update(state):
        state.update(status="partial", completed_count=2, failures={"3": error})
        state["photos_sha256"].pop("3")

    change_state(run, update)
    if staged:
        path = run[2] / "0.json"
        ledger = json.loads(path.read_text())
        ledger["failures"] = [[3, "HTTP403 after retries"]]
        write_json(path, ledger)


def test_collects_complete_frozen_vectors(run, tmp_path):
    report = completion.audit(*run)
    assert report["status"] == "complete"
    assert report["encoded_count"] == 3
    out = tmp_path / "collected"
    receipt = completion.finalize(*run, out)
    assert receipt["target_count"] == 3
    assert np.load(out / "ids.npy").tolist() == [1, 2, 3]
    assert np.load(out / "E.npy", mmap_mode="r").shape == (3, 1024)
    assert json.loads((out / "COMPLETE.json").read_text()) == receipt
    for name, record in receipt["files"].items():
        assert record["sha256"] == sha256_file(out / name)
    assert completion.finalize(*run, out) == receipt


def test_accounted_partial_is_usable_without_changing_native_state(run, tmp_path):
    partial(run)
    before = state_path(run).read_bytes()
    report = completion.audit(*run)
    assert report["status"] == "complete_with_unavailable_photos"
    assert report["retry_tasks"] == []
    assert report["encoded_count"] == 2
    assert report["unavailable"] == {"3": "HTTP403 after retries"}
    out = tmp_path / "collected"
    receipt = completion.finalize(*run, out)
    assert receipt["unavailable_count"] == 1
    assert receipt["target_count"] == 3
    assert state_path(run).read_bytes() == before
    assert np.load(out / "ids.npy").tolist() == [1, 2]


def test_all_unavailable_produces_empty_vectors_and_explicit_accounting(run, tmp_path):
    replace_vectors(run, np.empty(0, dtype=np.int64), np.empty((0, 1024), dtype=np.float32))
    change_state(
        run,
        lambda state: state.update(
            status="partial",
            completed_count=0,
            photos_sha256={},
            failures=dict.fromkeys(("1", "2", "3"), "photo missing from offline cache"),
        ),
    )
    path = run[2] / "0.json"
    ledger = json.loads(path.read_text())
    ledger["failures"] = [[i, "unavailable"] for i in (1, 2, 3)]
    write_json(path, ledger)
    out = tmp_path / "empty"
    receipt = completion.finalize(*run, out)
    assert receipt["encoded_count"] == 0
    assert receipt["unavailable_count"] == 3
    assert np.load(out / "E.npy").shape == (0, 1024)


@pytest.mark.parametrize(
    "error,staged", [("decoder failed", True), ("photo missing from offline cache", False)]
)
def test_unexplained_missing_rows_require_retry(run, tmp_path, error, staged):
    partial(run, error, staged)
    report = completion.audit(*run)
    assert report["status"] == "needs_retry"
    assert report["retry_tasks"] == [0]
    assert report["unavailable_count"] == 0
    out = tmp_path / "collected"
    with pytest.raises(ValueError, match="needs_retry"):
        completion.finalize(*run, out)
    assert not out.exists()


def test_missing_output_requires_retry(run):
    state_path(run).unlink()
    assert completion.audit(*run)["retry_tasks"] == [0]


@pytest.mark.parametrize(
    "mutation",
    [
        lambda state: state["identity"].update(model_revision="changed"),
        lambda state: state["identity"].update(batch=64),
        lambda state: state["identity"]["runtime"]["packages"].update(torch="changed"),
        lambda state: state.update(vectors_file="../../outside.npz"),
        lambda state: state.update(vectors_sha256="b" * 64),
        lambda state: state["photos_sha256"].pop("1"),
        lambda state: state["photos_sha256"].update({"1": "bad"}),
    ],
)
def test_invalid_provenance_is_blocked(run, mutation):
    change_state(run, mutation)
    report = completion.audit(*run)
    assert report["status"] == "blocked"
    assert report["fatal_errors"]


@pytest.mark.parametrize("kind", ["nan", "norm", "dimension", "duplicate", "float-ids", "dtype"])
def test_invalid_vectors_are_blocked(run, kind):
    ids = np.array([1, 2, 3])
    vectors = np.full((3, 1024), 1 / 32, dtype=np.float32)
    if kind == "nan":
        vectors[0, 0] = np.nan
    elif kind == "norm":
        vectors[0] *= 2
    elif kind == "dimension":
        vectors = vectors[:, :1000]
    elif kind == "duplicate":
        ids = np.array([1, 1, 3])
    elif kind == "float-ids":
        ids = ids.astype(float)
    else:
        vectors = vectors.astype(np.float64)
    replace_vectors(run, ids, vectors)
    assert completion.audit(*run)["status"] == "blocked"


@pytest.mark.parametrize("missing", ["archive", "ledger", "runtime"])
def test_missing_prerequisites_block_gpu_retry(run, missing):
    path = {
        "archive": run[2] / "0.tar",
        "ledger": run[2] / "0.json",
        "runtime": run[3] / "runtime-identity.json",
    }[missing]
    path.unlink()
    assert completion.audit(*run)["status"] == "blocked"


def test_active_lock_blocks_collection(run):
    (state_path(run).parent / ".writer-lock").mkdir()
    report = completion.audit(*run)
    assert report["status"] == "blocked"
    assert "writer lock" in report["fatal_errors"][0]


@pytest.mark.parametrize(
    "failure", [[[9, "missing"]], [[3, "missing"], [3, "again"]], [[3]], [[True, "missing"]]]
)
def test_invalid_staging_failure_ledger_is_blocked(run, failure):
    path = run[2] / "0.json"
    ledger = json.loads(path.read_text())
    ledger["failures"] = failure
    write_json(path, ledger)
    assert completion.audit(*run)["status"] == "blocked"


def reuse_fixture(tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    prior = pd.DataFrame(
        {
            "id": [10, 11],
            "iconic_taxon": ["Aves", "Aves"],
            "photo_url": ["https://x.test/10", "https://x.test/11"],
        }
    )
    prior_csv, current_csv = tmp_path / "prior.csv", tmp_path / "current.csv"
    trusted_csv(prior_csv, prior)
    trusted_csv(current_csv, prior.iloc[:1])
    vector = cache / "embeddings_Aves.npz"
    np.savez_compressed(
        vector,
        ids=np.array([10, 11]),
        E=np.full((2, 1024), 1 / 32, dtype=np.float32),
        backbone="bioclip25",
    )
    integrity = tmp_path / "integrity.json"
    write_json(
        integrity,
        {
            "status": "verified",
            "model_revision": bulk.MODEL_REVISION,
            "model_sha256": bulk.MODEL_HASHES,
            "total_rows": 2,
            "groups": {"Aves": {"rows": 2, "sha256": sha256_file(vector)}},
        },
    )
    full_csv = tmp_path / "full.csv"
    trusted_csv(full_csv, pd.DataFrame({"id": [1, 2, 3, 10]}))
    return cache, current_csv, prior_csv, integrity, full_csv


def test_merges_only_identity_eligible_cache_rows(run, tmp_path):
    reuse = reuse_fixture(tmp_path)
    out = tmp_path / "full"
    receipt = completion.finalize(*run, out, *reuse)
    assert receipt["scope"] == "full frozen target"
    assert receipt["reused_count"] == 1
    assert receipt["encoded_count"] == 4
    assert np.load(out / "ids.npy").tolist() == [1, 2, 3, 10]


@pytest.mark.parametrize("problem", ["photo", "checksum", "prior", "full", "vector"])
def test_reuse_and_full_coverage_fail_closed(run, tmp_path, problem):
    reuse = reuse_fixture(tmp_path)
    cache, current, prior, _, full = reuse
    if problem == "photo":
        rows = pd.read_csv(current)
        rows.loc[0, "photo_url"] = "https://x.test/changed"
        trusted_csv(current, rows)
    elif problem == "checksum":
        current.write_text(current.read_text().replace("10", "12"))
    elif problem == "prior":
        trusted_csv(prior, pd.read_csv(prior).iloc[:1])
    elif problem == "full":
        trusted_csv(full, pd.DataFrame({"id": [1, 2, 3, 10, 12]}))
    else:
        (cache / "embeddings_Aves.npz").write_bytes(b"corrupt")
    out = tmp_path / "full"
    with pytest.raises(ValueError):
        completion.finalize(*run, out, *reuse)
    assert not (out / "COMPLETE.json").exists()
    assert not list(tmp_path.glob(".full-*"))


def test_resumes_only_owned_incomplete_collection(run, tmp_path):
    out = tmp_path / "collected"
    receipt = completion.finalize(*run, out)
    (out / "COMPLETE.json").unlink()
    (out / "E.npy").write_bytes(b"interrupted output")
    assert completion.finalize(*run, out) == receipt
    assert np.load(out / "E.npy").shape == (3, 1024)


@pytest.mark.parametrize("problem", ["data", "receipt", "owner", "unknown"])
def test_restart_rejects_corruption_or_unknown_files(run, tmp_path, problem):
    out = tmp_path / "collected"
    completion.finalize(*run, out)
    if problem == "data":
        (out / "E.npy").write_bytes(b"corrupt")
    elif problem == "receipt":
        receipt = json.loads((out / "COMPLETE.json").read_text())
        receipt["manifest_sha256"] = "bad"
        write_json(out / "COMPLETE.json", receipt)
    elif problem == "owner":
        write_json(out / "OWNER.json", {})
    else:
        (out / "my-notes.txt").write_text("unrelated")
    with pytest.raises(ValueError):
        completion.finalize(*run, out)


def test_does_not_claim_unowned_nonempty_destination(run, tmp_path):
    out = tmp_path / "collected"
    out.mkdir()
    (out / "my-data.txt").write_text("preserve")
    with pytest.raises(ValueError, match="unowned"):
        completion.finalize(*run, out)
    assert (out / "my-data.txt").read_text() == "preserve"
