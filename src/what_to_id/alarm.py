"""One GitHub issue that is open while a nightly job is broken or the live site is stale.

python -m what_to_id.alarm --repo OWNER/REPO --site URL [--mirror OWNER/DATASET] [--assign LOGIN]

Every run works the whole state out again, so a missed run loses nothing: the issue opens at the
first problem, gets a comment when the problems change, and closes once there are none.
"""

import argparse
import json
import subprocess
import time
import urllib.request
from datetime import datetime
from email.utils import parsedate_to_datetime

TITLE = "Nightly jobs need attention"
NIGHTLY = ("daily", "daily-ca", "atlas-ca", "map", "blitz", "network")
WEEKLY = ("reference",)
STALE_H = 48
WEEKLY_STALE_H = 192
# A run that never started its work says nothing about the job: map is skipped after a failed daily.
NO_VERDICT = ("skipped", "cancelled", "neutral", "action_required", "stale")


def hours(now: float, stamp: str) -> float:
    return (now - datetime.fromisoformat(stamp).timestamp()) / 3600


def job_problem(name: str, runs: list[dict], now: float, stale_h: int = STALE_H) -> str | None:
    """What is wrong with one workflow, from its completed runs on main, newest first."""
    runs = [r for r in runs if r["conclusion"] not in NO_VERDICT]
    good = next((r for r in runs if r["conclusion"] == "success"), None)
    last = f"last good run {good['createdAt'][:16]}Z" if good else "no good run in the list"
    if runs and runs[0]["conclusion"] != "success":
        return f"`{name}` failed: {runs[0]['url']} ({last})"
    if not good or hours(now, good["createdAt"]) > stale_h:
        return f"`{name}` has not run for over {stale_h} hours ({last})"
    return None


def site_problems(site: str, mirror: str, now: float, opener=urllib.request.urlopen) -> list[str]:
    try:
        with opener(site, timeout=60) as r:
            built, page = parsedate_to_datetime(r.headers["Last-Modified"]), r.read().decode()
    except (OSError, TypeError, ValueError) as e:
        return [f"{site} could not be read: {type(e).__name__}"]
    out = []
    if now - built.timestamp() > STALE_H * 3600:
        out.append(f"{site} was last published {built:%Y-%m-%d %H:%M}Z, over {STALE_H} hours ago")
    if mirror and f"/datasets/{mirror}/" not in page:
        out.append(f"{site} does not use the data mirror, so all downloads count for GitHub Pages")
    return out


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def report(problems: list[str], repo: str, assign: str, run=gh) -> str:
    """Open, update or close the one issue; returns what it did."""
    at = ("-R", repo)
    # Only this workflow's own issue: anybody can open one with the same title here.
    # Not `gh issue list --app`: it finds none of these, so every run would open another.
    query = "state=open&creator=github-actions%5Bbot%5D&per_page=100"
    found = [
        i for i in json.loads(run("api", f"repos/{repo}/issues?{query}")) if i["title"] == TITLE
    ]
    issue = found[0] if found else None
    body = "\n".join(f"- {p}" for p in problems)
    if not problems:
        if not issue:
            return "all well"
        for i in found:
            run("issue", "close", str(i["number"]), *at, "--comment", "All jobs are well again.")
        return "closed"
    if not issue:
        url = run("issue", "create", *at, "--title", TITLE, "--body", body).strip()
        if assign:
            try:
                run("issue", "edit", url, "--add-assignee", assign)
            except subprocess.CalledProcessError:
                print(f"::warning::could not assign {assign}")
        return "opened"
    if (issue["body"] or "").replace("\r\n", "\n").strip() == body:
        return "unchanged"
    run("issue", "edit", str(issue["number"]), *at, "--body", body)
    run("issue", "comment", str(issue["number"]), *at, "--body", body)
    return "updated"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--site", required=True)
    ap.add_argument("--mirror", default="", help="the dataset the pages should name, if any")
    ap.add_argument("--assign", default="", help="who to assign a new issue to")
    ap.add_argument("--dry-run", action="store_true", help="only print the problems")
    a = ap.parse_args(argv)
    now, problems = time.time(), []
    jobs = [(n, STALE_H) for n in NIGHTLY] + [(n, WEEKLY_STALE_H) for n in WEEKLY]
    for name, stale_h in jobs:
        flags = ("-R", a.repo, "-w", f"{name}.yml", "-b", "main", "-s", "completed", "-L", "20")
        try:
            runs = json.loads(gh("run", "list", *flags, "--json", "conclusion,createdAt,url"))
        except (subprocess.CalledProcessError, ValueError) as e:
            problems.append(f"`{name}` could not be checked: {type(e).__name__}")
            continue
        problems += filter(None, [job_problem(name, runs, now, stale_h)])
    problems += site_problems(a.site, a.mirror, now)
    print("\n".join(problems) or "no problems")
    if not a.dry_run:
        print(report(problems, a.repo, a.assign))


if __name__ == "__main__":
    main()
