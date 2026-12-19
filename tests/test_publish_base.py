"""publish_base accepts a complete, intact base and names what is wrong otherwise."""

import hashlib
import json
from pathlib import Path

import pytest

from what_to_id.publish_base import WORKFLOW, check, main, matrix_groups

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_FILE = ROOT / WORKFLOW


def _write(base, name, data=b"x"):
    (base / name).write_bytes(data)
    return {"name": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "rows": 3}


@pytest.fixture
def base(tmp_path):
    entries = []
    for g in matrix_groups(WORKFLOW_FILE):
        entries.append(_write(tmp_path, f"base_{g}.npz", g.encode()))
        entries.append(_write(tmp_path, f"emb_{g}_bioclip25.npz", g.encode()))
    entries.append(_write(tmp_path, "base_manifest.json", b"{}"))
    (tmp_path / "hf-manifest.json").write_text(json.dumps({"files": entries}))
    return tmp_path


def errors(base):
    return check(base, WORKFLOW_FILE)[0]


def test_matrix_is_read_from_the_real_workflow():
    groups = matrix_groups(WORKFLOW_FILE)
    assert {"Plantae", "Insecta", "Fungi", "Aves", "Reptilia"} <= set(groups)


def test_good_base_passes(base):
    assert errors(base) == []
    assert main([str(base), str(WORKFLOW_FILE)]) == 0


def test_parts_count_as_a_base(base):
    (base / "base_Plantae.npz").unlink()
    entries = json.loads((base / "hf-manifest.json").read_text())["files"]
    entries = [e for e in entries if e["name"] != "base_Plantae.npz"]
    for n in (1, 2):
        entries.append(_write(base, f"base_Plantae.{n}.npz"))
    (base / "hf-manifest.json").write_text(json.dumps(entries))
    assert errors(base) == []


def test_wrong_sha256_fails(base):
    (base / "base_Fungi.npz").write_bytes(b"y" * 5)
    assert any("base_Fungi.npz" in e for e in errors(base))
    (base / "base_Fungi.npz").write_bytes(b"F" * 5)  # same size as "Fungi", other bytes
    assert any("sha256" in e for e in errors(base))


def test_missing_reference_sample_fails(base):
    (base / "emb_Aves_bioclip25.npz").unlink()
    assert any("Aves" in e and "emb_Aves_bioclip25.npz" in e for e in errors(base))


def test_missing_base_part_fails(base):
    (base / "base_Insecta.npz").unlink()
    assert any("no base_Insecta.npz part" in e for e in errors(base))


def test_unlisted_npz_fails(base):
    (base / "base_Stray.npz").write_bytes(b"z")
    assert errors(base) == ["base_Stray.npz: not in hf-manifest.json"]
    assert main([str(base), str(WORKFLOW_FILE)]) == 1


def test_missing_base_manifest_fails(base):
    (base / "base_manifest.json").unlink()
    assert any("base_manifest.json" in e for e in errors(base))
