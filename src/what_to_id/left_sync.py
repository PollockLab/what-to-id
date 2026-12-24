"""Log the records of a pool that left needs-ID, for a pool no sync keeps current.

The national map pool is seeded again on every build (scripts/seed_map_pool.py) and nothing
reconciles it, so it keeps records that were identified since. This asks iNaturalist, as
``pool_state sync`` does, for every record of the place (WHAT_TO_ID_PLACE_ID) updated since the
last run, and adds those of the pool that no longer need an ID to a leavers log with
resolved.parquet's columns (map_resolved), which the next seed drops (``--left``). The pool is
only read.

Unlike BC's log this one never expires: nothing else takes a record out of the seeded pool, so an
expired row would bring its record back. A row goes only when iNaturalist lists its record as
needing an ID again.

The requests are Paced (map_projects). When the run's requests or seconds are spent, it logs what
the pages it read hold and saves ``resume`` in the state: the id the walk reached, and the newest
update of the walk's first stretch, which is the next ``since`` once the walk is done, so a record
updated while the walk waited is asked for again. The next run carries on from that id with the
same ``since``. A request that fails after a page was read ends the run the same
way; one that fails before any page leaves the log and the state as they were. A state
without its log starts over from ``--since``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
import requests

from what_to_id.inat import PER_PAGE, make_session
from what_to_id.inat_sync import changed_pages, sort_page
from what_to_id.map_projects import Paced, Stop
from what_to_id.map_resolved import REASON, UNKNOWN, append_log, left_rows
from what_to_id.pool_state import DEFAULT_D1, SYNC_OVERLAP_HOURS, _write_state

KEEP_DAYS = 36500  # never, see above
NAMES = {**{code: grade for grade, code in REASON.items()}, UNKNOWN: "unknown"}


def sync_left(
    pool: Path,
    log: Path,
    state: Path,
    *,
    since: str,
    d1: str,
    session: Paced,
    overlap_hours: float = SYNC_OVERLAP_HOURS,
) -> dict:
    """Add the records of ``pool`` that left needs-ID since the last run to ``log``; the state."""
    saved = json.loads(state.read_text()) if state.exists() and log.exists() else {}
    since = saved.get("since") or since
    resume = saved.get("resume") or {}
    start = pd.Timestamp(since)
    if start.tzinfo is None:
        start = start.tz_localize("UTC")
    # iNaturalist's search index lags its edits, so ask again for the last few hours
    start -= pd.Timedelta(hours=overlap_hours)
    back: list[dict] = []
    gone: dict[int, str] = {}
    newest, below, why, pages = None, resume.get("id_below"), None, 0
    try:
        for res in changed_pages(start, d1=d1, session=session, sleep=0, id_below=below):
            newest = sort_page(res, back, gone, newest)
            below = res[-1]["id"] if len(res) == PER_PAGE else None
            pages += 1
    except Stop as e:
        why = str(e)
    except requests.RequestException as e:
        if not pages:
            raise  # nothing read: the job fails, and its warning shows
        why = f"a request failed: {e!r}"  # the pages read so far are kept
        print(f"::warning::the national sync stopped early, {why}")
    newest = resume.get("newest") or (newest and newest.isoformat())
    now = pd.Timestamp.now(tz="UTC")
    # the pool's rows for the ids that left; -1 is no record's id, so no id reads no row
    before = pd.read_parquet(pool, filters=[("id", "in", sorted(gone) or [-1])])
    rows = left_rows(before, before.iloc[:0], gone, now)
    had = pd.read_parquet(log, columns=["id"])["id"] if log.exists() else pd.Series(dtype="int64")
    reopened = pd.Series([r["id"] for r in back], dtype="int64")
    out = append_log(log, rows, reopened, now, KEEP_DAYS)
    tmp = log.with_name(log.name + ".tmp")
    out.to_parquet(tmp, index=False)
    ids = pd.read_parquet(tmp, columns=["id"])["id"]
    lost = int((~had.isin(ids) & ~had.isin(reopened)).sum())
    if ids.duplicated().any() or lost:
        tmp.unlink()
        raise SystemExit(f"the new log repeats an id or loses {lost} records; nothing is saved")
    tmp.replace(log)
    new = rows.loc[~rows["id"].isin(had), "reason"].value_counts().sort_index()
    result = {
        "since": since if why else newest or since,
        **({"resume": {"id_below": int(below), "newest": newest}} if why and below else {}),
        "ran_at": now.isoformat(),
        "asked_from": start.isoformat(),
        "calls": session.used,
        "stopped": why,
        "logged": {NAMES[int(code)]: int(n) for code, n in new.items()},
        "log_rows": len(out),
    }
    _write_state(state, result)
    end = f"stopped ({why}), the next run carries on below id {below}" if why else "up to date"
    print(
        f"left sync: {session.used} calls, logged {result['logged'] or 'no records'}, "
        f"{len(out):,} log rows; {end}"
    )
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pool", required=True, type=Path)
    ap.add_argument("--log", required=True, type=Path, help="the leavers log, as resolved.parquet")
    ap.add_argument("--state", required=True, type=Path, help="JSON with the next since time")
    ap.add_argument("--since", required=True, help="ISO date or time, UTC, when --state has none")
    ap.add_argument("--d1", default=DEFAULT_D1, help="earliest observed_on, YYYY-MM-DD")
    ap.add_argument("--sleep", type=float, default=4.0, help="seconds between requests")
    ap.add_argument("--budget", type=int, default=6000, help="requests a run; the rest waits")
    ap.add_argument("--deadline", type=float, help="seconds after which no request starts")
    a = ap.parse_args(argv)
    session = Paced(make_session(False), a.sleep, a.budget, a.deadline)
    sync_left(a.pool, a.log, a.state, since=a.since, d1=a.d1, session=session)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
