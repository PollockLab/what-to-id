"""Bounded Slurm recovery and private completion of an existing immutable bulk run."""

from __future__ import annotations

import argparse
import fcntl
import json
import math
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path

TERMINAL = {
    "COMPLETED",
    "FAILED",
    "TIMEOUT",
    "OUT_OF_MEMORY",
    "NODE_FAIL",
    "CANCELLED",
    "PREEMPTED",
    "BOOT_FAIL",
    "DEADLINE",
    "REVOKED",
    "SPECIAL_EXIT",
}


def save(path: Path, value: dict) -> None:
    temporary = path.with_suffix(".partial")
    with temporary.open("w") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def command(*args: str) -> str:
    return subprocess.check_output(args, text=True, env={**os.environ, "TZ": "UTC"}).strip()


def accounting(job_ids: list[str]) -> dict[str, dict]:
    raw = command(
        "sacct",
        "-X",
        "-n",
        "-P",
        "-S",
        "2026-10-15",
        "-j",
        ",".join(job_ids),
        "-o",
        "JobID,State,Start,End,NodeList,ElapsedRaw",
    )
    result = {}
    for line in raw.splitlines():
        job, state, start, end, node, elapsed = line.split("|")[:6]
        result[job] = {
            "state": state.split()[0].rstrip("+"),
            "start": start,
            "end": end,
            "node": node,
            "elapsed": elapsed,
        }
    return result


def quarantine_locks(root: Path, state: dict, records: dict) -> None:
    """Retain stale evidence only when a registered terminal allocation proves ownership."""
    for lock in (root / "backfill/results").glob("shard-*/.writer-lock"):
        index = int(lock.parent.name.removeprefix("shard-"))
        owner = json.loads((lock / "owner.json").read_text())
        task = index // 16
        proven = None
        for entry in state["writers"]:
            if task not in entry["tasks"]:
                continue
            job = f"{entry['job']}_{task}"
            record = records.get(job, {})
            if record.get("state") not in TERMINAL:
                continue
            if owner["host"].split(".")[0] != record.get("node", "").split(".")[0]:
                continue
            try:
                start = datetime.fromisoformat(record["start"] + "+00:00").timestamp()
                end = datetime.fromisoformat(record["end"] + "+00:00").timestamp()
            except ValueError:
                continue
            if start - 60 <= owner["started_UTC_epoch"] <= end + 60:
                proven = job
                break
        if proven is None:
            raise ValueError(f"cannot establish terminal owner of writer lock: {lock}")
        destination = root / "backfill/automation/locks"
        destination.mkdir(exist_ok=True)
        lock.rename(destination / f"{lock.parent.name}-{proven}-{time.time_ns()}")


def find_job(name: str) -> str | None:
    # Check the live queue too: Slurm accounting can lag a successful sbatch.
    queued = command("squeue", "-h", "-r", "-u", os.environ.get("USER", "wietze"), "-o", "%i|%j")
    existing = command(
        "sacct", "-X", "-n", "-P", "-S", "2026-10-15", "--name=" + name, "-o", "JobID,JobName%100"
    )
    found = {
        line.split("|")[0].split("_")[0]
        for line in (queued + "\n" + existing).splitlines()
        if len(line.split("|")) >= 2 and line.split("|")[1] == name
    }
    if len(found) > 1:
        raise ValueError(f"multiple jobs already exist for submission {name}: {found}")
    return found.pop() if found else None


def submit(
    config: dict,
    name: str,
    script: str,
    args: list[str],
    *,
    dependency: list[str] | None = None,
    tasks: list[int] | None = None,
    minutes: int = 60,
    delay: bool = False,
) -> str:
    """Unique job names recover a submission whose ID wasn't persisted before interruption."""
    found = find_job(name)
    if found:
        return found
    root = Path(config["root"])
    flags = [
        "sbatch",
        "--parsable",
        "--job-name=" + name,
        "--account=" + (config["gpu_account"] if tasks is not None else config["cpu_account"]),
        "--time=" + f"{minutes // 60:02d}:{minutes % 60:02d}:00",
        "--output=" + str(root / "backfill/automation" / (name + "-%A_%a.out")),
    ]
    if tasks is not None:
        flags += [
            "--array=" + ",".join(map(str, tasks)) + "%8",
            "--gpus-per-node=h100:1",
            "--cpus-per-task=8",
            "--mem=32G",
            "--export=ALL,PIP_CONSTRAINT="
            + str(root / "backfill/automation/encoder-constraints.txt"),
        ]
    else:
        flags += ["--cpus-per-task=2", "--mem=16G"]
    if dependency:
        flags += ["--dependency=afterany:" + ":".join(dependency)]
    if delay:
        flags += ["--begin=now+10minutes"]
    raw = command(*flags, script, *args).split(";")[0]
    if not raw.isdecimal():
        raise ValueError(f"invalid sbatch response: {raw!r}")
    return raw


def active_writers(state: dict) -> list[str]:
    known = {entry["job"] for entry in state["writers"]}
    active = set()
    rows = command("squeue", "-h", "-r", "-u", os.environ.get("USER", "wietze"), "-o", "%i|%j")
    for line in rows.splitlines():
        job, name = line.split("|")
        parent = job.split("_")[0]
        if parent in known:
            active.add(parent)
        elif name == "what-to-id-backfill" or name.startswith("wtid-auto-retry-"):
            raise ValueError(f"unregistered possible writer is active: {job} {name}")
    return sorted(active)


def next_controller(
    config: dict, state: dict, directory: Path, dependencies: list[str], *, delay: bool = False
) -> str:
    generation = state.get("controller_generation", 0) + 1
    name = f"wtid-auto-control-{config['token']}-{generation}"
    job = submit(
        config,
        name,
        str(directory / "bulk_autocomplete_drac.sbatch"),
        [config["root"]],
        dependency=dependencies,
        delay=delay,
    )
    backup = submit(
        config,
        name + "-watch",
        str(directory / "bulk_autocomplete_drac.sbatch"),
        [config["root"]],
        dependency=[job],
        delay=True,
    )
    state["controller_generation"] = generation
    state.setdefault("controllers", []).append(job)
    state.setdefault("watchdogs", []).append(backup)
    return job


def run(root: Path) -> dict:
    from what_to_id.bulk_completion import audit, finalize
    from what_to_id.bulk_restage import restage_transient

    directory = root / "backfill/automation"
    config = json.loads((directory / "config.json").read_text())
    state_path = directory / "state.json"
    with (directory / "controller.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = json.loads(state_path.read_text())
        try:
            if state.get("status") in {"complete", "complete_with_unavailable_photos"}:
                return state
            if config.get("require_preflight"):
                receipt = directory / "preflight.json"
                if (
                    not receipt.is_file()
                    or json.loads(receipt.read_text()).get("status") != "passes"
                ):
                    raise ValueError("CPU preflight did not pass; inspect the preflight job log")
            # A prequeued watchdog exits when its primary has durable follow-through.
            successor = state.get("next_controller")
            current = os.environ.get("SLURM_JOB_ID")
            if successor and successor != current:
                queued = command("squeue", "-h", "-u", os.environ.get("USER", "wietze"), "-o", "%i")
                if successor in {job.split("_")[0] for job in queued.splitlines()}:
                    return state
            intent = state.get("submission_intent")
            if intent:
                recovered = find_job(intent["name"])
                if not recovered:
                    raise OSError("submission outcome uncertain; deferring reconciliation")
                if not any(entry["job"] == recovered for entry in state["writers"]):
                    state["writers"].append({"job": recovered, "tasks": intent["tasks"]})
                state["attempt"] = intent["attempt"]
                state.pop("submission_intent")
                save(state_path, state)
            active = active_writers(state)
            if active:
                state["status"] = "waiting_for_writers"
                state["next_controller"] = next_controller(config, state, directory, active)
                save(state_path, state)
                return state
            records = accounting([entry["job"] for entry in state["writers"]])
            quarantine_locks(root, state, records)
            manifest = root / "bulk-inputs/manifest.json"
            photos = root / "backfill/photos"
            # The helper persists its own receipt, bounding HTTP retries across controllers.
            receipt = restage_transient(manifest, photos, Path(os.environ["SLURM_TMPDIR"]))
            state["photo_recovery"] = receipt
            report = audit(
                manifest, root / "backfill/results", photos, root / "backfill/src/what_to_id"
            )
            save(directory / "audit.json", report)
            if report["fatal_errors"]:
                raise ValueError("; ".join(report["fatal_errors"][:10]))
            retry = report["retry_tasks"]
            if retry:
                attempt = state.get("attempt", 0) + 1
                if attempt > config.get("max_attempts", 3):
                    raise ValueError(f"recovery exhausted; unfinished tasks: {retry}")
                # Never fan out a failing environment that hasn't produced validated vectors.
                if not report["encoded_count"]:
                    retry = retry[:1]
                elapsed = records.get(config["original_array"] + "_0", {}).get("elapsed", "0")
                base = max(30, 5 * math.ceil((2 * int(elapsed) / 60 + 5) / 5))
                minutes = min(180, base * 2 ** (attempt - 1))
                name = f"wtid-auto-retry-{config['token']}-{attempt}"
                state["submission_intent"] = {"name": name, "tasks": retry, "attempt": attempt}
                save(state_path, state)
                job = submit(
                    config,
                    name,
                    str(root / "slurm/bulk_array_drac.sbatch"),
                    [str(root / "backfill"), str(manifest), str(root / "model"), "16"],
                    tasks=retry,
                    minutes=minutes,
                )
                state["attempt"] = attempt
                state["writers"].append({"job": job, "tasks": retry})
                state.pop("submission_intent")
                state["status"] = "retrying"
                save(state_path, state)
                state["next_controller"] = next_controller(config, state, directory, [job])
                save(state_path, state)
                return state
            result = finalize(
                manifest,
                root / "backfill/results",
                photos,
                root / "backfill/src/what_to_id",
                Path(config["destination"]),
                reuse_dir=directory / "reuse",
                current_reuse_csv=directory / "inputs/current-reuse.csv",
                prior_pool_csv=directory / "inputs/prior-pool.csv",
                integrity_path=directory / "inputs/cache-integrity.json",
                full_ids_csv=directory / "inputs/full-ids.csv",
            )
            state["status"] = result["status"]
            state["completion"] = result
            state["finished_UTC_epoch"] = time.time()
            save(state_path, state)
            return state
        except (OSError, subprocess.SubprocessError) as error:
            failures = state.get("controller_failures", 0) + 1
            state["controller_failures"] = failures
            state["error"] = f"{type(error).__name__}: {error}"
            state["status"] = "blocked"
            save(state_path, state)
            if failures <= 3:
                dependencies = [entry["job"] for entry in state["writers"]]
                state["next_controller"] = next_controller(
                    config,
                    state,
                    directory,
                    dependencies,
                    delay=True,
                )
                state["status"] = "retrying_controller"
                save(state_path, state)
                return state
            raise
        except Exception as error:
            state["status"] = "blocked"
            state["error"] = f"{type(error).__name__}: {error}"
            save(state_path, state)
            raise


def main() -> None:
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.root), sort_keys=True))


if __name__ == "__main__":
    main()
