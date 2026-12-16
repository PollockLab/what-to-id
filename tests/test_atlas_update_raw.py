"""The atlas update for a pool with no search index: plan from vector files, write a raw delta."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from what_to_id import atlas_update as au


def write_vectors(path, ids, *, dims=4):
    E = np.random.default_rng(0).normal(size=(len(ids), dims)).astype("f4")
    au._save_vectors(path, ids, E, [], {"id": "test"})


def write_pool(path, ids, no_photo=()):
    urls = ["" if i in no_photo else f"https://x/{i}.jpg" for i in ids]
    pd.DataFrame({"id": ids, "photo_url": urls, "created_at": "2026-01-01T00:00:00Z"}).to_parquet(
        path
    )


def test_plan_have_lists_the_pool_rows_no_file_covers(tmp_path):
    np.savez(tmp_path / "base_Aves.npz", ids=np.array([1, 2, 3]), E=np.zeros((3, 4), "f2"))
    np.savez(tmp_path / "raw-delta-1.npz", ids=np.array([4]), E=np.zeros((1, 4), "f2"))
    write_pool(tmp_path / "pool.parquet", [2, 3, 4, 5, 6, 7], no_photo={7})
    out = tmp_path / "todo.json"
    have = [str(tmp_path / "base_Aves.npz"), str(tmp_path / "raw-delta-1.npz")]
    summary = au.plan_have(tmp_path / "pool.parquet", have, out)
    assert (summary["new"], summary["no_photo"], summary["removed"]) == (2, 1, 1)
    assert json.loads(out.read_text())["ids"] == [5, 6]
    assert au.plan_have(tmp_path / "pool.parquet", have, out, max_new=1)["planned"] == 1
    # nothing covers the pool yet: every row with a photo is planned
    assert au.plan_have(tmp_path / "pool.parquet", [], out)["planned"] == 5


def test_apply_raw_writes_float16_rows_still_in_the_pool(tmp_path):
    write_vectors(tmp_path / "vec-0.npz", [10, 11, 12])
    write_vectors(tmp_path / "vec-1.npz", [13, 14])
    write_pool(tmp_path / "pool.parquet", [10, 11, 13, 14, 99])
    raw = tmp_path / "raw-delta-x.npz"
    r = au.apply_raw(
        [str(tmp_path / "vec-0.npz"), str(tmp_path / "vec-1.npz")], tmp_path / "pool.parquet", raw
    )
    assert (r["vectors"], r["added"]) == (5, 4)
    with np.load(raw) as z:
        assert z["ids"].tolist() == [10, 11, 13, 14] and z["E"].dtype == np.float16
    empty = au.apply_raw([], tmp_path / "pool.parquet", raw)
    assert empty["added"] == 0


def test_cli_plans_with_have_and_needs_a_source(tmp_path):
    np.savez(tmp_path / "base_Aves.npz", ids=np.array([1]), E=np.zeros((1, 4), "f2"))
    write_pool(tmp_path / "pool.parquet", [1, 2])
    plan = ["plan", "--pool", str(tmp_path / "pool.parquet"), "--out", str(tmp_path / "todo.json")]
    assert au.main([*plan, "--have", str(tmp_path / "base_*.npz")]) == 0
    assert json.loads((tmp_path / "todo.json").read_text())["ids"] == [2]
    assert au.main([*plan, "--have", str(tmp_path / "missing_*.npz")]) == 1
    with pytest.raises(SystemExit):
        au.main(plan)
