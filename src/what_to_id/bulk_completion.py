"""Audit frozen bulk checkpoints and collect private, accounted vector outputs."""

from __future__ import annotations

import argparse
import json
import re
import tempfile
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from what_to_id.manifest import sha256_file
from what_to_id.prepare_embeddings import MODEL_HASHES, MODEL_REVISION
from what_to_id.staging import staged_rows_digest

_HEX = re.compile(r"[0-9a-f]{64}\Z")
_PACKAGES = {"torch", "torchvision", "open_clip_torch", "pillow", "numpy"}
_PREPROCESSING = "Frozen open_clip_config.json preprocess_cfg; float32 L2 normalization"


def _json(path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"missing or symlinked JSON file: {path}")
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value


def _member(root: Path, name: str) -> Path:
    if not isinstance(name, str) or name in {"", ".", ".."} or Path(name).name != name:
        raise ValueError("file pointer must be a plain filename")
    if "\\" in name:
        raise ValueError("unsafe file pointer")
    path = root / name
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"missing or symlinked file: {path}")
    return path


def _rows(path: Path, columns: set[str]) -> pd.DataFrame:
    rows = pd.read_csv(path)
    if not columns <= set(rows):
        raise ValueError(f"CSV lacks required columns: {path}")
    if (
        rows.id.dtype.kind not in "iu"
        or rows.id.duplicated().any()
        or (rows.id <= 0).any()
        or (len(rows) and rows.id.max() > np.iinfo(np.int64).max)
    ):
        raise ValueError(f"CSV requires unique positive int64 IDs: {path}")
    if "photo_url" in columns and (
        rows.photo_url.isna().any() or not rows.photo_url.map(lambda v: isinstance(v, str)).all()
    ):
        raise ValueError(f"CSV requires photo URLs: {path}")
    return rows


def _trusted_rows(path: Path, columns: set[str]) -> pd.DataFrame:
    recorded = path.with_name(path.name + ".sha256").read_text().strip()
    if not _HEX.fullmatch(recorded) or sha256_file(path) != recorded:
        raise ValueError(f"CSV differs from verified conversion checksum: {path}")
    return _rows(path, columns)


def _vectors(path: Path, allowed: set[int]) -> tuple[np.ndarray, np.ndarray]:
    with np.load(path, allow_pickle=False) as archive:
        ids, vectors = archive["ids"], archive["E"]
        if str(archive["backbone"]) != "bioclip25":
            raise ValueError("checkpoint has wrong backbone")
    if (
        ids.ndim != 1
        or ids.dtype.kind not in "iu"
        or len(np.unique(ids)) != len(ids)
        or not set(map(int, ids)) <= allowed
    ):
        raise ValueError("checkpoint has invalid, duplicate or unexpected IDs")
    if vectors.shape != (len(ids), 1024) or vectors.dtype != np.dtype("float32"):
        raise ValueError("checkpoint needs float32 vectors with 1024 dimensions")
    for offset in range(0, len(ids), 4096):
        block = vectors[offset : offset + 4096]
        if not np.isfinite(block).all() or not np.allclose(
            np.linalg.norm(block.astype(np.float64), axis=1), 1, atol=1e-5, rtol=0
        ):
            raise ValueError("checkpoint has nonfinite or nonunit vectors")
    return ids, vectors


def _runtime(source: Path) -> dict:
    runtime = _json(source / "runtime-identity.json")
    packages = runtime.get("packages", {})
    if (
        runtime.get("device") != "cuda"
        or set(packages) != _PACKAGES
        or any(not isinstance(v, str) or not v for v in packages.values())
    ):
        raise ValueError("runtime identity requires CUDA and five pinned package versions")
    return runtime


def _staged(photos: Path, index: int, rows: pd.DataFrame) -> dict[str, str]:
    _member(photos, f"{index}.tar")
    status = _json(photos / f"{index}.json")
    if (
        status.get("expected") != len(rows)
        or status.get("rows_sha256") != staged_rows_digest(rows)
        or not isinstance(status.get("failures"), list)
    ):
        raise ValueError("staging ledger does not match immutable shard rows")
    permitted = set(map(int, rows.id))
    failures = {}
    for item in status["failures"]:
        if (
            not isinstance(item, list)
            or len(item) != 2
            or type(item[0]) is not int
            or item[0] not in permitted
            or not isinstance(item[1], str)
            or not item[1]
            or str(item[0]) in failures
        ):
            raise ValueError("invalid or duplicate staging failure record")
        failures[str(item[0])] = item[1]
    return failures


def audit(manifest: Path, results: Path, photos: Path, source: Path, per_task: int = 16) -> dict:
    """Account for every target row without modifying or accepting unfinished checkpoints."""
    report = {
        "status": "blocked",
        "retry_tasks": [],
        "fatal_errors": [],
        "encoded_count": 0,
        "unavailable_count": 0,
        "unavailable": {},
        "manifest_sha256": "",
        "shards": [],
    }
    try:
        if type(per_task) is not int or per_task <= 0:
            raise ValueError("per_task must be a positive integer")
        frozen = _json(manifest)
        report["manifest_sha256"] = sha256_file(manifest)
        if (
            frozen.get("schema") != 1
            or frozen.get("backbone") != "bioclip25"
            or frozen.get("model_revision") != MODEL_REVISION
            or frozen.get("model_sha256") != MODEL_HASHES
            or not isinstance(frozen.get("shards"), list)
            or not frozen["shards"]
        ):
            raise ValueError("manifest does not identify frozen BioCLIP inputs")
        runtime = _runtime(source)
        source_hashes = {
            name: sha256_file(_member(source, name)) for name in ("embed.py", "bulk_embeddings.py")
        }
        identity = {
            "manifest_sha256": report["manifest_sha256"],
            "model_revision": MODEL_REVISION,
            "model_sha256": MODEL_HASHES,
            "runtime": runtime,
            "encoder_source_sha256": source_hashes,
            "preprocessing": _PREPROCESSING,
            "batch": 32,
        }
        seen = set()
        retry = set()
        for index, spec in enumerate(frozen["shards"]):
            try:
                if not isinstance(spec, dict):
                    raise ValueError("manifest shard must be an object")
                if spec.get("index") != index:
                    raise ValueError("manifest shard indices must be contiguous")
                csv = _member(manifest.parent, spec["file"])
                rows = _rows(csv, {"id", "photo_url"})
                permitted = set(map(int, rows.id))
                if (
                    sha256_file(csv) != spec["sha256"]
                    or spec["count"] != len(rows)
                    or list(rows.id) != spec["ids"]
                    or not len(rows)
                    or seen & permitted
                ):
                    raise ValueError("shard CSV differs from manifest or repeats IDs")
                seen.update(permitted)
                failures = _staged(photos, index, rows)
                directory = results / f"shard-{index:05d}"
                entry = {
                    "index": index,
                    "vectors_file": None,
                    "encoded_count": 0,
                    "unavailable": {},
                    "missing_count": len(rows),
                }
                report["shards"].append(entry)
                if directory.is_symlink():
                    raise ValueError("symlinked checkpoint directory")
                if (directory / ".writer-lock").exists() or (
                    directory / ".writer-lock"
                ).is_symlink():
                    raise ValueError("checkpoint still has a writer lock")
                if (directory / "state.json").is_symlink():
                    raise ValueError("symlinked checkpoint state")
                if not (directory / "state.json").exists():
                    retry.add(index // per_task)
                    continue
                state = _json(directory / "state.json")
                expected = {**identity, "shard_index": index, "shard_input_sha256": spec["sha256"]}
                if state.get("identity") != expected:
                    raise ValueError("checkpoint source/model/runtime/batch identity mismatch")
                vector = _member(directory, state.get("vectors_file"))
                if sha256_file(vector) != state.get("vectors_sha256"):
                    raise ValueError("checkpoint vector checksum mismatch")
                ids, vectors = _vectors(vector, permitted)
                del vectors
                encoded = set(map(int, ids))
                if state.get("completed_count") != len(ids):
                    raise ValueError("checkpoint completed count differs from vectors")
                attestation = state.get("photos_sha256", {})
                if (
                    not isinstance(attestation, dict)
                    or set(attestation) != set(map(str, encoded))
                    or any(
                        not isinstance(h, str) or not _HEX.fullmatch(h)
                        for h in attestation.values()
                    )
                ):
                    raise ValueError("checkpoint photo hashes must cover exactly encoded IDs")
                errors = state.get("failures", {})
                if not isinstance(errors, dict):
                    raise ValueError("checkpoint failures must be an object")
                unavailable = {}
                for obs, error in errors.items():
                    if (
                        obs not in set(map(str, permitted))
                        or obs in attestation
                        or not isinstance(error, str)
                    ):
                        raise ValueError("checkpoint has invalid failure IDs or messages")
                    if obs in failures and error == "photo missing from offline cache":
                        unavailable[obs] = failures[obs]
                if state.get("status") not in {"complete", "partial"}:
                    raise ValueError("unrecognized checkpoint status")
                if state["status"] == "complete" and (encoded != permitted or errors):
                    raise ValueError("checkpoint falsely claims complete coverage")
                missing = permitted - encoded - set(map(int, unavailable))
                if missing:
                    retry.add(index // per_task)
                entry.update(
                    vectors_file=str(vector.resolve()),
                    encoded_count=len(ids),
                    unavailable=unavailable,
                    missing_count=len(missing),
                )
                report["encoded_count"] += len(ids)
                report["unavailable"].update(unavailable)
            except (
                OSError,
                ValueError,
                KeyError,
                TypeError,
                EOFError,
                zipfile.BadZipFile,
            ) as error:
                report["fatal_errors"].append(f"shard {index}: {error}")
        if len(seen) != frozen.get("row_count"):
            raise ValueError("manifest row count differs from unique shard coverage")
        report["retry_tasks"] = sorted(retry)
        report["unavailable_count"] = len(report["unavailable"])
        if not report["fatal_errors"]:
            report["status"] = (
                "needs_retry"
                if retry
                else "complete_with_unavailable_photos"
                if report["unavailable_count"]
                else "complete"
            )
    except (OSError, ValueError, KeyError, TypeError) as error:
        report["fatal_errors"].append(str(error))
    return report


def _reused(reuse_dir, current_reuse_csv, prior_pool_csv, integrity_path):
    """Yield one verified cache group at a time, preserving the prior cache bytes."""
    current = _trusted_rows(current_reuse_csv, {"id", "iconic_taxon", "photo_url"})
    prior = _trusted_rows(prior_pool_csv, {"id", "iconic_taxon", "photo_url"})
    integrity = _json(integrity_path)
    if (
        integrity.get("status") != "verified"
        or integrity.get("model_revision") != MODEL_REVISION
        or integrity.get("model_sha256") != MODEL_HASHES
        or integrity.get("total_rows") != len(prior)
        or current.iconic_taxon.isna().any()
        or prior.iconic_taxon.isna().any()
    ):
        raise ValueError("reused cache provenance does not match frozen model/prior pool")
    old = prior.set_index("id")
    if not set(current.id) <= set(prior.id):
        raise ValueError("reused IDs absent from prior pool")
    compared = old.loc[current.id]
    for column in ("iconic_taxon", "photo_url"):
        if not np.array_equal(compared[column].to_numpy(), current[column].to_numpy()):
            raise ValueError("reused observation/group/photo URL identity mismatch")
    groups = integrity.get("groups", {})
    if set(groups) != set(prior.iconic_taxon.unique()):
        raise ValueError("cache group coverage differs from prior pool")
    for group, record in sorted(groups.items()):
        if not isinstance(group, str) or not re.fullmatch(r"[A-Za-z0-9_]+", group):
            raise ValueError("unsafe reused cache group")
        path = _member(reuse_dir, f"embeddings_{group}.npz")
        if sha256_file(path) != record.get("sha256"):
            raise ValueError(f"reused vector checksum mismatch: {group}")
        expected = set(map(int, prior.loc[prior.iconic_taxon.eq(group), "id"]))
        ids, vectors = _vectors(path, expected)
        if set(map(int, ids)) != expected or record.get("rows") != len(ids):
            raise ValueError(f"reused vector coverage mismatch: {group}")
        eligible = set(map(int, current.loc[current.iconic_taxon.eq(group), "id"]))
        keep = np.fromiter((int(i) in eligible for i in ids), dtype=bool, count=len(ids))
        yield ids[keep], vectors[keep]


def _write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")


def _claim(out: Path, owner: dict) -> dict | None:
    if out.is_symlink():
        raise ValueError("symlinked completion destination")
    out.mkdir(parents=True, exist_ok=True)
    marker = out / "OWNER.json"
    if marker.exists() or marker.is_symlink():
        if _json(marker) != owner:
            raise ValueError("completion destination owner identity mismatch")
    else:
        if any(out.iterdir()):
            raise ValueError("refusing unowned nonempty completion destination")
        with marker.open("x") as stream:
            json.dump(owner, stream, indent=2, allow_nan=False)
            stream.write("\n")
    allowed = {"OWNER.json", "COMPLETE.json", "ids.npy", "E.npy", "unavailable.json"}
    if any(
        path.name not in allowed or path.is_symlink() or not path.is_file()
        for path in out.iterdir()
    ):
        raise ValueError("completion destination contains unexpected files")
    if not (out / "COMPLETE.json").exists():
        return None
    receipt = _json(out / "COMPLETE.json")
    if (
        receipt.get("owner_sha256") != sha256_file(marker)
        or receipt.get("manifest_sha256") != owner["manifest_sha256"]
        or receipt.get("model_revision") != MODEL_REVISION
        or receipt.get("model_sha256") != MODEL_HASHES
        or set(receipt.get("files", {})) != {"ids.npy", "E.npy", "unavailable.json"}
    ):
        raise ValueError("completion receipt provenance mismatch")
    for name, record in receipt["files"].items():
        path = _member(out, name)
        if sha256_file(path) != record.get("sha256") or path.stat().st_size != record.get("bytes"):
            raise ValueError(f"completed artifact checksum mismatch: {name}")
    ids = np.load(out / "ids.npy", mmap_mode="r", allow_pickle=False)
    vectors = np.load(out / "E.npy", mmap_mode="r", allow_pickle=False)
    if ids.shape != (receipt.get("encoded_count"),) or vectors.shape != (len(ids), 1024):
        raise ValueError("completion receipt dimensions/count differ from artifacts")
    return receipt


def finalize(
    manifest: Path,
    results: Path,
    photos: Path,
    source: Path,
    out: Path,
    reuse_dir: Path | None = None,
    current_reuse_csv: Path | None = None,
    prior_pool_csv: Path | None = None,
    integrity_path: Path | None = None,
    full_ids_csv: Path | None = None,
) -> dict:
    """Atomically expose audited vectors, a missing-photo ledger and private completion receipt."""
    reuse = (reuse_dir, current_reuse_csv, prior_pool_csv, integrity_path)
    if any(v is not None for v in reuse) and not all(v is not None for v in reuse):
        raise ValueError(
            "reused vectors require directory, current/prior identity CSVs and integrity"
        )
    owner = {
        "schema": 1,
        "manifest_sha256": sha256_file(manifest),
        "source_sha256": {
            name: sha256_file(_member(source, name))
            for name in ("embed.py", "bulk_embeddings.py", "runtime-identity.json")
        },
        "reuse_inputs": {
            name: sha256_file(path)
            for name, path in (
                ("current_reuse_csv", current_reuse_csv),
                ("prior_pool_csv", prior_pool_csv),
                ("integrity", integrity_path),
                ("full_ids_csv", full_ids_csv),
            )
            if path is not None
        },
    }
    if out.exists() and (out / "COMPLETE.json").exists():
        return _claim(out, owner)
    report = audit(manifest, results, photos, source)
    if report["status"] not in {"complete", "complete_with_unavailable_photos"}:
        raise ValueError(f"bulk output is {report['status']}: {report['fatal_errors']}")
    previous = _claim(out, owner)
    if previous is not None:
        return previous
    reuse_count = len(_trusted_rows(current_reuse_csv, {"id"})) if reuse_dir else 0
    frozen = _json(manifest)
    count = report["encoded_count"] + reuse_count
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".{out.name}-", dir=out.parent) as temporary:
        stage = Path(temporary) / "output"
        stage.mkdir()
        ids_out = np.lib.format.open_memmap(
            stage / "ids.npy", mode="w+", dtype="int64", shape=(count,)
        )
        vectors_out = np.lib.format.open_memmap(
            stage / "E.npy", mode="w+", dtype="float32", shape=(count, 1024)
        )
        offset, seen = 0, set()

        def append(ids, vectors):
            nonlocal offset
            unique = set(map(int, ids))
            if seen & unique or len(unique) != len(ids) or offset + len(ids) > count:
                raise ValueError("collector encountered duplicate or excess vector IDs")
            seen.update(unique)
            ids_out[offset : offset + len(ids)] = ids
            vectors_out[offset : offset + len(ids)] = vectors
            offset += len(ids)

        # Stable order: manifest shard order, native checkpoint order, then sorted cache groups.
        for shard in report["shards"]:
            path = Path(shard["vectors_file"])
            state = _json(path.parent / "state.json")
            if state.get("vectors_file") != path.name or sha256_file(path) != state.get(
                "vectors_sha256"
            ):
                raise ValueError("checkpoint changed after audit")
            ids, vectors = _vectors(path, set(frozen["shards"][shard["index"]]["ids"]))
            append(ids, vectors)
        if reuse_dir:
            for ids, vectors in _reused(*reuse):
                append(ids, vectors)
        if offset != count:
            raise ValueError("collector row count differs from audited vectors")
        unavailable_ids = set(map(int, report["unavailable"]))
        if seen & unavailable_ids:
            raise ValueError("unavailable IDs overlap collected vectors")
        if full_ids_csv:
            expected = set(map(int, _trusted_rows(full_ids_csv, {"id"}).id))
            if seen | unavailable_ids != expected:
                raise ValueError(
                    "full target IDs differ from collected vectors and unavailable IDs"
                )
        ids_out.flush()
        vectors_out.flush()
        _write_json(stage / "unavailable.json", report["unavailable"])
        receipt = {
            "schema": 1,
            "owner_sha256": sha256_file(out / "OWNER.json"),
            "status": report["status"],
            "scope": "full frozen target" if full_ids_csv else "frozen backfill target",
            "manifest_sha256": report["manifest_sha256"],
            "model_revision": MODEL_REVISION,
            "model_sha256": MODEL_HASHES,
            "encoded_count": count,
            "newly_encoded_count": report["encoded_count"],
            "reused_count": reuse_count,
            "unavailable_count": report["unavailable_count"],
            "target_count": count + report["unavailable_count"],
            "dimensions": 1024,
            "dtype": "float32",
            "order": "manifest shards/native checkpoint rows, then sorted reused cache groups",
            "files": {
                name: {"sha256": sha256_file(stage / name), "bytes": (stage / name).stat().st_size}
                for name in ("ids.npy", "E.npy", "unavailable.json")
            },
            "limitations": [
                "Unavailable photos are accounted for, not embedded.",
                "Reused photo URL identity does not establish unchanged historical image bytes.",
                "Private vector collection only; no retrieval index, publication or deployment.",
            ],
        }
        _write_json(stage / "COMPLETE.json", receipt)
        for name in ("ids.npy", "E.npy", "unavailable.json", "COMPLETE.json"):
            (stage / name).replace(out / name)
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "results", "photos", "source", "out"):
        parser.add_argument(f"--{name}", type=Path, required=name != "out")
    for name in (
        "reuse-dir",
        "current-reuse-csv",
        "prior-pool-csv",
        "integrity-path",
        "full-ids-csv",
    ):
        parser.add_argument(f"--{name}", type=Path)
    parser.add_argument("--audit-only", action="store_true")
    args = parser.parse_args()
    try:
        if args.audit_only:
            report = audit(args.manifest, args.results, args.photos, args.source)
            if args.out:
                _write_json(args.out, report)
            else:
                print(json.dumps(report))
            return 1 if report["status"] == "blocked" else 2 if report["retry_tasks"] else 0
        if args.out is None:
            parser.error("--out is required for collection")
        print(
            json.dumps(
                finalize(
                    args.manifest,
                    args.results,
                    args.photos,
                    args.source,
                    args.out,
                    args.reuse_dir,
                    args.current_reuse_csv,
                    args.prior_pool_csv,
                    args.integrity_path,
                    args.full_ids_csv,
                )
            )
        )
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"bulk completion: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
