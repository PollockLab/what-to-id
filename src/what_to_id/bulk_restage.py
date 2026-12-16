"""Bounded CPU recovery of transient failures in frozen bulk photo archives."""

from __future__ import annotations

import json
import re
import shutil
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

from what_to_id import embed
from what_to_id.bulk_embeddings import _atomic_json, _rows
from what_to_id.manifest import sha256_file
from what_to_id.staging import staged_rows_digest


def _transient(error: str) -> bool:
    """Retry network/server failures, excluding failures at both photo hosts."""
    lowered = error.lower()
    if re.search(r"\b(?:403|404)\b", lowered) and re.search(
        r"other host.*\b(?:403|404)\b", lowered
    ):
        return False
    return bool(
        re.search(r"\b(?:429|503)\b", lowered)
        or any(word in lowered for word in ("connectionerror", "reset", "timeout", "timed out"))
    )


def _ledger(path: Path) -> dict:
    try:
        saved = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise ValueError(f"invalid staging ledger: {path}") from exc
    if (
        not isinstance(saved, dict)
        or not isinstance(saved.get("failures"), list)
        or type(saved.get("expected")) is not int
        or saved["expected"] < 0
        or not isinstance(saved.get("rows_sha256"), str)
        or not re.fullmatch(r"[0-9a-f]{64}", saved["rows_sha256"])
    ):
        raise ValueError(f"invalid staging ledger: {path}")
    seen = set()
    for failure in saved["failures"]:
        if (
            not isinstance(failure, list)
            or len(failure) != 2
            or type(failure[0]) is not int
            or failure[0] <= 0
            or failure[0] in seen
            or not isinstance(failure[1], str)
            or not failure[1]
        ):
            raise ValueError(f"invalid staging failure entry: {path}")
        seen.add(failure[0])
    return saved


def _extract(archive: Path, cache: Path, allowed: set[str]) -> None:
    """Validate every member before extracting ordinary photos into a fresh directory."""
    seen = set()
    with tarfile.open(archive, "r:") as source:
        for member in source:
            name = PurePosixPath(member.name)
            if member.isdir() and member.name.rstrip("/") == "photos":
                continue
            if (
                not member.isfile()
                or name.is_absolute()
                or ".." in name.parts
                or len(name.parts) != 2
                or name.parts[0] != "photos"
                or str(name) not in allowed
                or name in seen
            ):
                raise ValueError(f"unsafe or unexpected photo archive member: {member.name}")
            seen.add(name)
    (cache / "photos").mkdir()
    with tarfile.open(archive, "r:") as source:
        for member in source:
            if member.isdir():
                continue
            with source.extractfile(member) as incoming, (cache / member.name).open("wb") as out:
                shutil.copyfileobj(incoming, out)


def _replace_archive(archive: Path, cache: Path, names: set[str]) -> None:
    with tempfile.TemporaryDirectory(prefix=f".{archive.name}.", dir=archive.parent) as temporary:
        replacement = Path(temporary) / archive.name
        with tarfile.open(replacement, mode="w") as output:
            output.add(cache / "photos", arcname="photos", recursive=False)
            for name in sorted(names):
                output.add(cache / name, arcname=name, recursive=False)
        replacement.replace(archive)


def _intent(path: Path, identity: str, index: int, permitted: set[int]) -> dict | None:
    if not path.exists():
        return None
    value = json.loads(path.read_text())
    if (
        not isinstance(value, dict)
        or value.get("schema") != 1
        or value.get("manifest_sha256") != identity
        or value.get("index") != index
        or type(value.get("complete")) is not bool
        or not isinstance(value.get("attempted_ids"), list)
        or not value["attempted_ids"]
        or any(type(i) is not int or i not in permitted for i in value["attempted_ids"])
        or len(set(value["attempted_ids"])) != len(value["attempted_ids"])
    ):
        raise ValueError(f"restaging attempt has invalid or different frozen identity: {path}")
    return value


def restage_transient(manifest: Path, photos: Path, work: Path) -> dict:
    """Retry transient rows once, preserving successful photo bytes and all vectors.

    The caller must first establish that all GPU writers are terminal. ``work`` is
    node-local temporary storage. Per-shard intent receipts are written before
    HTTP, so crashes can lose a retry opportunity but cannot repeat downloads.
    """
    manifest, photos, work = map(Path, (manifest, photos, work))
    identity = sha256_file(manifest)
    receipt_path = photos / "restage-transient.json"
    intents = photos / "restage-transient"
    if receipt_path.exists():
        receipt = json.loads(receipt_path.read_text())
        if (
            not isinstance(receipt, dict)
            or receipt.get("schema") != 1
            or receipt.get("manifest_sha256") != identity
            or receipt.get("complete") is not True
        ):
            raise ValueError("restaging receipt has invalid or different manifest identity")
        return receipt

    frozen = json.loads(manifest.read_text())
    specs = frozen.get("shards") if isinstance(frozen, dict) else None
    if not isinstance(specs, list) or not specs or not all(isinstance(s, dict) for s in specs):
        raise ValueError("manifest requires nonempty shards")
    if [spec.get("index") for spec in specs] != list(range(len(specs))):
        raise ValueError("manifest shard indices must be contiguous and zero-based")
    validated = []
    for spec in specs:
        index = spec["index"]
        status = photos / f"{index}.json"
        saved = _ledger(status)
        transient_ids = {obs_id for obs_id, error in saved["failures"] if _transient(error)}
        intent_path = intents / f"{index}.json"
        if not transient_ids and not intent_path.exists():
            continue
        source = (manifest.parent / spec["file"]).resolve()
        if not source.is_relative_to(manifest.parent.resolve()):
            raise ValueError("shard CSV must be inside the manifest directory")
        if sha256_file(source) != spec["sha256"]:
            raise ValueError(f"shard {index}: CSV checksum mismatch")
        rows = _rows(source)
        if len(rows) != spec["count"] or list(rows.id) != spec["ids"]:
            raise ValueError(f"shard {index}: CSV IDs/count mismatch")
        failed_ids = {obs_id for obs_id, _ in saved["failures"]}
        if (
            saved.get("expected") != len(rows)
            or saved.get("rows_sha256") != staged_rows_digest(rows)
            or not failed_ids <= set(rows.id)
        ):
            raise ValueError(f"shard {index}: staging ledger differs from frozen rows")
        archive = photos / f"{index}.tar"
        if not archive.is_file():
            raise ValueError(f"shard {index}: photo archive is missing")
        intent = _intent(intent_path, identity, index, set(rows.id))
        if intent is not None and not transient_ids <= set(intent["attempted_ids"]):
            raise ValueError(f"shard {index}: new transient IDs differ from existing attempt")
        validated.append((index, rows, saved, transient_ids, intent))

    receipt = {
        "schema": 1,
        "manifest_sha256": identity,
        "complete": True,
        "attempted_count": 0,
        "recovered_count": 0,
        "affected_shards": [],
        "recovered_shards": [],
        "shards": [],
    }
    work.mkdir(parents=True, exist_ok=True)
    for index, rows, saved, transient_ids, intent in validated:
        archive = photos / f"{index}.tar"
        with tempfile.TemporaryDirectory(prefix=f"restage-{index}-", dir=work) as temporary:
            cache = Path(temporary)
            names = {
                int(row.id): "photos/" + embed.photo_path(cache, row.id, row.photo_url).name
                for row in rows.itertuples()
            }
            _extract(archive, cache, set(names.values()))
            original_good = set(rows.id) - {obs_id for obs_id, _ in saved["failures"]}
            if any(not (cache / names[obs_id]).is_file() for obs_id in original_good):
                raise ValueError(f"shard {index}: successful photo missing from archive")
            if intent is None:
                attempted_ids = transient_ids
                intent = {
                    "schema": 1,
                    "manifest_sha256": identity,
                    "index": index,
                    "attempted_ids": sorted(attempted_ids),
                    "complete": False,
                }
                intents.mkdir(exist_ok=True)
                _atomic_json(intents / f"{index}.json", intent)
                staged = embed.stage_images(
                    rows.loc[rows.id.isin(attempted_ids)], cache, workers=4, timeout=20, retries=2
                )
            else:
                attempted_ids = set(intent["attempted_ids"])
                staged = rows.loc[rows.id.isin(attempted_ids)].assign(
                    local_path=[
                        str(cache / names[i]) for i in rows.loc[rows.id.isin(attempted_ids)].id
                    ]
                )
                previous_failures = dict(saved["failures"])
                staged.attrs["failed"] = [
                    (int(i), previous_failures[int(i)])
                    for i in staged.id
                    if not (cache / names[i]).is_file()
                ]
            failed = dict(embed.validate_staged_images(staged))
            if set(failed) & original_good:
                raise ValueError(f"shard {index}: previously recovered photo is corrupt")
            recovered = attempted_ids - set(failed)
            if recovered - original_good:
                _replace_archive(archive, cache, {names[i] for i in original_good | recovered})
            saved["failures"] = [
                [obs_id, failed.get(obs_id, error)]
                for obs_id, error in saved["failures"]
                if obs_id not in recovered
            ]
            _atomic_json(photos / f"{index}.json", saved)
            intent.update(complete=True, recovered_ids=sorted(recovered))
            _atomic_json(intents / f"{index}.json", intent)
        receipt["attempted_count"] += len(attempted_ids)
        receipt["recovered_count"] += len(recovered)
        receipt["affected_shards"].append(index)
        if recovered:
            receipt["recovered_shards"].append(index)
        receipt["shards"].append(
            {
                "index": index,
                "attempted_ids": sorted(attempted_ids),
                "recovered_ids": sorted(recovered),
                "failures_remaining": len(saved["failures"]),
            }
        )
    _atomic_json(receipt_path, receipt)
    return receipt
