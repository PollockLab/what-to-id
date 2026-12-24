"""The national leavers log: which records it names, how a run stops and carries on, what a failed
request leaves, and map.yml's job that runs it."""

import json
from pathlib import Path

import pandas as pd
import pytest
import requests

from what_to_id.inat import PER_PAGE, TIMEOUT
from what_to_id.left_sync import sync_left
from what_to_id.map_projects import Paced

from .conftest import make_pool
from .test_inat import _obs

ROOT = Path(__file__).parents[1]
T1, T2, T3 = "2026-12-10T00:00:00+00:00", "2026-12-11T00:00:00+00:00", "2026-12-12T00:00:00+00:00"


class _Resp:
    status_code, headers = 200, {}

    def __init__(self, results):
        self.results = results

    def raise_for_status(self):
        pass

    def json(self):
        return {"results": self.results}


class _Api:
    """iNaturalist's answer to the changed-records query over ``records``; ``down`` fails it."""

    def __init__(self, records):
        self.records, self.calls, self.down, self.fail_at = list(records), [], False, 0

    def get(self, url, params=None, timeout=None):
        self.calls.append(dict(params))
        if self.down or 0 < self.fail_at <= len(self.calls):
            raise requests.ConnectionError
        since, below = pd.Timestamp(params["updated_since"]), params.get("id_below", 10**9)
        hits = [
            o for o in self.records if o["id"] < below and pd.Timestamp(o["updated_at"]) >= since
        ]
        return _Resp(sorted(hits, key=lambda o: -o["id"])[:PER_PAGE])


def _rec(i, grade, updated=T1, **over):
    return _obs(i, quality_grade=grade, updated_at=updated, **over)


def _run(tmp_path, api, budget=None):
    pool = tmp_path / "pool.parquet"
    if not pool.exists():
        make_pool(600).to_parquet(pool, index=False)  # ids 1000 to 1599
    paced = Paced(api, 0, budget, sleep=lambda s: None)
    files = tmp_path / "resolved-ca.parquet", tmp_path / "sync-ca.json"
    got = sync_left(pool, *files, since="2026-12-08", d1="1900-01-01", session=paced)
    return got, pd.read_parquet(files[0]), json.loads(files[1].read_text())


def test_the_first_run_asks_from_the_start_date_and_logs_the_pool_records_that_left(
    tmp_path, capsys
):
    api = _Api(
        [
            _rec(1000, "research"),
            _rec(1001, "casual"),
            _rec(1002, "needs_id", photos=[]),
            _rec(1003, "needs_id", updated=T2),  # still needs an ID
            _rec(5, "research"),  # never in the pool
        ]
    )
    got, log, state = _run(tmp_path, api)
    assert dict(zip(log["id"], log["reason"], strict=True)) == {1000: 1, 1001: 2, 1002: 3}
    assert {"left", "photo_url", "taxon_id"} <= set(log.columns)
    assert api.calls[0]["updated_since"].startswith("2026-12-07T22:00")  # the two hours' overlap
    assert state["since"] == T2 and "resume" not in state and state["calls"] == 1
    assert got["logged"] == {"research": 1, "casual": 1, "needs_id": 1} and got["log_rows"] == 3
    assert "1 calls" in capsys.readouterr().out
    assert pd.read_parquet(tmp_path / "pool.parquet").equals(make_pool(600))  # only read


def test_the_next_run_asks_from_the_saved_time_and_no_row_expires(tmp_path):
    api = _Api([_rec(1000, "research"), _rec(1001, "research")])
    _run(tmp_path, api)
    path = tmp_path / "resolved-ca.parquet"
    old = pd.read_parquet(path).assign(left=pd.Timestamp("2026-01-01", tz="UTC"))
    old.to_parquet(path, index=False)  # far past the 60 days BC's log keeps
    # 1001 needs an ID again, 1002 left; 1000 was not updated, so iNaturalist does not list it
    api.records = [_rec(1001, "needs_id", T3), _rec(1002, "research", T3), _rec(1000, "research")]
    api.records[2]["updated_at"] = "2026-12-01T00:00:00+00:00"
    got, log, state = _run(tmp_path, api)
    assert api.calls[-1]["updated_since"].startswith("2026-12-09T22:00")
    assert sorted(log["id"]) == [1000, 1002] and state["since"] == T3
    assert got["logged"] == {"research": 1}


def test_a_run_out_of_requests_saves_its_place_and_the_next_carries_on(tmp_path, capsys):
    # the first page read holds the newest ids; the rest were updated later, T2
    records = [_rec(i, "research", T1 if i >= 1250 else T2) for i in range(1000, 1450)]
    api = _Api(records)
    got, log, state = _run(tmp_path, api, budget=1)
    assert sorted(log["id"]) == list(range(1250, 1450))
    assert state["since"] == "2026-12-08" and state["resume"] == {"id_below": 1250, "newest": T1}
    assert "stopped" in capsys.readouterr().out and "requests are spent" in state["stopped"]
    got, log, state = _run(tmp_path, api, budget=1)
    assert sorted(log["id"]) == list(range(1050, 1450)) and state["resume"]["id_below"] == 1050
    assert api.calls[-1]["id_below"] == 1250 and state["resume"]["newest"] == T1
    got, log, state = _run(tmp_path, api)
    assert sorted(log["id"]) == list(range(1000, 1450)) and "resume" not in state
    # the first stretch's newest update: a record of it updated while the walk waited is asked again
    assert state["since"] == T1 and state["stopped"] is None


def test_a_failed_request_leaves_the_log_and_the_cursor_as_they_were(tmp_path):
    api = _Api([_rec(i, "research") for i in range(1000, 1450)])
    _run(tmp_path, api, budget=1)
    files = [tmp_path / "resolved-ca.parquet", tmp_path / "sync-ca.json"]
    before = [f.read_bytes() for f in files]
    api.down = True
    with pytest.raises(requests.ConnectionError):
        _run(tmp_path, api)
    assert [f.read_bytes() for f in files] == before
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "pool.parquet",
        "resolved-ca.parquet",
        "sync-ca.json",
    ]


def test_a_request_that_fails_mid_run_keeps_the_pages_already_read(tmp_path):
    api = _Api([_rec(i, "research") for i in range(1000, 1450)])
    api.fail_at = 2
    got, log, state = _run(tmp_path, api)
    assert sorted(log["id"]) == list(range(1250, 1450)) and state["resume"]["id_below"] == 1250
    assert "a request failed" in state["stopped"] and state["since"] == "2026-12-08"
    api.fail_at = 0
    got, log, state = _run(tmp_path, api)
    assert sorted(log["id"]) == list(range(1000, 1450)) and "resume" not in state


def test_a_cursor_without_its_log_starts_over(tmp_path):
    api = _Api([_rec(1000, "research")])
    _run(tmp_path, api)
    (tmp_path / "resolved-ca.parquet").unlink()
    _, log, _ = _run(tmp_path, api)
    assert api.calls[-1]["updated_since"].startswith("2026-12-07T22:00") and list(log["id"]) == [
        1000
    ]


def test_map_yml_runs_the_national_sync_only_when_asked_and_apart_from_the_study():
    yaml = pytest.importorskip("yaml")
    workflows = ROOT / ".github/workflows"
    doc = yaml.safe_load((workflows / "map.yml").read_text())
    job = doc["jobs"]["canada-sync"]
    cond = " ".join(job["if"].split())
    assert "inputs.sync == true" in cond and "vars.CANADA_SYNC == '1' && (" in cond
    assert doc[True]["workflow_dispatch"]["inputs"]["sync"]["default"] is False
    # it cannot fail the run, and refresh waits for canada-map alone
    assert job["continue-on-error"] is True and "needs" not in job
    steps = {s.get("name"): s for s in job["steps"]}
    step = steps["Log the records that left needs-ID"]
    run = " ".join(step["run"].split())
    assert "what_to_id.left_sync" in run and "--sleep 4 " in run and '--budget "$CALLS"' in run
    assert step["env"]["WHAT_TO_ID_PLACE_ID"] == "6712"
    assert step["env"]["SINCE"].endswith("|| '2026-12-08' }}")
    assert step["env"]["CALLS"].endswith("|| '6000' }}")
    # no request starts after the deadline; the last can take TIMEOUT, and a quarter of an hour is
    # left for the set-up, the seed and the uploads
    deadline = int(run.split("--deadline ")[1].split()[0])
    assert deadline + TIMEOUT + 900 <= job["timeout-minutes"] * 60
    # the study's pool is read and never written: the only uploads are the log and its cursor
    text = json.dumps(job)
    assert (
        text.count("gh release upload") == 1 and "for f in resolved-ca.parquet sync-ca.json" in run
    )
    assert 'gh release upload "$STATE_TAG" "state-ca/$f"' in run
    assert doc["env"]["STATE_TAG"] == "map-state"
    for reader in (
        workflows / "daily-ca.yml",
        workflows / "atlas-ca.yml",
        ROOT / "scripts/daily.sh",
    ):
        assert "resolved-ca" not in reader.read_text() and "sync-ca" not in reader.read_text()
    # the build drops what both logs name, with or without the sync
    seed = next(
        s for s in doc["jobs"]["canada-map"]["steps"] if s.get("name") == "Seed the national pool"
    )
    assert "--left state-ca/bc/resolved.parquet --left state-ca/resolved-ca.parquet" in seed["run"]
