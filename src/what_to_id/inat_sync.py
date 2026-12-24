"""Find every BC record iNaturalist changed since a time, for the map pool's daily sync."""

from __future__ import annotations

import datetime
import time
from collections.abc import Iterable, Iterator

import numpy as np
import pandas as pd
import requests

from what_to_id.inat import (
    PER_PAGE,
    PLACE,
    SLEEP,
    _check_created_d1,
    _check_date,
    _frame,
    _results,
    flatten,
    make_session,
    pool_params,
    total_results,
)

ID_CEILING = 2**31 - 1


def changed_pages(
    since: str | datetime.date | pd.Timestamp,
    *,
    d1: str,
    session: requests.Session | None = None,
    sleep: float = SLEEP,
    id_below: int | None = None,
) -> Iterator[list[dict]]:
    """The pages of ``changed_since``'s query, newest id first, from the ids under ``id_below``."""
    params = {
        **PLACE,
        "quality_grade": "needs_id,research,casual",
        "d1": _check_date("d1", d1),
        "updated_since": _check_created_d1(since),
        "per_page": PER_PAGE,
        "order_by": "id",
        "order": "desc",
    }
    session = session or make_session()
    while True:
        res = _results(session, params if id_below is None else {**params, "id_below": id_below})
        yield res
        if len(res) < PER_PAGE:
            return
        id_below = res[-1]["id"]
        if sleep:
            time.sleep(sleep)


def sort_page(
    res: list[dict], rows: list[dict], gone: dict[int, str], newest: pd.Timestamp | None
) -> pd.Timestamp | None:
    """Sort a page into ``rows`` (now in the pool) and ``gone``; the newest update so far."""
    for obs in res:
        row = flatten(obs) if obs.get("quality_grade") == "needs_id" else None
        if row is None:
            gone[int(obs["id"])] = obs.get("quality_grade") or ""
        else:
            rows.append(row)
        if obs.get("updated_at"):
            t = pd.Timestamp(obs["updated_at"]).tz_convert("UTC")
            newest = t if newest is None else max(newest, t)
    return newest


def changed_since(
    since: str | datetime.date | pd.Timestamp,
    *,
    d1: str,
    session: requests.Session | None = None,
    sleep: float = SLEEP,
) -> tuple[pd.DataFrame, dict[int, str], str | None]:
    """Every BC record observed from ``d1`` that iNaturalist updated since ``since``.

    Asks for all quality grades and does not filter on photos, so one query sees every way a
    record enters or leaves the pool: a new upload, a record reaching or dropping back from
    Research Grade, a casual record reopened, a changed ID, a removed photo. Returns the rows
    now in the pool (needs-ID with a photo and coordinates), the others as ``{id: quality
    grade}``, and the newest ``updated_at`` seen, which is the next run's ``since``. A record
    deleted from iNaturalist, moved out of BC or redated before ``d1`` is not returned.
    """
    rows: list[dict] = []
    gone: dict[int, str] = {}
    newest: pd.Timestamp | None = None
    for res in changed_pages(since, d1=d1, session=session, sleep=sleep):
        newest = sort_page(res, rows, gone, newest)
    return _frame(rows), gone, None if newest is None else newest.isoformat()


class _Cap(Exception):
    """The request cap, hit by a reconcile that may stop there."""


def reconcile_ids(
    pool_ids: Iterable[int],
    *,
    d1: str,
    session: requests.Session | None = None,
    sleep: float = SLEEP,
    max_requests: int = 2000,
    extra: dict | None = None,
    partial: bool = False,
) -> tuple[set[int], set[int], int]:
    """Find pool ids iNaturalist no longer holds and ids it holds that the pool lacks.

    Compares counts of the pool query over id ranges, both sides, and splits a range where they
    differ at the median pool id until the API holds at most one page of it, then lists that page.
    Returns ``(gone, missing, requests used)``: ``gone`` are pool ids the API no longer returns
    (deleted, moved out of BC, redated, no longer needs-ID), ``missing`` are API ids not in the
    pool. Costs about one request per differing record times the log of the pool size, instead of
    a walk of every page. A range where one record went missing and another was never added keeps
    equal counts and is not inspected; running daily after the sync keeps that rare. Raises
    ``RuntimeError`` past ``max_requests``, or with ``partial`` stops there and returns what the
    fully listed ranges found, which is exact for them; the next run picks up the rest. ``extra``
    narrows the query, e.g. to one project.
    """
    ids = np.unique(np.asarray(list(pool_ids), dtype=np.int64))
    tomorrow = (pd.Timestamp.now(tz="UTC") + pd.Timedelta(days=1)).date().isoformat()
    params = {**pool_params(None, d1=d1, freeze=tomorrow), **(extra or {})}
    session = session or make_session()
    used = 0

    def ask(lo: int, hi: int, *, only_id: bool) -> int | list[dict]:
        nonlocal used
        if used >= max_requests:
            if partial:
                raise _Cap
            raise RuntimeError(f"reconcile needs more than {max_requests} requests; raise the cap")
        if used and sleep:
            time.sleep(sleep)
        used += 1
        bounds = {**params, "id_above": lo, "id_below": hi}
        if not only_id:
            return total_results(bounds, session=session)
        return _results(session, {**bounds, "only_id": "true", "per_page": PER_PAGE})

    gone: set[int] = set()
    missing: set[int] = set()
    # iNaturalist's search index answers 500 for an id bound past a signed 32-bit int
    ranges = [(0, ID_CEILING)]
    while ranges:
        lo, hi = ranges.pop()
        i = int(np.searchsorted(ids, lo, side="right"))
        j = int(np.searchsorted(ids, hi, side="left"))
        try:
            api = ask(lo, hi, only_id=False)
            listing = ask(lo, hi, only_id=True) if api and api != j - i and api <= PER_PAGE else []
        except _Cap:
            break
        if api == j - i:
            continue
        if api <= PER_PAGE:
            listed = {int(o["id"]) for o in listing}
            if len(listed) < PER_PAGE:
                local = set(ids[i:j].tolist())
                gone |= local - listed
                missing |= listed - local
                continue
            # a full page means records arrived after the count, so the listing may be cut short;
            # split the range rather than call the unlisted local ids gone
        mid = int(ids[(i + j) // 2]) if j - i >= 2 else (lo + hi) // 2
        if not lo < mid < hi - 1:
            # the median pool id sits on a bound, so that split would give back the same range
            mid = (lo + hi) // 2
        ranges += [(lo, mid + 1), (mid, hi)]
    return gone, missing, used
