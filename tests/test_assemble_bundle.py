"""The daily bundle is assembled from a float16 base and the atlas deltas, latest vector winning."""

import json

import numpy as np
import pandas as pd
import pytest

from what_to_id.arms import load_embeddings
from what_to_id.artifacts import load_bundle
from what_to_id.assemble_bundle import assemble, main

from .conftest import make_pool

DIM = 8


def vec(seed: int, scale: float = 3.0) -> np.ndarray:
    return (np.random.default_rng(seed).normal(size=DIM) * scale).astype(np.float16)


def unit(v: np.ndarray) -> np.ndarray:
    v = v.astype(np.float32)
    return v / np.linalg.norm(v)


def save(path, ids, seeds) -> None:
    np.savez(path, ids=np.asarray(ids, dtype=np.int64), E=np.stack([vec(s) for s in seeds]))


@pytest.fixture
def inputs(tmp_path):
    pool = make_pool(60, groups=["Aves", "Insecta"])
    pool_path = tmp_path / "pool.parquet"
    pool.to_parquet(pool_path, index=False)
    aves = sorted(pool.loc[pool["iconic_taxon"] == "Aves", "id"])
    insecta = sorted(pool.loc[pool["iconic_taxon"] == "Insecta", "id"])
    base, deltas, ref = tmp_path / "base", tmp_path / "deltas", tmp_path / "ref"
    for d in (base, deltas, ref):
        d.mkdir()
    (base / "base_manifest.json").write_text('{"files": {}}')
    # Base holds every Aves id but the last three (one of them also lands in the deltas), and
    # every Insecta id; the very last Aves id is in no source.
    save(base / "base_Aves.npz", aves[:-3], [i for i in aves[:-3]])
    save(base / "base_Insecta.npz", insecta, [i for i in insecta])
    overlap, twice, delta_only, missing = aves[0], aves[-3], aves[-2], aves[-1]
    # Seeds 10_000+ mark delta vectors, so a wrong winner is a different vector.
    save(deltas / "raw-delta-20261001.npz", [overlap, twice, delta_only], [10_001, 10_002, 10_003])
    save(deltas / "raw-delta-20261002-0900.npz", [twice, 5], [10_004, 10_005])
    for group in ("Aves", "Insecta"):
        np.savez(
            ref / f"emb_{group}_bioclip25.npz",
            ids=np.arange(3),
            E=np.eye(DIM, dtype=np.float32)[:3],
            backbone="bioclip25",
        )
    return {
        "pool": pool_path,
        "base": base,
        "deltas": deltas,
        "reference": str(ref / "emb_{group}_bioclip25.npz"),
        "out": tmp_path / "work" / "bundle",
        "ids": {
            "overlap": overlap,
            "twice": twice,
            "delta_only": delta_only,
            "missing": missing,
            "aves": aves,
        },
    }


def run(inputs, **kwargs):
    return assemble(
        inputs["pool"],
        inputs["base"],
        inputs["deltas"],
        inputs["reference"],
        inputs["out"],
        **kwargs,
    )


def test_assembles_latest_vector_as_float32_unit_rows(inputs):
    ids = inputs["ids"]
    counts = run(inputs, max_uncovered_share=0.5)
    assert counts == {"Aves": 1, "Insecta": 0}
    candidates, _ = load_bundle(inputs["out"])
    got_ids, E, backbone = load_embeddings(candidates["Aves"])
    assert E.dtype == np.float32 and backbone == "bioclip25"
    row = dict(zip(got_ids.tolist(), E, strict=True))
    assert np.allclose(row[ids["overlap"]], unit(vec(10_001)), atol=1e-6)  # delta beats base
    assert np.allclose(row[ids["twice"]], unit(vec(10_004)), atol=1e-6)  # later delta wins
    assert np.allclose(row[ids["delta_only"]], unit(vec(10_003)), atol=1e-6)
    other = ids["aves"][1]
    assert np.allclose(row[other], unit(vec(other)), atol=1e-6)  # untouched base row
    assert ids["missing"] not in row


def test_uncovered_ids_are_reported_and_left_out_of_the_pool(inputs):
    import pandas as pd

    run(inputs, max_uncovered_share=0.5)
    report = json.loads((inputs["out"].parent / "uncovered.json").read_text())
    assert report == {
        "schema_version": 1,
        "ids": [inputs["ids"]["missing"]],
        "by_group": {"Aves": 1},
    }
    served = pd.read_parquet(inputs["out"] / "pool.parquet")
    assert inputs["ids"]["missing"] not in set(served["id"])
    assert len(served) == len(pd.read_parquet(inputs["pool"])) - 1
    preparation = json.loads((inputs["out"] / "preparation.json").read_text())
    assert set(preparation["deltas"]) == {"raw-delta-20261001.npz", "raw-delta-20261002-0900.npz"}
    assert len(preparation["base_manifest_sha256"]) == 64


def test_too_many_uncovered_fails_naming_the_group(inputs):
    with pytest.raises(SystemExit, match=r"Aves has 1 of \d+ .*atlas is behind"):
        run(inputs, grace_hours=0)
    assert not inputs["out"].exists()
    assert (inputs["out"].parent / "uncovered.json").exists()


def test_records_newer_than_the_atlas_can_have_seen_do_not_fail_the_build(inputs):
    pool = pd.read_parquet(inputs["pool"])
    newest = pd.to_datetime(pool["created_at"], utc=True).max()
    pool.loc[pool["id"] == inputs["ids"]["missing"], "created_at"] = newest.isoformat()
    pool.to_parquet(inputs["pool"], index=False)
    assert run(inputs)["Aves"] == 1  # still left out of today's pool, enters a later day


def test_records_that_left_the_map_pool_do_not_fail_the_build(inputs, tmp_path):
    pool = pd.read_parquet(inputs["pool"])
    open_pool = tmp_path / "map-pool.parquet"
    pool[pool["id"] != inputs["ids"]["missing"]].to_parquet(open_pool, index=False)
    assert run(inputs, grace_hours=0, open_pool=open_pool)["Aves"] == 1
    with pytest.raises(SystemExit, match="atlas is behind"):  # still Needs ID: counts
        run(inputs, grace_hours=0, open_pool=inputs["pool"])


def test_records_newer_than_a_stale_map_pool_still_fail_the_build(inputs, tmp_path):
    pool = pd.read_parquet(inputs["pool"])
    stale = pool[pool["id"] != inputs["ids"]["missing"]].assign(created_at="2000-01-01T00:00:00Z")
    stale.to_parquet(tmp_path / "stale-map-pool.parquet", index=False)
    with pytest.raises(SystemExit, match="atlas is behind"):
        run(inputs, grace_hours=0, open_pool=tmp_path / "stale-map-pool.parquet")


def test_zero_vector_is_rejected(inputs):
    np.savez(
        inputs["deltas"] / "raw-delta-20261003.npz",
        ids=np.array([inputs["ids"]["overlap"]]),
        E=np.zeros((1, DIM), dtype=np.float16),
    )
    with pytest.raises(ValueError, match="finite and nonzero"):
        run(inputs, max_uncovered_share=0.5)


def test_cli_exits_nonzero_on_failure(inputs, capsys):
    argv = [
        "--pool",
        str(inputs["pool"]),
        "--base",
        str(inputs["base"]),
        "--deltas",
        str(inputs["deltas"]),
        "--reference-embeddings",
        inputs["reference"],
        "--out",
        str(inputs["out"]),
    ]
    with pytest.raises(SystemExit) as exc:
        main([*argv, "--grace-hours", "0"])
    assert exc.value.code != 0
    assert main([*argv, "--max-uncovered-share", "0.5"]) == 0


def test_base_split_in_parts_assembles_like_the_single_file(inputs, tmp_path):
    run(inputs, max_uncovered_share=0.5)
    whole = load_embeddings(load_bundle(inputs["out"])[0]["Aves"])
    with np.load(inputs["base"] / "base_Aves.npz") as z:
        ids, E = z["ids"], z["E"]
    (inputs["base"] / "base_Aves.npz").unlink()
    for n, part in enumerate((slice(0, 5), slice(5, None))):
        np.savez(inputs["base"] / f"base_Aves.{n}.npz", ids=ids[part], E=E[part])
    inputs["out"] = tmp_path / "parts" / "bundle"
    run(inputs, max_uncovered_share=0.5)
    parts = load_embeddings(load_bundle(inputs["out"])[0]["Aves"])
    assert np.array_equal(parts[0], whole[0]) and np.array_equal(parts[1], whole[1])


def fetch_embeddings(inputs, tmp_path, **extra):
    import os
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    if extra.pop("last_delta", True):
        save(inputs["deltas"] / "raw-delta-20261003.npz", [inputs["ids"]["missing"]], [10_006])
    state = tmp_path / "state"
    state.mkdir()
    shutil.copyfile(inputs["pool"], state / "pool.parquet")
    binaries = tmp_path / "bin"
    binaries.mkdir()
    gh = binaries / "gh"
    gh.write_text(
        f"#!{sys.executable}\n"
        "import fnmatch, os, shutil, sys\nfrom pathlib import Path\n"
        "tag = sys.argv[3]\n"
        "if tag in os.environ.get('TEST_FAIL_TAGS', '').split():\n"
        "    sys.exit('error connecting to api.github.com')\n"
        "if tag in os.environ.get('TEST_MISSING_TAGS', '').split():\n"
        "    sys.exit('release not found')\n"
        "if sys.argv[2] == 'view':  # the asset names, as gh --json assets --jq prints them\n"
        "    for d in os.environ['TEST_ASSET_DIRS'].split(os.pathsep):\n"
        "        print(*(f.name for f in Path(d).iterdir()), sep='\\n')\n"
        "    sys.exit(0)\n"
        "assert sys.argv[1:3] == ['release', 'download']\n"
        "destination = Path(sys.argv[sys.argv.index('-D') + 1])\n"
        "patterns = [v for flag, v in zip(sys.argv, sys.argv[1:]) if flag == '-p']\n"
        "print(sys.argv[3], *patterns, file=open(os.environ['TEST_GH_LOG'], 'a'))\n"
        "found = False\n"
        "for directory in os.environ['TEST_ASSET_DIRS'].split(os.pathsep):\n"
        "    for source in Path(directory).iterdir():\n"
        "        if any(fnmatch.fnmatch(source.name, p) for p in patterns):\n"
        "            shutil.copyfile(source, destination / source.name)\n"
        "            found = True\n"
        "sys.exit(0 if found else 1)  # like gh: no matching asset is an error\n"
    )
    gh.chmod(0o755)
    bundle = tmp_path / "bundle"
    env = {
        **os.environ,
        "PATH": str(binaries) + os.pathsep + os.environ["PATH"],
        "PYTHON": sys.executable,
        "OFFLINE": "1",
        "STATE_DIR": str(state),
        "EMBEDDING_RELEASE": "test-release",
        "EMBEDDING_BUNDLE": str(bundle),
        "TEST_GH_LOG": str(tmp_path / "gh.log"),
        "TEST_ASSET_DIRS": os.pathsep.join(
            str(d)
            for d in (
                inputs["base"],
                inputs["deltas"],
                Path(inputs["reference"]).parent,
                inputs["pool"].parent,  # the map pool
            )
        ),
        **extra,
    }
    env.pop("REFERENCE_EMBEDDINGS", None)
    result = subprocess.run(
        ["bash", "scripts/daily.sh", "fetch-embeddings"],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    log = tmp_path / "gh.log"
    return bundle, log.read_text() if log.exists() else "", result.stdout


def test_daily_fetch_embeddings_assembles_from_release_assets(inputs, tmp_path):
    bundle, log, _ = fetch_embeddings(inputs, tmp_path)
    assert "atlas-state raw-delta-*.npz\nmap-state pool.parquet\n" in log
    candidates, _ = load_bundle(bundle)
    assert set(candidates) == {"Aves", "Insecta"}


def test_daily_fetch_embeddings_for_a_shard_takes_only_its_groups(inputs, tmp_path):
    bundle, log, _ = fetch_embeddings(
        inputs, tmp_path, SHARD_GROUPS="Aves", ATLAS_TAG="ca-atlas", MAP_TAG="ca-map"
    )
    assert "test-release base_manifest.json base_Aves.*\n" in log and "Insecta" not in log
    assert "ca-atlas raw-delta-*.npz\nca-map pool.parquet\n" in log
    candidates, _ = load_bundle(bundle)
    assert set(candidates) == {"Aves"}
    assert set(pd.read_parquet(bundle / "pool.parquet")["iconic_taxon"]) == {"Aves"}


def test_daily_fetch_embeddings_for_an_empty_shard_assembles_nothing(inputs, tmp_path):
    bundle, log, out = fetch_embeddings(inputs, tmp_path, SHARD_GROUPS="Fungi")
    assert "nothing to build for this shard" in out and not log and not bundle.exists()


def test_daily_fetch_embeddings_before_the_first_delta_uses_the_base_alone(inputs, tmp_path):
    save(inputs["base"] / "base_Aves.npz", inputs["ids"]["aves"], inputs["ids"]["aves"])
    for delta in inputs["deltas"].glob("raw-delta-*.npz"):
        delta.unlink()
    bundle, _, out = fetch_embeddings(
        inputs,
        tmp_path,
        last_delta=False,
        SHARD_GROUPS="Aves",
        ATLAS_TAG="atlas-state-ca",
        MAP_TAG="pool-state-ca",
        TEST_MISSING_TAGS="atlas-state-ca",
    )
    assert "no raw deltas on atlas-state-ca" in out
    assert set(load_bundle(bundle)[0]) == {"Aves"}


def test_daily_fetch_embeddings_before_the_first_delta_fails_if_the_base_leaves_gaps(
    inputs, tmp_path
):
    for delta in inputs["deltas"].glob("raw-delta-*.npz"):
        delta.unlink()
    with pytest.raises(AssertionError, match="atlas is behind"):
        fetch_embeddings(
            inputs, tmp_path, last_delta=False, SHARD_GROUPS="Aves", ATLAS_TAG="atlas-state-ca"
        )


def test_daily_fetch_embeddings_without_a_delta_asset_uses_the_base_alone(inputs, tmp_path):
    save(inputs["base"] / "base_Aves.npz", inputs["ids"]["aves"], inputs["ids"]["aves"])
    for delta in inputs["deltas"].glob("raw-delta-*.npz"):
        delta.unlink()
    _, _, out = fetch_embeddings(inputs, tmp_path, last_delta=False, SHARD_GROUPS="Aves")
    assert "no raw deltas on atlas-state" in out


def test_daily_fetch_embeddings_stops_when_the_delta_release_cannot_be_read(inputs, tmp_path):
    with pytest.raises(AssertionError, match="cannot read .* release atlas-state"):
        fetch_embeddings(inputs, tmp_path, SHARD_GROUPS="Aves", TEST_FAIL_TAGS="atlas-state")
