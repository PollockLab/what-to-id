"""Record what the blitz project's people identified in British Columbia, and how.

The people are the project's members plus everyone who has added an observation to it, so an
identifier who uses the site without joining the project is still recorded.

The website adds an observation to the project as the identifier who identified it. So an
identification on an observation that is in the project and was added by the identifier is read as
having come through the site (``link`` = ``site``); one on an observation added by someone else is
``other``; one on an observation outside the project is ``none``, an identification made on plain
iNaturalist. The table (one row per identification) lets the two be compared. Only the public
iNaturalist API is read, no credential.

What ``link`` cannot tell: ``site`` also covers an observation the identifier added by hand on
iNaturalist, and every identification they made on it, earlier ones included; ``none`` also covers
a site identification whose observer keeps their observations out of projects.
"""

from __future__ import annotations

import argparse
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import requests

from what_to_id.inat import BC_PLACE_ID, _check_date, _write_atomic, make_session
from what_to_id.page_identify import INAT_PROJECT
from what_to_id.participants import API, SLEEP, _get, fetch_project_members, resolve_project_id

SINCE = (
    "2026-12-08"  # the day the site began adding to the project; the analysis picks its own window
)
PER_PAGE = 200
COLUMNS = {
    "identification_id": "int64",
    "user_id": "int64",
    "login": "object",
    "observation_id": "int64",
    "created_at": "datetime64[ns, UTC]",  # iNaturalist answers in mixed offsets
    "category": "object",
    "current": "bool",
    "own_observation": "bool",
    "taxon_id": "Int64",
    "quality_grade": "object",
    "in_project": "bool",
    "added_by": "Int64",
    "link": "object",
}
LINKS = ("site", "other", "none")


def _row(ident: dict, project_id: int) -> dict:
    """One table row from an identification with its embedded observation."""
    obs = ident["observation"]
    user_id = int(ident["user"]["id"])
    added = [
        po.get("user_id")
        for po in obs.get("project_observations") or []
        if (po.get("project") or {}).get("id", po.get("project_id")) == project_id
    ]
    added_by = added[0] if added else None
    link = "none" if not added else "site" if added_by == user_id else "other"
    return {
        "identification_id": ident["id"],
        "user_id": user_id,
        "login": ident["user"].get("login"),
        "observation_id": obs["id"],
        "created_at": ident.get("created_at"),
        "category": ident.get("category"),
        "current": ident.get("current"),
        "own_observation": ident.get("own_observation"),
        "taxon_id": ident.get("taxon_id"),
        "quality_grade": obs.get("quality_grade"),
        "in_project": bool(added),
        "added_by": added_by,
        "link": link,
    }


def fetch_identifications(
    user_id: int,
    project_id: int,
    d1: str,
    d2: str | None,
    *,
    session: requests.Session,
    per_page: int = PER_PAGE,
    sleep: float = SLEEP,
) -> list[dict]:
    """Rows for each ID ``user_id`` made on BC observations from ``d1``, to ``d2`` if set.

    Pages by ``id_above`` (``page=`` stops at 10,000 results) until a short page.
    """
    rows: list[dict] = []
    last = 0
    while True:
        data = _get(
            session,
            f"{API}/identifications",
            user_id=user_id,
            place_id=BC_PLACE_ID,
            d1=d1,
            **({"d2": d2} if d2 else {}),
            per_page=per_page,
            order="asc",
            order_by="id",
            id_above=last,
        )
        results = data.get("results") or []
        rows += [_row(r, project_id) for r in results]
        if len(results) < per_page:
            return rows
        last = max(r["id"] for r in results)
        if sleep:
            time.sleep(sleep)


def fetch_adders(
    project_id: int,
    *,
    session: requests.Session,
    per_page: int = PER_PAGE,
    sleep: float = SLEEP,
) -> set[int]:
    """User ids of everyone who added an observation to the project, paged by ``id_above``."""
    adders: set[int] = set()
    last = 0
    while True:
        data = _get(
            session,
            f"{API}/observations",
            project_id=project_id,
            per_page=per_page,
            order="asc",
            order_by="id",
            id_above=last,
        )
        results = data.get("results") or []
        for obs in results:
            for po in obs.get("project_observations") or []:
                if (po.get("project") or {}).get("id") == project_id and po.get("user_id"):
                    adders.add(int(po["user_id"]))
        if len(results) < per_page:
            return adders
        last = max(o["id"] for o in results)
        if sleep:
            time.sleep(sleep)


def pull(
    project: str,
    d1: str,
    d2: str | None,
    out: Path,
    *,
    session: requests.Session | None = None,
    sleep: float = SLEEP,
) -> tuple[pd.DataFrame, int]:
    """Pull each member's and adder's BC identifications and write the table to ``out`` in one go.

    Returns the table and the count of people. Nothing is written unless every request succeeded.
    """
    _check_date("d1", d1)
    if d2 is not None and _check_date("d2", d2) < d1:
        raise ValueError(f"d1 {d1} is after d2 {d2}")
    session = session or make_session()
    project_id = resolve_project_id(project, session=session)
    members = set(fetch_project_members(str(project_id), session=session, sleep=sleep))
    members = sorted(members | fetch_adders(project_id, session=session, sleep=sleep))
    if not members:
        raise ValueError(f"project {project_id} has no members and no observations")
    rows: list[dict] = []
    for i, uid in enumerate(members):
        rows += fetch_identifications(uid, project_id, d1, d2, session=session, sleep=sleep)
        if sleep and i + 1 < len(members):
            time.sleep(sleep)
    frame = pd.DataFrame(rows, columns=list(COLUMNS))
    frame["created_at"] = pd.to_datetime(frame["created_at"], utc=True, format="ISO8601")
    frame = frame.astype(COLUMNS)
    meta = {
        "project_id": str(project_id),
        "d1": d1,
        "d2": d2 or "",
        "pulled_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    _write_atomic(frame, out, meta)
    return frame, len(members)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Record BC identifications by the project's members and adders."
    )
    ap.add_argument("--project", default=str(INAT_PROJECT["id"]), help="project id or slug")
    ap.add_argument("--d1", default=SINCE, help="first day of identifications")
    ap.add_argument("--d2", help="last day; left out, the pull runs to today")
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args(argv)
    frame, members = pull(a.project, a.d1, a.d2, a.out)
    counts = frame["link"].value_counts()
    per_link = ", ".join(f"{k} {int(counts.get(k, 0))}" for k in LINKS)
    print(f"{members} people, {len(frame)} identifications ({per_link}) -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
