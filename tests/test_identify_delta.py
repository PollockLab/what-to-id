"""Daily Identify levels: new records scored against cut-offs frozen from the base table."""

import gzip
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from what_to_id import identify
from what_to_id.atlas_index_io import VERSION, read_manifest, write_manifest

from .test_levels import TEXT, TREE, _unit, identify_bundle

NONE, EASY, TAX, WEIRD, MISLABEL = 0, 1, 2, 4, 5


def rows(tops, own=0.9, other=0.1, taxon_id=4, group="Plantae", start=1000):
    """Species-ranked score rows of 'G a', one per `top`, whose look-alike is 'G b'."""
    n = len(tops)
    return pd.DataFrame(
        {
            "id": np.arange(start, start + n),
            "taxon_id": taxon_id,
            "taxon_name": "G a",
            "rank": "species",
            "iconic_taxon": group,
            "top": np.asarray(tops, dtype=np.float64),
            "own": own,
            "other": other,
            "other_name": "G b",
            "in_best": np.nan,
            "in_second": np.nan,
            "out_best": np.nan,
            "in_name": None,
        }
    )


def frozen(weird=0.5, easy=0.8, n=10, tax=0.02):
    return identify.Frozen(
        pd.Series({"Plantae": weird}),
        pd.Series({4: easy}),
        pd.Series({4: n}, dtype="int64"),
        pd.Series({"Plantae": tax}),
    )


def levels_of(s, fz, bc=100):
    return identify.identify_levels(s, pd.Series({"G b": bc}), fz)["level"].tolist()


def test_frozen_cutoffs_reproduce_the_full_run():
    pool, E, ids, taxa, T = identify_bundle()
    s = identify.identify_scores(pool, E, ids, taxa, T, TREE)
    base = identify.identify_levels(s)
    again = identify.identify_levels(s, frozen=identify.freeze_cutoffs(base, pool))
    assert (again["level"] == base["level"]).all() and (base["level"] == EASY).any()
    assert (base["level"] == WEIRD).any()


def test_weird_boundary_is_inclusive_and_unknown_groups_are_never_weird():
    assert levels_of(rows([0.4999, 0.5, 0.5001]), frozen(weird=0.5)) == [WEIRD, WEIRD, EASY]
    assert levels_of(rows([0.1], group="Aves"), frozen()) == [EASY]  # no cut for Aves: not weird


def test_easy_needs_the_species_cut_and_four_base_records():
    s = rows([0.9, 0.9], own=[0.8, 0.7999])
    assert levels_of(s, frozen(easy=0.8)) == [EASY, NONE]
    assert levels_of(rows([0.9]), frozen(n=3)) == [NONE]  # too few base records for a Clear match
    assert levels_of(rows([0.9]), frozen(n=4)) == [EASY]
    assert levels_of(rows([0.9], taxon_id=99), frozen()) == [NONE]  # species not in the base


def test_mislabel_boundary_needs_margin_below_the_cut_and_a_known_lookalike():
    close, far = dict(own=0.5, other=0.5199), dict(own=0.5, other=0.5201)
    assert levels_of(rows([0.9], **close), frozen()) == [TAX]
    assert levels_of(rows([0.9], **far), frozen()) == [MISLABEL]
    assert levels_of(rows([0.9], **far), frozen(), bc=19) == [NONE]
    assert levels_of(rows([0.9], **far), frozen(), bc=20) == [MISLABEL]


def test_close_calls_cut_is_frozen_per_group():
    close = dict(own=0.5, other=0.52)  # margin -0.02, up to float noise
    assert levels_of(rows([0.9], **close), frozen(tax=0.03)) == [TAX]
    assert levels_of(rows([0.9], **close), frozen(tax=0.01)) == [MISLABEL]
    # no cut for the group: neither Close calls nor Might be mislabelled
    assert levels_of(rows([0.9], group="Aves", **close), frozen()) == [NONE]


def test_delta_appends_new_ids_and_leaves_base_rows_alone():
    pool, E, ids, taxa, T = identify_bundle()
    s = identify.identify_scores(pool, E, ids, taxa, T, TREE)
    base = identify.identify_levels(s)
    new = pd.DataFrame(
        {"id": [5000, 5001], "taxon_id": [4, 4], "taxon_name": "G a", "rank": "species"}
    ).assign(iconic_taxon="Plantae")
    # id 100 is in the base and now has a vector of nothing: it keeps its level
    E2 = np.vstack([E, _unit([[1, 0, 0, 0], [0, 0, 0, 1]])])
    E2[0] = _unit([[0, 0, 0, 1]])[0]
    out = identify.identify_delta(
        base, pd.concat([pool, new], ignore_index=True), E2, np.append(ids, [5000, 5001]),
        taxa, T, TREE,
    )  # fmt: skip
    assert len(out) == len(base) + 2
    pd.testing.assert_frame_equal(
        out.iloc[: len(base)].reset_index(drop=True), base, check_categorical=False
    )
    assert out["level"].iloc[-2:].tolist() == [EASY, WEIRD]
    assert out["id"].is_unique


def test_no_new_records_returns_the_base():
    pool, E, ids, taxa, T = identify_bundle()
    base = identify.identify_levels(identify.identify_scores(pool, E, ids, taxa, T, TREE))
    out = identify.identify_delta(base, pool, E[:0], ids[:0], taxa, T, TREE)
    pd.testing.assert_frame_equal(out, base, check_categorical=False)
    empty = identify.identify_delta(base.iloc[:0], pool.iloc[:0], E[:0], ids[:0], taxa, T, TREE)
    assert empty.empty and list(empty.columns) == [*identify.IDENTIFY_COLUMNS, "runner_up"]


def test_cli_extends_the_live_table_and_keeps_the_new_manifest(tmp_path):
    pool, E, ids, taxa, T = identify_bundle()
    base = identify.identify_levels(identify.identify_scores(pool, E, ids, taxa, T, TREE))
    live, index, folder = tmp_path / "live", tmp_path / "index", tmp_path / "taxa"
    for d in (live, index, folder):
        d.mkdir()
    base.to_parquet(live / "identify.parquet", index=False)
    write_manifest(live, {"version": VERSION, "identify": {"name": "identify.parquet", "emb": "x"}})
    write_manifest(index, {"version": VERSION, "parts": ["delta-1"], "identify": {"stale": 1}})
    with gzip.open(folder / "taxa-abc.tsv.gz", "wt") as f:
        f.write("".join(f"{n}\t\n" for n in TEXT))
    T.astype(np.float16).tofile(folder / "taxa-abc.f16")
    (tmp_path / "taxonomy.json").write_text(
        json.dumps({"taxa": {str(k): v for k, v in TREE.items()}})
    )
    new = pd.DataFrame({"id": [5000], "taxon_id": [4], "taxon_name": "G a", "rank": "species"})
    pd.concat([pool, new.assign(iconic_taxon="Plantae")]).to_parquet(tmp_path / "pool.parquet")
    np.savez(tmp_path / "raw.npz", ids=np.array([5000]), E=_unit([[1, 0, 0, 0]]).astype("f2"))
    args = ["--live", str(live), "--index", str(index), "--pool", str(tmp_path / "pool.parquet")]
    args += ["--tree", str(tmp_path / "taxonomy.json"), "--taxa", str(folder)]
    args += ["--vectors", str(tmp_path / "raw.npz")]
    assert identify.main(args) == 0
    out = pd.read_parquet(index / "identify.parquet")
    assert len(out) == len(base) + 1 and out["level"].iloc[-1] == EASY
    m = read_manifest(index)
    assert m["parts"] == ["delta-1"]  # this run's manifest, not the live one
    assert m["identify"]["emb"] == "x" and m["identify"]["count"] == len(out)
    assert "stale" not in m["identify"] and "delta_at" in m["identify"]
    (live / "identify.parquet").unlink()  # before the first Fir run there is nothing to extend
    (index / "identify.parquet").unlink()
    assert identify.main(args) == 0 and not (index / "identify.parquet").exists()


def no_index_inputs(root, live, folder):
    """Canada's inputs: `root` gets pool.parquet, taxonomy.json and raw.npz (the vector of the one
    new record, 5000), `live` a table with `rare` and `varied` that lacks one pool record and has
    no index behind it, `folder` the taxa vectors. Returns the table."""
    pool, E, ids, taxa, T = identify_bundle()
    base = identify.identify_levels(identify.identify_scores(pool, E, ids, taxa, T, TREE))
    base = base.assign(rare=np.uint8(7), varied=np.int32(3)).iloc[1:].reset_index(drop=True)
    for d in (root, live, folder):
        d.mkdir(parents=True, exist_ok=True)
    base.to_parquet(live / "identify.parquet", index=False)
    entry = {"name": "identify.parquet", "built_at": "2026-01-01T00:00:00Z", "emb": "x"}
    write_manifest(live, {"version": VERSION, "dims": 4, "identify": entry})
    with gzip.open(folder / "taxa-abc.tsv.gz", "wt") as f:
        f.write("".join(f"{n}\t\n" for n in TEXT))
    T.astype(np.float16).tofile(folder / "taxa-abc.f16")
    (root / "taxonomy.json").write_text(json.dumps({"taxa": {str(k): v for k, v in TREE.items()}}))
    new = pd.DataFrame({"id": [5000], "taxon_id": [4], "taxon_name": "G a", "rank": "species"})
    pd.concat([pool, new.assign(iconic_taxon="Plantae")]).to_parquet(root / "pool.parquet")
    np.savez(root / "raw.npz", ids=np.array([5000]), E=_unit([[1, 0, 0, 0]]).astype("f2"))
    return base


def refreshed(out, base):
    """`out` is `base` untouched plus record 5000, unranked and rated as its taxon is in `base`; the
    record with no vector is absent."""
    assert out["id"].tolist() == [*base["id"], 5000]
    pd.testing.assert_frame_equal(out.iloc[:-1], base, check_categorical=False)
    rare = 7 if (base["taxon_id"] == 4).any() else identify.NO_RARE
    assert out[["rare", "varied"]].iloc[-1].tolist() == [rare, -1]
    assert out["rare"].dtype == np.uint8 and out["varied"].dtype == np.int32


def test_cli_without_an_index_scores_only_records_with_a_vector(tmp_path):
    live = tmp_path / "live"
    base = no_index_inputs(tmp_path, live, tmp_path / "taxa")
    args = ["--live", str(live), "--index", str(live), "--pool", str(tmp_path / "pool.parquet")]
    args += ["--tree", str(tmp_path / "taxonomy.json"), "--taxa", str(tmp_path / "taxa")]
    args += ["--vectors", str(tmp_path / "raw.npz")]
    assert identify.main(args) == 0
    refreshed(pd.read_parquet(live / "identify.parquet"), base)
    assert read_manifest(live)["identify"]["count"] == len(base) + 1


GH = """#!{python}
import fnmatch, shutil, sys
from pathlib import Path

cmd, tag, *rest = sys.argv[2:]
rel = Path({root!r}) / tag
opt = lambda flag: rest[rest.index(flag) + 1] if flag in rest else None
if cmd == "download":
    found = [p for p in rel.iterdir() if fnmatch.fnmatch(p.name, opt("-p"))]
    for p in found:
        shutil.copy(p, opt("-O") or Path(opt("-D")) / p.name)
    sys.exit(0 if found else "no assets match the file pattern")
elif cmd == "upload":
    if not (rel / Path(rest[0]).name).exists() or "--clobber" in rest:
        shutil.copy(rest[0], rel)
    else:
        sys.exit("asset under the same name already exists")
elif cmd == "view":
    print("\\n".join(p.name for p in rel.iterdir()))
elif cmd == "delete-asset":
    (rel / rest[0]).unlink()
"""


def national_job(tmp_path):
    """map.yml's canada-map job, the identify-ca release as a folder, the work folder, the live
    table, and `run(name)`: the step of that name as written, against a folder per release."""
    yaml = pytest.importorskip("yaml")
    repo = Path(__file__).parents[1]
    jobs = yaml.safe_load(repo.joinpath(".github/workflows/map.yml").read_text())["jobs"]
    job = jobs["canada-map"]
    work, rel, stubs = tmp_path / "work", tmp_path / "rel", tmp_path / "bin"
    ca, raw = rel / "identify-ca", rel / "atlas-state-ca"
    base = no_index_inputs(work / "state-ca", ca, ca)
    raw.mkdir()
    (work / "state-ca" / "raw.npz").rename(raw / "raw-delta-20260101-0000.npz")
    stubs.mkdir()
    (stubs / "gh").write_text(GH.format(python=sys.executable, root=str(rel)))
    (stubs / "python").write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    (stubs / "pip").write_text("#!/bin/sh\n")
    for stub in stubs.iterdir():
        stub.chmod(0o755)
    path = os.pathsep.join([str(repo / "src"), os.environ.get("PYTHONPATH", "")])
    env = {**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}", "PYTHONPATH": path}
    steps = {s.get("name"): s for s in job["steps"]}

    def run(name):
        return subprocess.run(
            ["bash", "-c", steps[name]["run"]], cwd=work, env=env, capture_output=True
        )

    return job, ca, work, base, run


@pytest.mark.skipif(not shutil.which("jq"), reason="the step reads the manifest with jq")
def test_the_national_refresh_step_publishes_the_table_before_its_manifest(tmp_path):
    """map.yml's step as written, against a folder per release: the new table under a new name, the
    manifest naming it, the two newest tables kept; a table that lost its records stays unpublished.
    """
    job, ca, work, base, step = national_job(tmp_path)
    assert job["permissions"] == {"contents": "write"}
    names = [s.get("name") for s in job["steps"]]
    at = names.index("Score the new national photos for Identify")
    assert at < names.index("Add the national Identify page")  # which reads the refreshed table
    assert job["steps"][at]["continue-on-error"] is True
    for old in ("identify-20260101-000000.parquet", "identify-20260102-000000.parquet"):
        (ca / old).write_text("an earlier table")
    done = step(names[at])
    assert done.returncode == 0, done.stderr.decode()
    entry = json.loads((ca / "manifest.json").read_text())["identify"]
    kept = sorted(p.name for p in ca.glob("identify*.parquet"))
    assert kept == ["identify-20260102-000000.parquet", entry["name"]]  # the newest two
    refreshed(pd.read_parquet(ca / entry["name"]), base)
    assert entry["count"] == len(base) + 1 and entry["built_at"] == "2026-01-01T00:00:00Z"
    assert entry["emb"] == "x" and entry["delta_at"] > entry["built_at"]
    before = (ca / "manifest.json").read_text()
    pd.read_parquet(work / "state-ca/pool.parquet").tail(1).to_parquet(
        work / "state-ca/pool.parquet"
    )
    done = step(names[at])
    assert done.returncode != 0 and b"1 records from" in done.stderr
    assert (ca / "manifest.json").read_text() == before
    assert sorted(p.name for p in ca.glob("identify*.parquet")) == kept


def test_vectors_with_the_wrong_width_are_refused(tmp_path):
    with pytest.raises(ValueError, match="dims"):
        pool, E, ids, taxa, T = identify_bundle()
        np.savez(tmp_path / "raw.npz", ids=ids[:1], E=np.zeros((1, 3), "f2"))
        base = identify.identify_levels(identify.identify_scores(pool, E, ids, taxa, T, TREE))
        live, index, folder = tmp_path / "live", tmp_path / "index", tmp_path / "taxa"
        for d in (live, index, folder):
            d.mkdir()
        base.to_parquet(live / "identify.parquet", index=False)
        write_manifest(live, {"version": VERSION, "identify": {"name": "identify.parquet"}})
        with gzip.open(folder / "taxa-abc.tsv.gz", "wt") as f:
            f.write("".join(f"{n}\t\n" for n in TEXT))
        T.astype(np.float16).tofile(folder / "taxa-abc.f16")
        (tmp_path / "t.json").write_text(json.dumps({"taxa": {"1": TREE[1]}}))
        pool.to_parquet(tmp_path / "pool.parquet")
        identify.main(
            ["--live", str(live), "--index", str(index), "--pool", str(tmp_path / "pool.parquet"),
             "--tree", str(tmp_path / "t.json"), "--taxa", str(folder),
             "--vectors", str(tmp_path / "raw.npz")]
        )  # fmt: skip


def table():
    """The bundle's pool, vectors and full-run levels."""
    pool, E, ids, taxa, T = identify_bundle()
    base = identify.identify_levels(identify.identify_scores(pool, E, ids, taxa, T, TREE))
    return pool, E, ids, taxa, T, base


def refresh(pool, E, ids, taxa, T, base, reconstruct=None):
    return identify.identify_delta(base, pool, E, ids, taxa, T, TREE, reconstruct=reconstruct)


def test_renamed_records_are_rescored_from_reconstructed_vectors():
    pool, E, ids, taxa, T, base = table()
    sp = pool[pool["rank"] == "species"]["id"].iloc[0]
    row = base["id"] == sp
    moved = pool.assign(taxon_id=np.where(pool["id"] == sp, 5, pool["taxon_id"]))
    vec = dict(zip(ids, E, strict=True))
    calls = []

    def reconstruct(want):
        calls.append(sorted(want))
        return np.array(want), np.array([vec[i] for i in want])

    out = refresh(moved, E[:0], ids[:0], taxa, T, base, reconstruct)
    assert calls == [[sp]]  # only the renamed row is read back
    assert out.loc[out["id"] == sp, "taxon_id"].item() == 5
    assert len(out) == len(base) and out["id"].is_unique
    rest = out["id"] != sp
    pd.testing.assert_frame_equal(
        out[rest].reset_index(drop=True), base[~row].reset_index(drop=True), check_categorical=False
    )


def test_raw_vectors_win_over_reconstruction_and_a_missing_vector_keeps_the_old_row():
    pool, E, ids, taxa, T, base = table()
    a, b = pool[pool["rank"] == "species"]["id"].iloc[:2]
    moved = pool.assign(taxon_id=np.where(pool["id"].isin([a, b]), 5, pool["taxon_id"]))
    raw = np.array([a])
    out = refresh(moved, E[np.isin(ids, raw)], raw, taxa, T, base, lambda want: (want[:0], E[:0]))
    assert out.loc[out["id"] == a, "taxon_id"].item() == 5
    assert (
        out.loc[out["id"] == b, "taxon_id"].item() == base.loc[base["id"] == b, "taxon_id"].item()
    )
    assert len(out) == len(base)


def test_records_that_left_the_pool_drop_out():
    pool, E, ids, taxa, T, base = table()
    gone = pool["id"].iloc[:3]
    out = refresh(pool[~pool["id"].isin(gone)], E[:0], ids[:0], taxa, T, base)
    assert len(out) == len(base) - 3 and not out["id"].isin(gone).any()
    unlabelled = pool.assign(taxon_id=pool["taxon_id"].mask(pool["id"].isin(gone)))
    assert refresh(unlabelled, E[:0], ids[:0], taxa, T, base).equals(out)


def test_pool_records_in_the_index_but_never_scored_get_a_row():
    pool, E, ids, taxa, T, base = table()
    hole = base["id"].iloc[5]
    vec = dict(zip(ids, E, strict=True))
    out = refresh(
        pool, E[:0], ids[:0], taxa, T, base[base["id"] != hole],
        lambda want: (np.array(want), np.array([vec[i] for i in want])),
    )  # fmt: skip
    assert hole in set(out["id"]) and len(out) == len(base)
    assert (
        out.loc[out["id"] == hole, "level"].item() == base.loc[base["id"] == hole, "level"].item()
    )


def test_untouched_pool_never_calls_reconstruct():
    pool, E, ids, taxa, T, base = table()

    def boom(want):
        raise AssertionError("nothing to rescore")

    out = refresh(pool, E[:0], ids[:0], taxa, T, base, boom)
    pd.testing.assert_frame_equal(out, base, check_categorical=False)


def test_a_base_without_runner_up_gains_the_column_for_the_why_file():
    # the live table predates runner_up: the daily step adds it, empty until a full run fills it
    pool, E, ids, taxa, T = identify_bundle()
    base = identify.identify_levels(identify.identify_scores(pool, E, ids, taxa, T, TREE))
    out = identify.identify_delta(
        base.drop(columns="runner_up"), pool, E[:0], ids[:0], taxa, T, TREE
    )
    assert "runner_up" in out and out["runner_up"].isna().all()


def test_new_rows_are_unranked_and_a_base_without_varied_stays_without():
    pool, E, ids, taxa, T = identify_bundle()
    base = identify.identify_levels(identify.identify_scores(pool, E, ids, taxa, T, TREE))
    half = pool.iloc[: len(pool) // 2]
    ranked = base[base["id"].isin(half["id"])].assign(varied=np.int32(2))
    out = identify.identify_delta(ranked, pool, E, ids, taxa, T, TREE)
    new = ~out["id"].isin(half["id"])
    assert new.any() and out["varied"].dtype == np.int32
    assert (out.loc[new, "varied"] == -1).all() and (out.loc[~new, "varied"] == 2).all()
    out = identify.identify_delta(ranked.drop(columns="varied"), pool, E, ids, taxa, T, TREE)
    assert "varied" not in out


def test_varied_rank_alternates_between_far_clusters_and_handles_the_edges():
    rng = np.random.default_rng(1)
    a, b = np.eye(8, dtype=np.float32)[0], np.eye(8, dtype=np.float32)[1]
    X = np.vstack([a + 0.01 * rng.normal(size=(20, 8)), b + 0.01 * rng.normal(size=(20, 8))])
    X = (X / np.linalg.norm(X, axis=1, keepdims=True)).astype(np.float32)
    got = identify.varied_rank(X, 4)
    assert len(set(got.tolist())) == 4 and (got[0] < 20) != (got[1] < 20)
    assert sorted(identify.varied_rank(X, 99).tolist()) == list(range(40))
    assert len(identify.varied_rank(X[:0], 5)) == 0 and len(identify.varied_rank(X, 0)) == 0
    one = identify.varied_rank(X[:1], 3)
    assert one.tolist() == [0]


def test_varied_column_ranks_per_level_and_group_and_leaves_level_0_and_the_rest_unranked():
    X = np.eye(4, dtype=np.float32)
    out = pd.DataFrame({"id": [1, 2, 3, 4, 5], "level": [1, 1, 1, 0, 1]})
    pool = pd.DataFrame({"id": [1, 2, 3, 4, 5], "iconic_taxon": ["A", "A", "B", "A", None]})
    got = identify.varied_column(out, pool, X, np.array([1, 2, 3, 4]), cap=1)
    assert got["varied"].dtype == np.int32
    assert got["varied"].tolist() == [0, -1, 0, -1, -1]  # 5 has no vector, 4 is level 0


def test_rare_column_falls_by_the_log_of_the_bc_count_and_marks_unknown_taxa():
    out = pd.DataFrame({"taxon_id": [1, 2, 3, 4, 5]})
    pool = pd.DataFrame({"taxon_id": [1, 2, 3, 4], "taxon_name": ["a", "b", "c", "d"]})
    bc = pd.Series([1, 1000, 5000, 30], index=["a", "b", "c", "x"])
    got = identify.rare_column(out, pool, bc)["rare"]
    assert got.dtype == np.uint8
    assert got.tolist() == [254, 0, 0, 255, 255]  # 4 has no count, 5 no name


def test_a_new_row_takes_the_rarity_its_taxon_has_in_the_table():
    pool, E, ids, taxa, T = identify_bundle()
    base = identify.identify_levels(identify.identify_scores(pool, E, ids, taxa, T, TREE))
    half = pool.iloc[: len(pool) // 2]
    rated = base[base["id"].isin(half["id"])].reset_index(drop=True)
    rated["rare"] = (rated["taxon_id"] % 250).astype(np.uint8)
    rows = rated.index[rated["taxon_id"] == rated["taxon_id"].value_counts().idxmax()]
    assert len(rows) >= 3
    rated.loc[rows[0], "rare"] = (
        255  # left unrated by an earlier delta, ahead of its taxon's rated rows
    )
    rated.loc[rows[-1], "rare"] = 200  # a rated row keeps its own value
    out = identify.identify_delta(rated, pool, E, ids, taxa, T, TREE)
    new = ~out["id"].isin(half["id"])
    assert new.any() and out["rare"].dtype == np.uint8
    seen = out["taxon_id"].isin(rated["taxon_id"])
    assert (new & seen).any() and (new & ~seen).any()
    want = (out["taxon_id"] % 250).where(seen, 255)
    want[out["id"] == rated.loc[rows[-1], "id"]] = 200
    assert out["rare"].tolist() == want.tolist()
