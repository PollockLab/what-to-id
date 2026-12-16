"""Recovery never duplicates active writers or turns corruption into success."""

import json
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from what_to_id import bulk_autocomplete as auto


@pytest.fixture
def run(tmp_path, monkeypatch):
    directory = tmp_path / "backfill/automation"
    directory.mkdir(parents=True)
    config = {
        "root": str(tmp_path),
        "gpu_account": "gpu",
        "cpu_account": "cpu",
        "token": "test",
        "original_array": "123",
        "destination": str(tmp_path / "out"),
    }
    state = {"writers": [{"job": "123", "tasks": [0, 1]}], "status": "waiting_original"}
    auto.save(directory / "config.json", config)
    auto.save(directory / "state.json", state)
    audit = Mock(return_value={"fatal_errors": [], "retry_tasks": [], "encoded_count": 32})
    finalize = Mock(return_value={"status": "complete_with_unavailable_photos"})
    monkeypatch.setitem(
        sys.modules, "what_to_id.bulk_completion", SimpleNamespace(audit=audit, finalize=finalize)
    )
    restage = Mock(return_value={"recovered_count": 0})
    monkeypatch.setitem(
        sys.modules, "what_to_id.bulk_restage", SimpleNamespace(restage_transient=restage)
    )
    monkeypatch.setattr(auto, "active_writers", Mock(return_value=[]))
    monkeypatch.setattr(auto, "accounting", Mock(return_value={"123_0": {"elapsed": "70"}}))
    monkeypatch.setattr(auto, "quarantine_locks", Mock())
    monkeypatch.setattr(auto, "submit", Mock(return_value="456"))
    monkeypatch.setenv("SLURM_TMPDIR", str(tmp_path / "node-local"))
    return tmp_path, directory, audit, finalize, restage


def test_completion_and_idempotent_rerun(run):
    root, _, audit, finalize, restage = run
    assert auto.run(root)["status"] == "complete_with_unavailable_photos"
    assert auto.run(root)["status"] == "complete_with_unavailable_photos"
    assert audit.call_count == finalize.call_count == restage.call_count == 1


def test_active_writer_waits_without_touching_results(run):
    root, _, audit, finalize, restage = run
    auto.active_writers.return_value = ["123"]
    assert auto.run(root)["status"] == "waiting_for_writers"
    primary, watchdog = auto.submit.call_args_list
    assert primary.kwargs["dependency"] == ["123"]
    assert watchdog.kwargs["dependency"] == ["456"]
    audit.assert_not_called()
    finalize.assert_not_called()
    restage.assert_not_called()


def test_corruption_blocks_without_submission(run):
    root, directory, audit, finalize, _ = run
    audit.return_value["fatal_errors"] = ["wrong model hash"]
    with pytest.raises(ValueError, match="wrong model"):
        auto.run(root)
    assert json.loads((directory / "state.json").read_text())["status"] == "blocked"
    auto.submit.assert_not_called()
    finalize.assert_not_called()


def test_retry_only_needed_tasks_then_wait(run):
    root, _, audit, finalize, _ = run
    audit.return_value["retry_tasks"] = [1, 7]
    result = auto.run(root)
    first, second, watchdog = auto.submit.call_args_list
    assert first.kwargs["tasks"] == [1, 7]
    assert first.kwargs["minutes"] == 30
    assert second.kwargs["dependency"] == ["456"]
    assert watchdog.kwargs["dependency"] == ["456"]
    assert result["writers"][-1] == {"job": "456", "tasks": [1, 7]}
    finalize.assert_not_called()


def test_unproven_environment_retries_single_canary(run):
    root, _, audit, _, _ = run
    audit.return_value.update(retry_tasks=list(range(112)), encoded_count=0)
    auto.run(root)
    assert auto.submit.call_args_list[0].kwargs["tasks"] == [0]


def test_recovery_bound_stops_gpu_spending(run):
    root, directory, audit, _, _ = run
    state = json.loads((directory / "state.json").read_text())
    state["attempt"] = 3
    auto.save(directory / "state.json", state)
    audit.return_value["retry_tasks"] = [1]
    with pytest.raises(ValueError, match="exhausted"):
        auto.run(root)
    auto.submit.assert_not_called()


def test_scheduler_failure_gets_delayed_cpu_retry(run):
    root, _, audit, _, _ = run
    audit.side_effect = subprocess.CalledProcessError(1, "sacct")
    assert auto.run(root)["status"] == "retrying_controller"
    assert auto.submit.call_args.kwargs["delay"] is True


def test_lost_submission_is_reconciled_before_rejecting_active_writer(run, monkeypatch):
    root, directory, audit, _, _ = run
    state = json.loads((directory / "state.json").read_text())
    state["submission_intent"] = {"name": "unique-retry", "tasks": [7], "attempt": 1}
    auto.save(directory / "state.json", state)
    monkeypatch.setattr(auto, "find_job", Mock(return_value="789"))

    def active(reconciled):
        assert reconciled["writers"][-1] == {"job": "789", "tasks": [7]}
        assert "submission_intent" not in reconciled
        return ["789"]

    monkeypatch.setattr(auto, "active_writers", active)
    assert auto.run(root)["status"] == "waiting_for_writers"
    audit.assert_not_called()


def test_watchdog_exits_when_successor_is_already_queued(run, monkeypatch):
    root, directory, audit, _, _ = run
    state = json.loads((directory / "state.json").read_text())
    state["next_controller"] = "789"
    auto.save(directory / "state.json", state)
    monkeypatch.setenv("SLURM_JOB_ID", "456")
    monkeypatch.setattr(auto, "command", Mock(return_value="789"))
    auto.run(root)
    auto.submit.assert_not_called()
    audit.assert_not_called()


def test_live_array_is_found_even_when_accounting_lags(monkeypatch):
    def scheduler(*args):
        if args[0] == "squeue":
            return "789_7|unique-retry\n789_8|unique-retry"
        assert args[0] == "sacct"
        return ""

    monkeypatch.setattr(auto, "command", scheduler)
    assert auto.find_job("unique-retry") == "789"


def test_duplicate_submission_names_are_rejected(monkeypatch):
    monkeypatch.setattr(auto, "command", lambda *args: "789_7|unique-retry\n790_7|unique-retry")
    with pytest.raises(ValueError, match="multiple jobs"):
        auto.find_job("unique-retry")


def test_failed_preflight_is_reported_without_gpu_submission(run):
    root, directory, audit, _, _ = run
    config = json.loads((directory / "config.json").read_text())
    config["require_preflight"] = True
    auto.save(directory / "config.json", config)
    auto.save(directory / "preflight.json", {"status": "fails", "error": "bad cache"})
    with pytest.raises(ValueError, match="preflight did not pass"):
        auto.run(root)
    assert json.loads((directory / "state.json").read_text())["status"] == "blocked"
    audit.assert_not_called()
    auto.submit.assert_not_called()


def test_stale_lock_needs_matching_terminal_allocation(tmp_path):
    lock = tmp_path / "backfill/results/shard-00000/.writer-lock"
    lock.mkdir(parents=True)
    (tmp_path / "backfill/automation").mkdir()
    (lock / "owner.json").write_text(
        json.dumps({"host": "fc1", "pid": 42, "started_UTC_epoch": 1767225630})
    )
    state = {"writers": [{"job": "123", "tasks": [0]}]}
    records = {
        "123_0": {
            "state": "TIMEOUT",
            "node": "fc2",
            "start": "2026-01-01T00:00:00",
            "end": "2026-01-01T00:01:00",
        }
    }
    with pytest.raises(ValueError, match="cannot establish"):
        auto.quarantine_locks(tmp_path, state, records)
    assert lock.exists()
    records["123_0"]["node"] = "fc1"
    auto.quarantine_locks(tmp_path, state, records)
    assert not lock.exists()
    assert len(list((tmp_path / "backfill/automation/locks").iterdir())) == 1
