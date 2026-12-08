"""Tests for the daily reference-index update: rows append, plan (iNat scan), apply, compact."""

from __future__ import annotations

import json
import uuid

import numpy as np
import pandas as pd
import pytest

from what_to_id import atlas_index as ai
from what_to_id import atlas_reference as ref
from what_to_id import atlas_update as au
from what_to_id import reference_update as ru
from what_to_id.atlas_index_io import read_manifest

from .atlas_index_fixture import FIXTURE_DIMS, clustered_unit

faiss = pytest.importorskip("faiss")

D = FIXTURE_DIMS
N = 300
MODEL = {"id": "fixture", "revision": "0"}
NOW = pd.Timestamp("2026-12-10T00:00:00Z")


def uid(i: int) -> str:
    return str(uuid.UUID(int=i + 1))


@pytest.fixture(scope="module")
def base_index(tmp_path_factory):
    out = tmp_path_factory.mktemp("ref-base")
    E = clustered_unit(N, D, 8, seed=3)
    ai.build(E, np.arange(N), out, nlist=16, m=64, train_size=N, opq_iter=2, model=MODEL)
    taxa = [10] * 200 + [20] * 100
    ref.write_rows(
        out, [uid(i) for i in range(N)], taxa, ["Ten" if t == 10 else "Twenty" for t in taxa]
    )
    manifest = read_manifest(out)
    manifest["update"] = {"updated_at": "2026-12-01T00:00:00Z"}
    (out / "manifest.json").write_text(json.dumps(manifest))
    return out


@pytest.fixture
def index(tmp_path, base_index):
    import shutil

    dest = tmp_path / "index"
    shutil.copytree(base_index, dest)
    return dest


def taxa_of(index) -> dict:
    return ref.load_rows(index)[1]


# ---- append_rows ------------------------------------------------------------------------
def test_append_rows_new_taxon_existing_taxon_and_id_continuity(index):
    before = read_manifest(index)["rows"]
    entry = ref.append_rows(
        index,
        [uid(1000), uid(1001), uid(1002)],
        [10, 30, 30],
        ["Ten", "Thirty", "Thirty"],
        [7, 8, 9],
    )
    rec, taxa = ref.load_rows(index)
    assert len(rec) == N + 3 and entry["count"] == N + 3
    assert [uuid.UUID(bytes=bytes(u)).int - 1 for u in rec["uuid"][N:]] == [1000, 1001, 1002]
    assert rec["observer"][N:].tolist() == [7, 8, 9] and rec["taxon"][N:].tolist() == [10, 30, 30]
    assert taxa == {10: ["Ten", 201], 20: ["Twenty", 100], 30: ["Thirty", 2]}
    assert (index / entry["name"]).exists() and (index / entry["taxa"]).exists()
    assert not (index / before["name"]).exists() and not (index / before["taxa"]).exists()
    assert read_manifest(index)["rows"] == entry


def test_append_rows_empty_batch_changes_nothing(index):
    manifest_before = (index / "manifest.json").read_bytes()
    files = sorted(p.name for p in index.iterdir())
    assert ref.append_rows(index, [], [], []) == read_manifest(index)["rows"]
    assert (index / "manifest.json").read_bytes() == manifest_before
    assert sorted(p.name for p in index.iterdir()) == files


def test_append_rows_refuses_overwrite_pads_gap_and_validates(index):
    with pytest.raises(ValueError, match="overwrite"):
        ref.append_rows(index, [uid(1000)], [10], ["Ten"], start=N - 1)
    with pytest.raises(ValueError, match="one taxon id and name"):
        ref.append_rows(index, [uid(1000)], [10, 11], ["Ten"])
    with pytest.raises(ValueError, match="uint32"):
        ref.append_rows(index, [uid(1000)], [2**32], ["Big"])
    ref.append_rows(index, [uid(1000)], [10], ["Ten"], start=N + 2)
    rec, taxa = ref.load_rows(index)
    assert len(rec) == N + 3 and bytes(rec["uuid"][N]) == bytes(16)  # padded rows are zero records
    assert taxa[10][1] == 201  # padding is not counted


def test_append_rows_renames_taxon_and_needs_rows_key(index, tmp_path):
    ref.append_rows(index, [uid(1000)], [20], ["Twenty renamed"])
    assert taxa_of(index)[20] == ["Twenty renamed", 101]
    m = read_manifest(index)
    del m["rows"]
    (index / "manifest.json").write_text(json.dumps(m))
    with pytest.raises(ValueError, match="no rows key"):
        ref.append_rows(index, [uid(1)], [1], ["x"])


def test_next_row_id_is_max_plus_one_not_count(index):
    assert ref.next_row_id(index) == N
    # a compact that dropped rows leaves holes: count 150, max id 299
    ai.compact(index, keep_ids=np.arange(0, N, 2), name="base-holes")
    assert read_manifest(index)["count"] == N // 2
    assert ref.next_row_id(index) == N


# ---- plan -------------------------------------------------------------------------------
def obs(i, updated, *, taxon=10, license_code="cc-by", uuid_=None, photos=True):
    return {
        "id": 5000 + i,
        "uuid": uuid_ or uid(2000 + i),
        "updated_at": updated,
        "taxon": {"id": taxon, "name": f"Taxon {taxon}"},
        "user": {"id": 40 + i},
        "photos": [{"url": f"https://x/{i}/square.jpg", "license_code": license_code}]
        if photos
        else [],
    }


def fake_fetch(results, calls=None):
    """Serve ``results`` (already ordered) in pages of ru.inat.PER_PAGE honouring updated_since."""

    def fetch(params):
        if calls is not None:
            calls.append(params)
        since = ru._utc(params["updated_since"])
        rows = [o for o in results if ru._utc(o["updated_at"]) >= since]
        n = ru.inat.PER_PAGE
        return rows[(params["page"] - 1) * n : params["page"] * n]

    return fetch


def test_plan_skips_known_unlicensed_and_duplicates_and_orders_by_update(index, tmp_path):
    results = [
        obs(1, "2026-12-01T09:00:00-08:00"),  # 17:00Z
        obs(2, "2026-12-02T00:00:00Z", license_code=None),
        obs(3, "2026-12-02T01:00:00Z", uuid_=uid(5)),  # already in the rows
        obs(4, "2026-12-02T02:00:00Z", photos=False),
        obs(5, "2026-12-02T03:00:00Z", uuid_=uid(2001)),  # same uuid as obs 1 seen again
        obs(6, "2026-12-03T00:00:00Z", taxon=20),
    ]
    out = tmp_path / "todo.json"
    calls = []
    s = ru.plan(index, out, fetch=fake_fetch(results, calls), now=NOW)
    todo = json.loads(out.read_text())
    assert todo["ids"] == [5001, 5006]  # obs 5 repeats obs 1's uuid
    assert todo["urls"][0] == "https://x/1/medium.jpg"
    assert (s["scanned"], s["planned"], s["capped"], s["next_id"]) == (6, 2, False, N)
    assert s["scan_end"] == "2026-12-03T00:00:00Z" and s["since"] == "2026-12-01T00:00:00Z"
    assert todo["items"][0]["updated_at"] == "2026-12-01T17:00:00Z"  # normalised to UTC
    assert calls[0]["updated_since"] == "2026-11-30T23:00:00Z"  # cursor minus the overlap
    assert calls[0]["place_id"] == 7085 and calls[0]["quality_grade"] == "research"


def test_plan_cap_stops_at_the_last_planned_observation(index, tmp_path):
    results = [obs(i, f"2026-12-02T0{i}:00:00Z") for i in range(5)]
    s = ru.plan(index, tmp_path / "t.json", max_new=2, fetch=fake_fetch(results), now=NOW)
    assert (s["planned"], s["capped"], s["scan_end"]) == (2, True, "2026-12-02T01:00:00Z")
    with pytest.raises(ValueError, match="positive"):
        ru.plan(index, tmp_path / "t.json", max_new=0, fetch=fake_fetch(results))


def test_plan_empty_result_keeps_the_cursor_and_first_run_needs_since(index, tmp_path):
    s = ru.plan(index, tmp_path / "t.json", fetch=fake_fetch([]), now=NOW)
    assert (s["planned"], s["scan_end"]) == (0, "2026-12-01T00:00:00Z")
    assert json.loads((tmp_path / "t.json").read_text())["ids"] == []
    m = read_manifest(index)
    del m["update"]
    (index / "manifest.json").write_text(json.dumps(m))
    with pytest.raises(ValueError, match="--since"):
        ru.plan(index, tmp_path / "t.json", fetch=fake_fetch([]))
    s = ru.plan(index, tmp_path / "t.json", since="2026-12-05", fetch=fake_fetch([]), now=NOW)
    assert s["since"] == "2026-12-05T00:00:00Z"


def test_plan_restarts_the_query_past_the_ten_thousand_window(index, tmp_path, monkeypatch):
    monkeypatch.setattr(ru, "WINDOW_PAGES", 2)
    monkeypatch.setattr(ru.inat, "PER_PAGE", 2)
    results = [obs(i, f"2026-12-02T0{i}:00:00Z") for i in range(7)]
    calls = []
    s = ru.plan(index, tmp_path / "t.json", fetch=fake_fetch(results, calls), now=NOW)
    assert s["planned"] == 7  # the overlap at each restart is dropped by the uuid check
    assert any(c["updated_since"] == "2026-12-02T03:00:00Z" for c in calls)
    same = [obs(i, "2026-12-02T00:00:00Z") for i in range(4)]
    with pytest.raises(ValueError, match="share one updated_at"):
        ru.plan(index, tmp_path / "t.json", since="2026-12-02", fetch=fake_fetch(same))


# ---- apply ------------------------------------------------------------------------------
def make_todo(index, tmp_path, n=6):
    results = [obs(i, f"2026-12-02T0{i}:00:00Z", taxon=10 if i % 2 else 30) for i in range(n)]
    ru.plan(index, tmp_path / "todo.json", fetch=fake_fetch(results), now=NOW)
    return tmp_path / "todo.json", results


def save(tmp_path, name, ids, failed=(), info=None):
    path = tmp_path / name
    E = clustered_unit(max(len(ids), 1), D, 8, seed=11)[: len(ids)]
    au._save_vectors(path, ids, E, list(failed), info or MODEL)
    return str(path)


def test_apply_appends_with_continuous_ids_and_moves_the_cursor(index, tmp_path):
    todo, _ = make_todo(index, tmp_path)
    ids = json.loads(todo.read_text())["ids"]
    vec = save(tmp_path, "v.npz", ids[:4][::-1], failed=ids[4:])  # arrival order does not matter
    r = ru.apply(index, todo, [vec], "delta-20261210-0300", now=NOW.to_pydatetime())
    assert (r["added"], r["failed"], r["unfinished"], r["first_id"]) == (4, 2, 0, N)
    assert r["cursor"] == "2026-12-02T05:00:00Z"
    m = read_manifest(index)
    assert m["count"] == N + 4 and m["parts"][-1]["name"] == "delta-20261210-0300"
    assert m["update"]["updated_at"] == r["cursor"] and m["rows"]["count"] == N + 4
    assert sorted(ai._existing_ids(index, m).tolist())[-4:] == [N, N + 1, N + 2, N + 3]
    rec, taxa = ref.load_rows(index)
    # row N holds the first planned observation, whatever the order the vectors came in
    assert bytes(rec["uuid"][N]) == uuid.UUID(uid(2000)).bytes and rec["observer"][N] == 40
    assert taxa[30] == ["Taxon 30", 2] and taxa[10] == ["Taxon 10", 202]
    found, _ = ai.search(index, clustered_unit(1, D, 8, seed=11), 1)
    assert found.shape == (1, 1)


def test_apply_is_idempotent(index, tmp_path):
    todo, _ = make_todo(index, tmp_path)
    ids = json.loads(todo.read_text())["ids"]
    vec = save(tmp_path, "v.npz", ids)
    ru.apply(index, todo, [vec], "delta-a")
    manifest = (index / "manifest.json").read_bytes()
    r = ru.apply(index, todo, [vec], "delta-b")  # a rerun adds nothing, and no part
    assert r["added"] == 0 and read_manifest(index)["count"] == N + 6
    assert [p["name"] for p in read_manifest(index)["parts"]] == [
        p["name"] for p in json.loads(manifest)["parts"]
    ]


def test_apply_unfinished_run_stops_the_cursor_at_the_first_gap(index, tmp_path):
    todo, results = make_todo(index, tmp_path)
    ids = json.loads(todo.read_text())["ids"]
    vec = save(tmp_path, "v.npz", [ids[0], ids[1], ids[3]])  # ids[2] was not reached
    r = ru.apply(index, todo, [vec], "delta-a")
    assert r["added"] == 3 and r["unfinished"] == 4  # past the cursor, one of them already added
    assert r["cursor"] == results[1]["updated_at"]  # the last observation of the done prefix
    # tomorrow: the gap is planned again, the three already added are skipped by uuid
    again = ru.plan(index, tmp_path / "t2.json", fetch=fake_fetch(results), now=NOW)
    assert json.loads((tmp_path / "t2.json").read_text())["ids"] == [ids[2], ids[4], ids[5]]
    assert again["planned"] == 3


def test_apply_nothing_encoded_keeps_the_cursor_and_empty_plan_advances_nothing(index, tmp_path):
    todo, _ = make_todo(index, tmp_path)
    r = ru.apply(index, todo, [], "delta-a")
    assert (r["added"], r["cursor"], read_manifest(index)["count"]) == (
        0,
        "2026-12-01T00:00:00Z",
        N,
    )
    empty = tmp_path / "empty.json"
    ru.plan(index, empty, fetch=fake_fetch([]), now=NOW)
    assert ru.apply(index, empty, [], "delta-b")["cursor"] == "2026-12-01T00:00:00Z"


def test_apply_rejects_model_dims_and_strays(index, tmp_path):
    todo, _ = make_todo(index, tmp_path)
    ids = json.loads(todo.read_text())["ids"]
    with pytest.raises(ValueError, match="model mismatch"):
        ru.apply(
            index, todo, [save(tmp_path, "m.npz", ids, info={"id": "x", "revision": "0"})], "d"
        )
    with pytest.raises(ValueError, match="does not list"):
        ru.apply(index, todo, [save(tmp_path, "s.npz", [*ids, 999])], "d")
    assert read_manifest(index)["count"] == N  # nothing was written


def test_compact_folds_parts_under_a_new_name_and_keeps_rows_and_cursor(index, tmp_path):
    todo, _ = make_todo(index, tmp_path)
    ru.apply(index, todo, [save(tmp_path, "v.npz", json.loads(todo.read_text())["ids"])], "delta-a")
    before = read_manifest(index)
    r = ru.compact(index, now=NOW.to_pydatetime())
    after = read_manifest(index)
    assert r["parts"] == ["base-20261210-0000"] and after["count"] == before["count"]
    assert after["rows"] == before["rows"] and after["update"] == before["update"]
