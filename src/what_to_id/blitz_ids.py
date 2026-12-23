"""Record what the blitz project's people identified, and how.

The region is ``WHAT_TO_ID_PLACE_ID``: BC by default, all Canada in the nightly job.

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

``added_at`` and ``add_identification_id`` narrow the first of these. They are when the
observation joined the project and which of the adder's identifications iNaturalist tied the add
to (it does so only for the project's curators), read once per add from
``www.inaturalist.org/observations/<id>.json`` (the API leaves the time out). An add seconds after
its identification was posted on the site; minutes to hours after, it followed a batch link; an
identification made after the add, or long before it, was not what brought the observation in.
"""

from __future__ import annotations

import argparse
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import requests

from what_to_id.inat import PLACE_ID, _check_date, _write_atomic, make_session
from what_to_id.page_identify import INAT_PROJECT
from what_to_id.participants import API, SLEEP, _get, fetch_project_members, resolve_project_id

SINCE = (
    "2026-12-08"  # the day the site began adding to the project; the analysis picks its own window
)
PER_PAGE = 200
WWW = "https://www.inaturalist.org"
ADDS_CAP = 3000  # add times read per run, one request each; the rest wait for the next night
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
    "project_observation_id": "Int64",
    "added_at": "datetime64[ns, UTC]",
    "add_identification_id": "Int64",
}
ADD_COLUMNS = ["project_observation_id", "added_at", "add_identification_id"]
LINKS = ("site", "other", "none")


def _row(ident: dict, project_id: int) -> dict:
    """One table row from an identification with its embedded observation."""
    obs = ident["observation"]
    user_id = int(ident["user"]["id"])
    added = [
        po
        for po in obs.get("project_observations") or []
        if (po.get("project") or {}).get("id", po.get("project_id")) == project_id
    ]
    added_by = added[0].get("user_id") if added else None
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
        "project_observation_id": added[0].get("id") if added else None,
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
    """Rows for each ID ``user_id`` made on the region's observations from ``d1``, to ``d2`` if set.

    Pages by ``id_above`` (``page=`` stops at 10,000 results) until a short page.
    """
    rows: list[dict] = []
    last = 0
    while True:
        data = _get(
            session,
            f"{API}/identifications",
            user_id=user_id,
            place_id=PLACE_ID,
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


def fetch_add(observation_id: int, project_id: int, *, session: requests.Session) -> dict | None:
    """When ``observation_id`` joined the project and the identification the add is tied to."""
    obs = _get(session, f"{WWW}/observations/{observation_id}.json")
    for po in obs.get("project_observations") or []:
        if po.get("project_id") == project_id:
            return {
                "project_observation_id": po.get("id"),
                "added_at": po.get("created_at"),
                "add_identification_id": po.get("curator_identification_id"),
            }
    return None


def add_times(
    frame: pd.DataFrame,
    project_id: int,
    prev: Path | None,
    *,
    session: requests.Session,
    sleep: float = SLEEP,
) -> pd.DataFrame:
    """One row per add in ``frame``: kept from ``prev`` (an earlier table) where known, else read.

    An add never changes, so each is read once. A failed read stops the reading and leaves the
    rest empty for the next run: the identifications are the record, the add times fill in.
    """
    known = pd.DataFrame(columns=ADD_COLUMNS)
    if prev is not None and prev.exists():
        old = pd.read_parquet(prev)
        if set(ADD_COLUMNS) <= set(old.columns):
            known = old.loc[old["added_at"].notna(), ADD_COLUMNS].drop_duplicates(ADD_COLUMNS[0])
    todo = frame.loc[
        frame["project_observation_id"].notna()
        & ~frame["project_observation_id"].isin(known["project_observation_id"]),
        "observation_id",
    ].unique()
    rows: list[dict] = []
    for i, obs in enumerate(todo[:ADDS_CAP]):
        try:
            row = fetch_add(int(obs), project_id, session=session)
        except (requests.RequestException, ValueError) as err:
            print(f"add times: stopped after {i} of {len(todo)} ({err})")
            break
        if row:
            rows.append(row)
        if sleep and i + 1 < len(todo):
            time.sleep(sleep)
    return pd.concat([known, pd.DataFrame(rows, columns=ADD_COLUMNS)], ignore_index=True)


def pull(
    project: str,
    d1: str,
    d2: str | None,
    out: Path,
    *,
    prev: Path | None = None,
    session: requests.Session | None = None,
    sleep: float = SLEEP,
) -> tuple[pd.DataFrame, int]:
    """Pull each member's and adder's identifications and write the table to ``out`` in one go.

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
    frame = pd.DataFrame(rows, columns=[c for c in COLUMNS if c not in ADD_COLUMNS[1:]])
    frame["project_observation_id"] = frame["project_observation_id"].astype("Int64")
    adds = add_times(frame, project_id, prev, session=session, sleep=sleep)
    adds["project_observation_id"] = adds["project_observation_id"].astype("Int64")
    frame = frame.merge(adds, on="project_observation_id", how="left")
    for col in ("created_at", "added_at"):
        frame[col] = pd.to_datetime(frame[col], utc=True, format="ISO8601")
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
        description="Record identifications by the project's members and adders."
    )
    ap.add_argument("--project", default=str(INAT_PROJECT["id"]), help="project id or slug")
    ap.add_argument("--d1", default=SINCE, help="first day of identifications")
    ap.add_argument("--d2", help="last day; left out, the pull runs to today")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument(
        "--prev", type=Path, help="an earlier table; its add times are kept, not re-read"
    )
    a = ap.parse_args(argv)
    frame, members = pull(a.project, a.d1, a.d2, a.out, prev=a.prev)
    counts = frame["link"].value_counts()
    per_link = ", ".join(f"{k} {int(counts.get(k, 0))}" for k in LINKS)
    print(f"{members} people, {len(frame)} identifications ({per_link}) -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
