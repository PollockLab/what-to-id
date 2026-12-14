"""Did a campaign's IDs come out of its participants' other ID work? Public API, no token.

For each participant and each of several equal windows (the campaign window, the ones before it
and one after), count their IDs for others everywhere and their IDs for others on the
campaign's records (those matching --campaign, e.g. place_id=7085). Other work is the first
minus the second. If the campaign moved IDs, other work in the campaign window falls below the
other windows.

Usage: python scripts/other_work.py USERS.txt START DAYS OUT.csv [--before 10] [--campaign k=v ...]
       python scripts/other_work.py --summary OUT.csv START
USERS.txt holds one user id per line (# comments allowed). The API drops a filter it does not
know without an error: place_id and taxon_id work on this endpoint, project_id does not. One
request a second, two per user and window; rerun to resume. Counts are as the API returns them
on the day of the pull.
"""

import argparse
import csv
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

API = "https://api.inaturalist.org/v1/identifications"
FIELDS = ["user_id", "start", "all", "campaign"]


def windows(start, days, before):
    return [start + timedelta(days=days * k) for k in range(-before, 2)]


def count(session, user, start, days, extra):
    end = start + timedelta(days=days - 1)
    params = {"user_id": user, "own_observation": "false", "current": "any", "per_page": 0}
    params |= {"d1": f"{start}T00:00:00Z", "d2": f"{end}T23:59:59Z"} | extra
    for wait in (0, 10, 60, 180):
        time.sleep(1 + wait)
        r = session.get(API, params=params, timeout=60)
        if r.status_code not in (429, 500, 502, 503, 504):
            break
    r.raise_for_status()
    return r.json()["total_results"]


def pull(users, start, days, before, campaign, out):
    done = set()
    if out.exists():
        done = {(int(r["user_id"]), r["start"]) for r in csv.DictReader(out.open())}
    session = requests.Session()
    session.headers["User-Agent"] = "what-to-id other_work.py"
    with out.open("a", newline="") as f:
        w = csv.writer(f)
        if not done:
            w.writerow(FIELDS)
        for u in users:
            for s in windows(start, days, before):
                if (u, s.isoformat()) in done:
                    continue
                n_all = count(session, u, s, days, {})
                w.writerow([u, s, n_all, count(session, u, s, days, campaign) if campaign else 0])
                f.flush()


def summary(table, start):
    """Window totals, and each person's other work in the campaign window against their own."""
    t = table.assign(other=table["all"] - table["campaign"])
    if (t.other < 0).any():
        raise ValueError("campaign count above the count of all IDs: the two filters disagree")
    if t["all"].sum() > 0 and (t.other == 0).all():
        raise ValueError("campaign count equals all IDs in every row: the API dropped the filter")
    tot = t.groupby("start")[["all", "campaign", "other"]].sum()
    if start not in tot.index:
        raise ValueError(f"no window starts on {start}")
    rest = tot.other.drop(start)
    wide = t.pivot(index="user_id", columns="start", values="other")
    usual = wide.drop(columns=start).median(axis=1)
    short = (usual - wide[start]).clip(lower=0)
    made = t[t.start == start].set_index("user_id").campaign
    return {
        "windows": tot,
        "campaign_ids": int(tot.campaign[start]),
        "other_in_window": int(tot.other[start]),
        "other_elsewhere": (int(rest.min()), float(rest.median()), int(rest.max())),
        "below_usual": int((short > 0).sum()),
        "people": len(wide),
        # each person's shortfall against their own median window, capped at their campaign IDs
        "moved_at_most": float(short.clip(upper=made.reindex(short.index)).sum()),
    }


def _selfcheck():
    days = [f"2024-01-{d:02d}" for d in (1, 8, 15, 22)]
    rows = [(u, d, 100, 0) for u in (1, 2) for d in days[:3]]
    rows += [(1, days[3], 130, 50), (2, days[3], 150, 50)]  # user 1 moves 20 of 50, user 2 none
    s = summary(pd.DataFrame(rows, columns=FIELDS), days[3])
    assert (s["campaign_ids"], s["other_in_window"]) == (100, 180), s
    assert s["other_elsewhere"] == (200, 200.0, 200), s
    assert (s["below_usual"], s["people"], s["moved_at_most"]) == (1, 2, 20.0), s
    assert [w.isoformat() for w in windows(date(2024, 1, 22), 7, 3)][0] == "2024-01-01"
    print("selfcheck ok")


def main(argv=None):
    if (argv or sys.argv[1:])[:1] == ["--selfcheck"]:
        return _selfcheck()
    if (argv or sys.argv[1:])[:1] == ["--summary"]:
        path, start = (argv or sys.argv[1:])[1:3]
        s = summary(pd.read_csv(path), start)
        print(s.pop("windows").to_string())
        lo, mid, hi = s["other_elsewhere"]
        print(f"campaign IDs {s['campaign_ids']}")
        print(f"other work in the campaign window {s['other_in_window']}")
        print(f"other work in the other windows: {lo} to {hi}, median {mid:.0f}")
        print(f"{s['below_usual']} of {s['people']} people below their own median window")
        print(f"IDs moved at most, summed per person: {s['moved_at_most']:.0f}")
        return 0
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("users", type=Path)
    ap.add_argument("start", type=date.fromisoformat)
    ap.add_argument("days", type=int)
    ap.add_argument("out", type=Path)
    ap.add_argument("--before", type=int, default=10, help="windows before the campaign window")
    ap.add_argument("--campaign", nargs="*", default=[], metavar="K=V", help="API filters")
    a = ap.parse_args(argv)
    users = [int(x) for x in a.users.read_text().split("\n") if x.strip() and x[0] != "#"]
    if not users or a.days < 1 or a.before < 1:
        ap.error("need at least one user, one day and one window before")
    pull(users, a.start, a.days, a.before, dict(kv.split("=", 1) for kv in a.campaign), a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
