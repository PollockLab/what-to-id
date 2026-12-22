"""Building the taxon groups apart and combining them gives the one build, file for file."""

import importlib.util
import json
import os
import re
import subprocess
import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from what_to_id import shards
from what_to_id.assign import UNKNOWN_GROUP
from what_to_id.cli import main as build
from what_to_id.inat import GROUPS
from what_to_id.manifest import WHERE_TO_BLITZ_REF, sha256_file

from .conftest import make_pool

KEY = bytes.fromhex("ab" * 32)
DAY = "2026-09-28"
ARMS = "recency,gap_first,similarity,novelty"
# Groups that interleave in name order, and one with no pool records.
SHARDS = [["Aves", "Plantae"], ["Insecta"], ["Fungi"]]
HAS_LABELFIRST = importlib.util.find_spec("labelfirst") is not None


class FarthestFirst:
    """Stands in for labelfirst.CoreSet where LabelFirst is not installed."""

    def __init__(self, seed):
        self.seed = seed

    def select(self, X, labeled, k):
        picks = [int(np.random.default_rng(self.seed).integers(len(X)))]
        while len(picks) < k:
            picks.append(int(np.argmax((1 - X @ X[picks].T).min(axis=1))))
        return types.SimpleNamespace(picks=np.array(picks))


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    monkeypatch.setenv("WHAT_TO_ID_KEY", KEY.hex())
    if not HAS_LABELFIRST:
        monkeypatch.setitem(sys.modules, "labelfirst", types.SimpleNamespace(CoreSet=FarthestFirst))
    pool = make_pool(240)
    pool.to_parquet(tmp_path / "pool.parquet", index=False)
    candidates, references = tmp_path / "candidates", tmp_path / "references"
    candidates.mkdir()
    references.mkdir()
    rng = np.random.default_rng(91)
    for group, rows in pool.groupby("iconic_taxon"):
        X = rng.normal(size=(len(rows), 8)).astype("float32")
        X /= np.linalg.norm(X, axis=1, keepdims=True)
        ids = rows["id"].to_numpy()
        np.savez(candidates / f"emb_{group}.npz", ids=ids, E=X, backbone="test")
        np.savez(references / f"emb_{group}.npz", ids=ids[:8], E=X[:8], backbone="test")
    return tmp_path / "pool.parquet", candidates, references


def run_build(pool, out, served, inputs, webapp_dir):
    _, candidates, references = inputs
    args = f"build --pool {pool} --freeze {DAY} --d1 2026-11-01 --arms {ARMS} --design rotation"
    args += f" --embeddings {candidates} --reference-embeddings {references}"
    args += f" --webapp-dir {webapp_dir} --batch-size 6 --max-batches 2 --key-env WHAT_TO_ID_KEY"
    args += f" --created-at 2026-09-28T12:00:00+00:00 --served-log {served} --out {out}"
    assert build(args.split()) == 0


def build_shards(inputs, webapp_dir, tmp_path):
    """What `daily.sh build` leaves in $OUT/shard for each of SHARDS."""
    dirs = []
    for n, groups in enumerate(SHARDS):
        d = tmp_path / f"shard{n}"
        d.mkdir()
        (d / "groups").write_text(",".join(groups) + "\n")
        dirs.append(d)
        if not shards.shard_pool(inputs[0], groups, d / "pool.parquet"):
            (d / "pool.parquet").unlink()
            continue
        run_build(d / "pool.parquet", d / "out", d / "served.parquet", inputs, webapp_dir)
        (d / "out/build_record.json").rename(d / "build.json")
    return dirs


def start_state(pool_path, dirs, tmp_path):
    """The state pool every shard started from; the shards' build left its hash in their dirs."""
    state = tmp_path / "state"
    state.mkdir()
    pd.read_parquet(pool_path).to_parquet(state / "pool.parquet", index=False)
    for d in dirs:
        if (d / "build.json").exists():
            (d / "start-pool.sha256").write_text(sha256_file(state / "pool.parquet") + "\n")
    return state


def test_shards_combine_to_the_single_build(inputs, webapp_dir, tmp_path):
    single = tmp_path / "single"
    run_build(inputs[0], single, tmp_path / "served.parquet", inputs, webapp_dir)
    dirs = build_shards(inputs, webapp_dir, tmp_path)
    assert not (dirs[2] / "build.json").exists()  # the empty shard built nothing
    state = start_state(inputs[0], dirs, tmp_path)

    m = shards.combine(dirs, state, tmp_path / "site", DAY, KEY)

    # Compared as written, row order included: nothing is sorted before comparing.
    pd.testing.assert_frame_equal(
        pd.read_parquet(state / "served.parquet"), pd.read_parquet(tmp_path / "served.parquet")
    )
    assert (tmp_path / "site/study.json").read_bytes() == (single / "site/study.json").read_bytes()
    record = (state / f"days/build-{DAY}.json").read_bytes()
    assert record == (single / "build_record.json").read_bytes()
    assert (state / f"days/pool-{DAY}.parquet").read_bytes() == inputs[0].read_bytes()
    # Batches are keyed by id in the manifest, so only here the order compared is the ids'. The
    # private manifest's per-batch signals (cohesion and the like) are not rebuilt by combine.
    manifest = json.loads((single / "manifest.json").read_text())
    kept = {k: {f: b[f] for f in ("arm", "group", "ids")} for k, b in manifest["batches"].items()}
    assert m.batches == kept and m.arm_labels == manifest["arm_labels"]
    assert {b["arm"] for b in m.batches.values()} == set(ARMS.split(","))
    assert {b["group"] for b in m.batches.values()} == {"Aves", "Insecta", "Plantae"}


def test_combine_drops_the_records_each_shard_closed(inputs, webapp_dir, tmp_path):
    dirs = build_shards(inputs, webapp_dir, tmp_path)
    pool = pd.read_parquet(inputs[0])
    state = start_state(inputs[0], dirs, tmp_path)
    insecta = pool[pool["iconic_taxon"] == "Insecta"]
    insecta.iloc[1:].to_parquet(dirs[1] / "state-pool.parquet", index=False)
    shards.combine(dirs, state, tmp_path / "site", DAY, KEY)
    left = pd.read_parquet(state / "pool.parquet")
    assert set(pool["id"]) - set(left["id"]) == {insecta["id"].iloc[0]}


def test_combine_accepts_shards_from_different_machines(inputs, webapp_dir, tmp_path):
    dirs = build_shards(inputs, webapp_dir, tmp_path)
    state = start_state(inputs[0], dirs, tmp_path)
    here = json.loads((dirs[0] / "build.json").read_text())["machine"]
    other = {**here, "cpu_model": "another cpu"}
    for d, machine in ((dirs[0], here), (dirs[1], other)):
        record = json.loads((d / "build.json").read_text())
        (d / "build.json").write_text(json.dumps({**record, "machine": machine}))
    shards.combine(dirs, state, tmp_path / "site", DAY, KEY)
    record = json.loads((state / f"days/build-{DAY}.json").read_text())
    assert record["machine"] == {"shards": [here, other]}


def test_combine_accepts_shard_records_without_a_machine_block(inputs, webapp_dir, tmp_path):
    dirs = build_shards(inputs, webapp_dir, tmp_path)
    state = start_state(inputs[0], dirs, tmp_path)
    for d in dirs[:2]:
        record = json.loads((d / "build.json").read_text())
        del record["machine"]
        (d / "build.json").write_text(json.dumps(record))
    shards.combine(dirs, state, tmp_path / "site", DAY, KEY)
    assert json.loads((state / f"days/build-{DAY}.json").read_text())["machine"] is None


def test_combine_refuses_shards_that_do_not_fit(inputs, webapp_dir, tmp_path, monkeypatch):
    dirs = build_shards(inputs, webapp_dir, tmp_path)
    state = start_state(inputs[0], dirs, tmp_path)
    with pytest.raises(ValueError, match="no shard built anything"):
        shards.combine(dirs[2:], state, tmp_path / "site", DAY, KEY)
    with pytest.raises(ValueError, match="not the one"):
        shards.combine(dirs, state, tmp_path / "site", DAY, bytes(32))
    (dirs[2] / "groups").write_text("Insecta\n")
    with pytest.raises(ValueError, match="more than one shard"):
        shards.combine(dirs, state, tmp_path / "site", DAY, KEY)
    (dirs[2] / "groups").write_text("Fungi\n")
    (dirs[1] / "start-pool.sha256").write_text("0" * 64 + "\n")
    with pytest.raises(ValueError, match="shard1 was not built from the state pool"):
        shards.combine(dirs, state, tmp_path / "site", DAY, KEY)
    (dirs[1] / "start-pool.sha256").unlink()  # a shard from before the hash was recorded
    with pytest.raises(ValueError, match="shard1 was not built from the state pool"):
        shards.combine(dirs, state, tmp_path / "site", DAY, KEY)
    assert not (state / "served.parquet").exists()


def test_pool_cli_reports_an_empty_shard(inputs, tmp_path):
    cut = ["pool", "--pool", str(inputs[0]), "--out", str(tmp_path / "cut.parquet"), "--groups"]
    assert shards.main([*cut, "Fungi"]) == shards.EMPTY
    assert shards.main([*cut, "Aves,Insecta"]) == 0
    assert set(pd.read_parquet(tmp_path / "cut.parquet")["iconic_taxon"]) == {"Aves", "Insecta"}


def test_every_pool_group_is_in_exactly_one_daily_ca_shard():
    # iNaturalist's iconic taxa, and Unknown for the records with none. A group in no shard is
    # never served; one in two shards is served twice.
    known = {*GROUPS, "Animalia", "Chromista", "Protozoa", UNKNOWN_GROUP}
    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/daily-ca.yml"
    matrix = re.search(r"\n( +)groups:\n((?:\1  (?:- |#).*\n)+)", workflow.read_text())
    listed = [g for line in re.findall(r"- (\S+)", matrix.group(2)) for g in line.split(",")]
    assert sorted(listed) == sorted(known)


def test_records_with_no_group_build_as_unknown(inputs, webapp_dir, tmp_path):
    """All four lists serve the no-group records, from base and reference files named Unknown."""
    from what_to_id.assemble_bundle import assemble
    from what_to_id.base_parts import build as base_parts

    pool, candidates, references = inputs
    df = pd.read_parquet(pool)
    df = df[df["iconic_taxon"] == "Aves"].assign(iconic_taxon=None, taxon_id=pd.NA)
    df.to_parquet(pool, index=False)
    base, deltas, refs = tmp_path / "base", tmp_path / "deltas", tmp_path / "refs"
    for d in (deltas, refs):
        d.mkdir()
    with np.load(candidates / "emb_Aves.npz") as z:
        np.savez(tmp_path / "src.npz", ids=z["ids"], E=z["E"])
    assert set(base_parts(pool, [tmp_path / "src.npz"], base)["files"]) == {UNKNOWN_GROUP}
    with np.load(references / "emb_Aves.npz") as z:
        np.savez(refs / "emb_Unknown_bioclip25.npz", ids=z["ids"], E=z["E"], backbone="bioclip25")
    cut = tmp_path / "cut.parquet"
    assert shards.shard_pool(pool, ["Animalia", UNKNOWN_GROUP], cut) == len(df)
    bundle = tmp_path / "work" / "bundle"
    assemble(cut, base, deltas, str(refs / "emb_{group}_bioclip25.npz"), bundle)
    out = tmp_path / "out"
    args = f"build --pool {bundle / 'pool.parquet'} --freeze {DAY} --d1 2026-11-01 --arms {ARMS}"
    args += f" --design rotation --embedding-bundle {bundle} --webapp-dir {webapp_dir}"
    args += " --batch-size 6 --max-batches 2 --key-env WHAT_TO_ID_KEY"
    args += " --created-at 2026-09-28T12:00:00+00:00"
    args += f" --served-log {tmp_path / 'served.parquet'} --out {out}"
    assert build(args.split()) == 0
    batches = json.loads((out / "manifest.json").read_text())["batches"].values()
    assert {b["arm"] for b in batches} == set(ARMS.split(","))
    assert {b["group"] for b in batches} == {UNKNOWN_GROUP}


def daily(command, tmp_path, webapp_dir, name, **env):
    binaries = tmp_path / "bin"
    if not binaries.exists():
        binaries.mkdir()
        git = binaries / "git"
        git.write_text('#!/bin/sh\nprintf "%s\\n" ' + WHERE_TO_BLITZ_REF.split("@")[1] + "\n")
        git.chmod(0o755)
        (webapp_dir / "provenance.json").write_text(json.dumps({"manifest_hash": "synthetic"}))
    env = {
        **os.environ,
        "PATH": str(binaries) + os.pathsep + os.environ["PATH"],
        "PYTHON": sys.executable,
        "STATE_DIR": str(tmp_path / name / "state"),
        "OUT_DIR": str(tmp_path / name / "out"),
        "TODAY": DAY,
        "BLITZ_D1": "2026-11-01",
        "OFFLINE": "1",
        "WTB_DIR": str(webapp_dir),
        "WHAT_TO_ID_KEY": KEY.hex(),
        "MAX_BATCHES": "2",
        **env,
    }
    run = subprocess.run(
        ["bash", "scripts/daily.sh", command],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        text=True,
        capture_output=True,
        timeout=120,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    assert KEY.hex() not in run.stdout + run.stderr
    return run.stdout


def test_daily_shards_and_combine_match_the_single_daily_build(inputs, webapp_dir, tmp_path):
    from what_to_id.artifacts import pack_bundle

    pool_path, candidates, references = inputs
    # The subprocess cannot use the stand-in, so the similarity list needs the real library.
    arms = ARMS if HAS_LABELFIRST else "recency,gap_first,novelty"

    def run(name, groups):
        state = tmp_path / name / "state"
        state.mkdir(parents=True)
        pd.read_parquet(pool_path).to_parquet(state / "pool.parquet", index=False)
        env = {"ARMS": arms, "EMBEDDING_BUNDLE": str(tmp_path / name / "bundle")}
        cut = tmp_path / name / "cut.parquet"
        if groups is None:
            cut = pool_path
        elif shards.shard_pool(pool_path, groups, cut):
            env["SHARD_GROUPS"] = ",".join(groups)
        else:
            out = daily(
                "build", tmp_path, webapp_dir, name, SHARD_GROUPS=",".join(groups), ARMS=arms
            )
            assert "nothing to build for this shard" in out
            return state
        pack_bundle(cut, str(candidates), str(references), env["EMBEDDING_BUNDLE"])
        daily("build", tmp_path, webapp_dir, name, **env)
        return state

    single = run("single", None)
    for n, groups in enumerate(SHARDS):
        run(f"shard{n}", groups)
    state = tmp_path / "combined/state"
    state.mkdir(parents=True)
    pd.read_parquet(pool_path).to_parquet(state / "pool.parquet", index=False)
    dirs = " ".join(str(tmp_path / f"shard{n}/out/shard") for n in range(len(SHARDS)))
    daily("combine", tmp_path, webapp_dir, "combined", SHARD_DIRS=dirs)

    pd.testing.assert_frame_equal(
        pd.read_parquet(state / "served.parquet"), pd.read_parquet(single / "served.parquet")
    )
    for name in (f"days/pool-{DAY}.parquet", "pool.parquet"):
        assert (state / name).read_bytes() == (single / name).read_bytes()
    # Each build stamps its own clock time, the one thing the two runs do not share.
    records = [json.loads((s / f"days/build-{DAY}.json").read_text()) for s in (state, single)]
    assert records[0].pop("created_at") >= records[1].pop("created_at")
    assert records[0] == records[1]
    studies = [
        json.loads((tmp_path / n / "out/final/site/study.json").read_text())
        for n in ("combined", "single")
    ]
    assert all(studies[0][k] == studies[1][k] for k in ("day", "names", "lists"))


def test_four_lists_build_from_an_assembled_base(inputs, webapp_dir, tmp_path):
    """The Canada cutover: a float16 base and references, assembled, built with all four lists."""
    from what_to_id.assemble_bundle import assemble

    pool, candidates, references = inputs
    base, deltas, refs = tmp_path / "base", tmp_path / "deltas", tmp_path / "refs"
    for d in (base, deltas, refs):
        d.mkdir()
    (base / "base_manifest.json").write_text('{"files": {}}')
    for group in ("Aves", "Insecta"):
        with np.load(candidates / f"emb_{group}.npz") as z:
            np.savez(base / f"base_{group}.npz", ids=z["ids"], E=z["E"].astype("float16"))
        with np.load(references / f"emb_{group}.npz") as z:
            np.savez(
                refs / f"emb_{group}_bioclip25.npz", ids=z["ids"], E=z["E"], backbone="bioclip25"
            )
    cut = tmp_path / "cut.parquet"
    assert shards.shard_pool(pool, ["Aves", "Insecta"], cut)
    bundle = tmp_path / "work" / "bundle"
    assemble(cut, base, deltas, str(refs / "emb_{group}_bioclip25.npz"), bundle)
    out = tmp_path / "out"
    args = f"build --pool {bundle / 'pool.parquet'} --freeze {DAY} --d1 2026-11-01 --arms {ARMS}"
    args += f" --design rotation --embedding-bundle {bundle} --webapp-dir {webapp_dir}"
    args += " --batch-size 6 --max-batches 2 --key-env WHAT_TO_ID_KEY"
    args += " --created-at 2026-09-28T12:00:00+00:00"
    args += f" --served-log {tmp_path / 'served.parquet'} --out {out}"
    assert build(args.split()) == 0
    manifest = json.loads((out / "manifest.json").read_text())
    assert {b["arm"] for b in manifest["batches"].values()} == set(ARMS.split(","))
