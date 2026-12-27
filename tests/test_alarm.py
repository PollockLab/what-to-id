"""The nightly alarm: which runs count as broken, and one issue opened, updated and closed."""

import io
import json
import subprocess
from datetime import UTC, datetime, timedelta
from email.message import Message
from email.utils import format_datetime
from pathlib import Path

import pytest

from what_to_id import alarm

NOW = datetime(2027, 1, 15, 12, tzinfo=UTC)


def run(conclusion, hours_ago):
    at = (NOW - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"conclusion": conclusion, "createdAt": at, "url": f"https://x/{conclusion}{hours_ago}"}


@pytest.mark.parametrize(
    "runs, says",
    [
        ([run("success", 5), run("failure", 29)], None),
        ([run("failure", 5), run("success", 29)], "failed: https://x/failure5"),
        ([run("timed_out", 5)], "no good run"),
        ([run("startup_failure", 5), run("success", 29)], "failed"),
        # map is skipped after a failed daily, and a newer build cancels a waiting one.
        ([run("skipped", 1), run("cancelled", 2), run("success", 20)], None),
        ([run("skipped", 1), run("failure", 2), run("success", 20)], "failed"),
        ([run("success", 47)], None),
        ([run("success", 49)], "not run for over 48 hours"),
        ([], "not run for over 48 hours"),
    ],
)
def test_job_problem(runs, says):
    got = alarm.job_problem("map", runs, NOW.timestamp())
    assert got is None if says is None else says in got


def page(body, hours_ago):
    r = io.BytesIO(body.encode())
    r.headers = Message()
    if hours_ago is not None:
        r.headers["Last-Modified"] = format_datetime(NOW - timedelta(hours=hours_ago), usegmt=True)
    return lambda url, timeout: r


def test_site_problems():
    def ask(opener, mirror=""):
        return alarm.site_problems("https://s/", mirror, NOW.timestamp(), opener)

    on = "https://huggingface.co/datasets/o/d/resolve/main/"
    assert ask(page("", 47)) == []
    assert "over 48 hours ago" in ask(page("", 49))[0]
    assert ask(page(on, 1), "o/d") == []
    assert "does not use the data mirror" in ask(page("", 1), "o/d")[0]
    assert "could not be read" in ask(page("", None))[0]

    def down(url, timeout):
        raise OSError

    assert ask(down) == ["https://s/ could not be read: OSError"]


class Hub:
    """The few `gh` commands the alarm uses, on one made-up repository."""

    def __init__(self, assignable=True):
        self.open, self.log, self.assignable = [], [], assignable

    def __call__(self, what, verb, *args):
        if what == "api":
            assert verb.startswith("repos/o/r/issues?state=open&creator=github-actions%5Bbot%5D")
            self.log.append("list")
            return json.dumps(self.open)
        self.log.append(verb)
        body = args[args.index("--body") + 1] if "--body" in args else None
        if verb == "create":
            self.open.append({"number": 7, "title": alarm.TITLE, "body": body})
            return "https://x/issues/7\n"
        if verb == "close":
            self.open = [i for i in self.open if str(i["number"]) != args[0]]
        if "--add-assignee" in args and not self.assignable:
            raise subprocess.CalledProcessError(1, "gh")
        if verb == "edit" and body:
            self.open[0]["body"] = body
        return ""


@pytest.mark.parametrize("assignable", [True, False])
def test_one_issue_from_first_failure_to_recovery(assignable):
    hub = Hub(assignable)

    def report(*problems):
        hub.log.clear()
        return alarm.report(list(problems), "o/r", "someone", hub)

    assert report() == "all well"
    assert report("map failed") == "opened"
    assert report("map failed") == "unchanged" and hub.log == ["list"]
    assert report("map failed", "daily failed") == "updated"
    assert hub.log == ["list", "edit", "comment"] and len(hub.open) == 1
    hub.open[0]["body"] = None  # what the API gives for an emptied issue
    assert report("map failed") == "updated"
    hub.open.append({**hub.open[0], "number": 8})  # a second one is closed too
    hub.open.append({"number": 9, "title": "Another issue", "body": ""})
    assert report() == "closed" and [i["number"] for i in hub.open] == [9]


def test_the_workflow_watches_every_job_it_judges():
    yaml = pytest.importorskip("yaml")
    flow = yaml.safe_load(Path(".github/workflows/alarm.yml").read_text())
    # YAML 1.1 reads the key `on` as true.
    assert sorted(flow[True]["workflow_run"]["workflows"]) == sorted(alarm.NIGHTLY + alarm.WEEKLY)


def test_weekly_job_uses_weekly_staleness_window():
    assert (
        alarm.job_problem("reference", [run("success", 190)], NOW.timestamp(), alarm.WEEKLY_STALE_H)
        is None
    )
    got = alarm.job_problem(
        "reference", [run("success", 193)], NOW.timestamp(), alarm.WEEKLY_STALE_H
    )
    assert got is not None and "over 192 hours" in got


def test_one_gh_error_does_not_stop_checking_other_jobs_or_site(monkeypatch, capsys):
    def flaky(*args):
        wf = args[args.index("-w") + 1]
        if wf == "daily.yml":
            raise subprocess.CalledProcessError(1, "gh")
        if wf == "map.yml":
            return json.dumps([run("failure", 2), run("success", 26)])
        return json.dumps([run("success", 2)])

    monkeypatch.setattr(alarm, "gh", flaky)
    monkeypatch.setattr(alarm.time, "time", NOW.timestamp)
    monkeypatch.setattr(
        alarm, "site_problems", lambda site, mirror, now: ["https://s/ could not be read: OSError"]
    )
    alarm.main(["--repo", "o/r", "--site", "https://s/", "--dry-run"])
    out = capsys.readouterr().out
    assert "`daily` could not be checked" in out
    assert "`map` failed" in out
    assert "https://s/ could not be read: OSError" in out
