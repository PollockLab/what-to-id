"""Recover transient photo failures without changing frozen successes or retrying forever."""

import io
import json
import tarfile

import pandas as pd
import pytest

from what_to_id import bulk_embeddings as bulk
from what_to_id import bulk_restage as restage
from what_to_id import embed, staging

Image = pytest.importorskip("PIL.Image")


def _jpeg(color):
    output = io.BytesIO()
    Image.new("RGB", (2, 2), color).save(output, format="JPEG")
    return output.getvalue()


def _setup(tmp_path):
    pool = tmp_path / "pool.csv"
    rows = pd.DataFrame(
        {"id": [1, 2, 3], "photo_url": [f"https://example.test/{i}.jpg" for i in [1, 2, 3]]}
    )
    rows.to_csv(pool, index=False)
    manifest = bulk.prepare(pool, tmp_path / "input", shard_size=3)
    photos = tmp_path / "photos"
    photos.mkdir()
    status = {
        "expected": 3,
        "rows_sha256": staging.staged_rows_digest(rows),
        "failures": [[2, "HTTPError: 503 Server Error"], [3, "403; other host: HTTPError: 404"]],
    }
    (photos / "0.json").write_text(json.dumps(status))
    good = _jpeg("green")
    with tarfile.open(photos / "0.tar", "w") as output:
        member = tarfile.TarInfo("photos/" + embed.photo_path(tmp_path, 1, rows.photo_url[0]).name)
        member.size = len(good)
        output.addfile(member, io.BytesIO(good))
    return manifest, photos, tmp_path / "work", rows, good


def _fetch(monkeypatch, *, status=200, content=None):
    calls = []

    class Response:
        status_code = status

        def __init__(self):
            self.content = content if content is not None else _jpeg("blue")

        def raise_for_status(self):
            if self.status_code != 200:
                raise RuntimeError(f"HTTP {self.status_code}")

    def get(url, **kwargs):
        calls.append((url, kwargs))
        return Response()

    monkeypatch.setattr(embed.requests, "get", get)
    monkeypatch.setattr(embed.time, "sleep", lambda _: None)
    return calls


@pytest.mark.parametrize(
    ("error", "retry"),
    [
        ("HTTPError: 503 Server Error", True),
        ("HTTPError: 429 Too Many Requests", True),
        ("ConnectionError: connection aborted", True),
        ("ConnectionResetError: reset by peer", True),
        ("ReadTimeout: timeout", True),
        ("request timed out", True),
        ("403; other host: HTTPError: 503", True),
        ("403; other host: HTTPError: 404", False),
        ("404; other host: HTTPError: 403 (timeout in URL)", False),
        ("HTTPError: 404 Not Found", False),
        ("UnidentifiedImageError", False),
    ],
)
def test_transient_filter(error, retry):
    assert restage._transient(error) is retry


def test_recovers_only_transient_rows_and_preserves_good_bytes(tmp_path, monkeypatch):
    manifest, photos, work, rows, good = _setup(tmp_path)
    calls = _fetch(monkeypatch)
    result = restage.restage_transient(manifest, photos, work)
    assert result["recovered_shards"] == [0]
    assert result["attempted_count"] == result["recovered_count"] == 1
    assert result["shards"][0]["recovered_ids"] == [2]
    assert [url for url, _ in calls] == [rows.photo_url[1]]
    assert calls[0][1]["timeout"] == 20
    with tarfile.open(photos / "0.tar") as archive:
        original = "photos/" + embed.photo_path(work, 1, rows.photo_url[0]).name
        assert archive.extractfile(original).read() == good
        assert len([m for m in archive if m.isfile()]) == 2
    assert json.loads((photos / "0.json").read_text())["failures"] == [
        [3, "403; other host: HTTPError: 404"]
    ]
    assert restage.restage_transient(manifest, photos, work) == result
    assert len(calls) == 1
    assert not list(work.iterdir())


def test_persistent_failure_is_bounded_and_archive_unchanged(tmp_path, monkeypatch):
    manifest, photos, work, _, _ = _setup(tmp_path)
    before = (photos / "0.tar").read_bytes()
    calls = _fetch(monkeypatch, status=503)
    result = restage.restage_transient(manifest, photos, work)
    assert result["recovered_count"] == 0
    assert len(calls) == 2
    assert (photos / "0.tar").read_bytes() == before
    assert json.loads((photos / "0.json").read_text())["failures"][0] == [
        2,
        "RuntimeError: HTTP 503",
    ]
    assert restage.restage_transient(manifest, photos, work) == result
    assert len(calls) == 2


def test_corrupt_download_remains_explicit_failure(tmp_path, monkeypatch):
    manifest, photos, work, _, _ = _setup(tmp_path)
    _fetch(monkeypatch, content=b"not an image")
    result = restage.restage_transient(manifest, photos, work)
    assert result["recovered_count"] == 0
    assert json.loads((photos / "0.json").read_text())["failures"][0] == [
        2,
        "UnidentifiedImageError",
    ]


@pytest.mark.parametrize("kind", ["traversal", "symlink", "hardlink", "duplicate", "unknown"])
def test_unsafe_archive_is_refused_before_download(tmp_path, monkeypatch, kind):
    manifest, photos, work, rows, _ = _setup(tmp_path)
    name = "photos/" + embed.photo_path(work, 1, rows.photo_url[0]).name
    with tarfile.open(photos / "0.tar", "a") as archive:
        member = tarfile.TarInfo(name if kind == "duplicate" else "photos/bad.jpg")
        if kind == "traversal":
            member.name = "photos/../../escape"
        if kind in {"symlink", "hardlink"}:
            member.type = tarfile.SYMTYPE if kind == "symlink" else tarfile.LNKTYPE
            member.linkname = "/tmp/elsewhere"
        archive.addfile(member, None)
    before = (photos / "0.tar").read_bytes()
    calls = _fetch(monkeypatch)
    with pytest.raises(ValueError, match="unsafe or unexpected"):
        restage.restage_transient(manifest, photos, work)
    assert not calls
    assert (photos / "0.tar").read_bytes() == before


@pytest.mark.parametrize("change", ["csv", "count", "ids", "digest", "malformed", "unknown_id"])
def test_invalid_source_or_ledger_is_refused(tmp_path, monkeypatch, change):
    manifest, photos, work, _, _ = _setup(tmp_path)
    frozen = json.loads(manifest.read_text())
    status = json.loads((photos / "0.json").read_text())
    if change == "csv":
        (manifest.parent / frozen["shards"][0]["file"]).write_text("changed")
    elif change == "count":
        frozen["shards"][0]["count"] = 4
    elif change == "ids":
        frozen["shards"][0]["ids"] = [1, 2, 4]
    elif change == "digest":
        status["rows_sha256"] = "0" * 64
    elif change == "malformed":
        status["failures"] = [[2]]
    else:
        status["failures"].append([99, "503"])
    manifest.write_text(json.dumps(frozen))
    (photos / "0.json").write_text(json.dumps(status))
    calls = _fetch(monkeypatch)
    with pytest.raises(ValueError):
        restage.restage_transient(manifest, photos, work)
    assert not calls
    assert not work.exists()


def test_archive_first_crash_resumes_without_another_download(tmp_path, monkeypatch):
    manifest, photos, work, _, _ = _setup(tmp_path)
    calls = _fetch(monkeypatch)
    real_write = restage._atomic_json

    def interrupted(path, value):
        if path == photos / "0.json":
            raise OSError("interrupted ledger replacement")
        real_write(path, value)

    monkeypatch.setattr(restage, "_atomic_json", interrupted)
    with pytest.raises(OSError, match="interrupted ledger"):
        restage.restage_transient(manifest, photos, work)
    monkeypatch.setattr(restage, "_atomic_json", real_write)
    assert restage.restage_transient(manifest, photos, work)["recovered_count"] == 1
    assert len(calls) == 1


@pytest.mark.parametrize("status", [200, 503])
def test_crash_before_final_receipt_never_repeats_http(tmp_path, monkeypatch, status):
    manifest, photos, work, _, _ = _setup(tmp_path)
    calls = _fetch(monkeypatch, status=status)
    real_write = restage._atomic_json

    def interrupted(path, value):
        if path == photos / "restage-transient.json":
            raise OSError("interrupted final receipt")
        real_write(path, value)

    monkeypatch.setattr(restage, "_atomic_json", interrupted)
    with pytest.raises(OSError, match="interrupted final receipt"):
        restage.restage_transient(manifest, photos, work)
    attempts = len(calls)
    monkeypatch.setattr(restage, "_atomic_json", real_write)
    result = restage.restage_transient(manifest, photos, work)
    assert len(calls) == attempts
    assert result["attempted_count"] == 1
    assert result["recovered_count"] == (1 if status == 200 else 0)
    assert result["recovered_shards"] == ([0] if status == 200 else [])


def test_intent_before_http_bounds_retry_even_if_download_never_started(tmp_path, monkeypatch):
    manifest, photos, work, _, _ = _setup(tmp_path)
    calls = _fetch(monkeypatch)
    real_stage = embed.stage_images

    def interrupted(*args, **kwargs):
        intent = json.loads((photos / "restage-transient" / "0.json").read_text())
        assert intent["complete"] is False
        assert intent["attempted_ids"] == [2]
        assert intent["manifest_sha256"] == staging.sha256_file(manifest)
        raise RuntimeError("interrupted before HTTP")

    monkeypatch.setattr(embed, "stage_images", interrupted)
    with pytest.raises(RuntimeError, match="before HTTP"):
        restage.restage_transient(manifest, photos, work)
    monkeypatch.setattr(embed, "stage_images", real_stage)
    result = restage.restage_transient(manifest, photos, work)
    assert not calls
    assert result["attempted_count"] == 1
    assert result["recovered_count"] == 0
    assert json.loads((photos / "0.json").read_text())["failures"][0] == [
        2,
        "HTTPError: 503 Server Error",
    ]


def test_no_transient_failures_leaves_archive_and_ledger_untouched(tmp_path, monkeypatch):
    manifest, photos, work, _, _ = _setup(tmp_path)
    status = json.loads((photos / "0.json").read_text())
    status["failures"] = [[2, "404"], [3, "403; other host: HTTPError: 404"]]
    (photos / "0.json").write_text(json.dumps(status))
    before = [(photos / name).read_bytes() for name in ["0.tar", "0.json"]]
    calls = _fetch(monkeypatch)
    result = restage.restage_transient(manifest, photos, work)
    assert result["attempted_count"] == 0
    assert result["affected_shards"] == []
    assert before == [(photos / name).read_bytes() for name in ["0.tar", "0.json"]]
    assert not calls


def test_missing_original_success_refuses_restaging(tmp_path, monkeypatch):
    manifest, photos, work, _, _ = _setup(tmp_path)
    with tarfile.open(photos / "0.tar", "w"):
        pass
    calls = _fetch(monkeypatch)
    with pytest.raises(ValueError, match="successful photo missing"):
        restage.restage_transient(manifest, photos, work)
    assert not calls


def test_receipt_cannot_be_reused_for_changed_manifest(tmp_path, monkeypatch):
    manifest, photos, work, _, _ = _setup(tmp_path)
    calls = _fetch(monkeypatch)
    restage.restage_transient(manifest, photos, work)
    manifest.write_text(manifest.read_text() + "\n")
    with pytest.raises(ValueError, match="receipt.*identity"):
        restage.restage_transient(manifest, photos, work)
    assert len(calls) == 1
