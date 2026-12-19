import os
import subprocess
import sys

import pandas as pd
import pytest

from what_to_id import inat
from what_to_id.inat_sync import changed_since, reconcile_ids


def _obs(i, **over):
    base = {
        "id": i,
        "created_at": "2026-06-01T10:00:00-07:00",
        "observed_on": "2026-05-31",
        "geojson": {"type": "Point", "coordinates": [-123.1, 49.3]},
        "taxon": {
            "id": 47126,
            "name": "Plantae",
            "rank": "kingdom",
            "iconic_taxon_name": "Plantae",
        },
        "user": {"id": 42},
        "identifications_count": 1,
        "num_identification_agreements": 0,
        "photos": [{"url": "https://static.inaturalist.org/photos/1/square.jpg"}],
    }
    base.update(over)
    return base


class FakeResponse:
    def __init__(self, results):
        self._results = results

    def raise_for_status(self):
        pass

    def json(self):
        return {"results": self._results}


class FakeSession:
    def __init__(self, pages):
        self.pages = list(pages)
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append(dict(params))
        return FakeResponse(self.pages.pop(0) if self.pages else [])


def test_flatten_row():
    row = inat.flatten(_obs(7))
    assert row is not None
    assert list(row) == [*inat.COLUMNS, *inat.EXTRA_COLUMNS]
    assert row["id"] == 7
    assert row["lon"] == -123.1 and row["lat"] == 49.3
    assert row["photo_url"] == "https://static.inaturalist.org/photos/1/medium.jpg"
    assert row["iconic_taxon"] == "Plantae"
    assert row["taxon_id"] == 47126
    assert row["user_id"] == 42
    assert row["ident_count"] == 1 and row["agree"] == 0


def test_flatten_keeps_map_extras():
    taxon = {**_obs(0)["taxon"], "preferred_common_name": "Plants", "introduced": True}
    row = inat.flatten(_obs(8, taxon=taxon, obscured=True, public_positional_accuracy=32342))
    assert row["common_name"] == "Plants" and row["introduced"] is True
    assert row["threatened"] is None
    assert row["obscured"] is True and row["pos_acc"] == 32342
    df = inat._frame([row])
    assert str(df["introduced"].dtype) == "boolean" and pd.isna(df["threatened"].iloc[0])
    assert str(df["pos_acc"].dtype) == "Int64"


def test_flatten_keeps_license_code():
    row = inat.flatten(_obs(9, license_code="cc-by-nc"))
    assert row["license_code"] == "cc-by-nc"
    assert inat.flatten(_obs(10))["license_code"] is None
    assert inat._frame([row])["license_code"].tolist() == ["cc-by-nc"]


def test_flatten_missing_geojson_or_photos():
    assert inat.flatten(_obs(1, geojson=None)) is None
    assert inat.flatten(_obs(2, photos=[])) is None
    assert inat.flatten(_obs(3, geojson={"coordinates": []})) is None


def test_flatten_defaults():
    row = inat.flatten(_obs(4, taxon=None, user=None, identifications_count=None, observed_on=None))
    assert row["taxon_id"] is None and row["taxon_name"] is None and row["rank"] is None
    assert row["user_id"] is None
    assert row["ident_count"] == 0
    assert row["observed_on"] is None


def test_pool_params():
    p = inat.pool_params("Aves", d1="2025-01-01", freeze="2026-09-11")
    assert p["place_id"] == inat.BC_PLACE_ID
    assert p["quality_grade"] == "needs_id"
    assert p["iconic_taxa"] == "Aves"
    assert p["created_d2"] == "2026-09-11"
    assert p["order"] == "desc" and p["order_by"] == "id"


def test_pool_params_d2():
    base = inat.pool_params("Aves", d1="2025-01-01", freeze="2026-09-11")
    assert "d2" not in base
    p = inat.pool_params("Aves", d1="1900-01-01", freeze="2026-09-11", d2="2024-12-31")
    assert p["d2"] == "2024-12-31"
    assert {k: v for k, v in p.items() if k not in ("d1", "d2")} == {
        k: v for k, v in base.items() if k != "d1"
    }


@pytest.mark.parametrize("bad", ["2024-1-1", "", 20241231])
def test_pool_params_rejects_bad_d2(bad):
    with pytest.raises(ValueError, match="d2"):
        inat.pool_params("Aves", d1="1900-01-01", freeze="2026-09-11", d2=bad)


def test_pool_params_quality():
    p = inat.pool_params("Aves", d1="2025-01-01", freeze="2026-09-11", quality="research")
    assert p["quality_grade"] == "research"
    with pytest.raises(ValueError, match="quality"):
        inat.pool_params("Aves", d1="2025-01-01", freeze="2026-09-11", quality="casual")


def test_rest_excludes_every_study_group():
    assert set(inat.ICONIC_TAXON_IDS) == set(inat.GROUPS)
    p = inat.pool_params(inat.REST, d1="1900-01-01", freeze="2026-09-29")
    assert "iconic_taxa" not in p
    assert p["without_taxon_id"].split(",") == [str(i) for i in inat.ICONIC_TAXON_IDS.values()]
    whole = inat.pool_params(None, d1="1900-01-01", freeze="2026-09-29")
    assert "iconic_taxa" not in whole and "without_taxon_id" not in whole


class TotalSession:
    def __init__(self, totals):
        self.totals = totals
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append(dict(params))
        key = params.get("iconic_taxa") or ("rest" if "without_taxon_id" in params else None)
        total = self.totals[key]
        return type(
            "R",
            (),
            {"raise_for_status": lambda s: None, "json": lambda s: {"total_results": total}},
        )()


def _totals(whole):
    return {**{g: 10 for g in inat.GROUPS}, "rest": 5, None: whole}


def test_coverage_adds_up():
    s = TotalSession(_totals(105))
    got = inat.coverage(d1="1900-01-01", freeze="2026-09-29", session=s, sleep=0)
    assert got[inat.REST] == 5 and got[None] == 105
    assert all(c["per_page"] == 0 for c in s.calls) and len(s.calls) == len(inat.GROUPS) + 2


def test_coverage_fails_on_a_missing_group():
    s = TotalSession(_totals(105 + 51))
    with pytest.raises(ValueError, match="156"):
        inat.coverage(d1="1900-01-01", freeze="2026-09-29", session=s, sleep=0)
    assert inat.coverage(
        d1="1900-01-01", freeze="2026-09-29", slack=51, session=TotalSession(_totals(156)), sleep=0
    )


@pytest.mark.parametrize("bad", ["2025-1-1", "20250101", "", None, 20250101])
def test_pool_params_rejects_bad_dates(bad):
    with pytest.raises(ValueError):
        inat.pool_params("Aves", d1=bad, freeze="2026-09-11")
    with pytest.raises(ValueError):
        inat.pool_params("Aves", d1="2025-01-01", freeze=bad)


def test_pull_group_id_below_and_short_page_stop():
    full = [_obs(1000 - k) for k in range(inat.PER_PAGE)]
    short = [_obs(500), _obs(499)]
    sess = FakeSession([full, short, [_obs(1)]])
    logs = []
    df = inat.pull_group(
        "Aves", d1="2025-01-01", freeze="2026-09-11", session=sess, sleep=0, log=logs.append
    )
    assert len(sess.calls) == 2
    assert "id_below" not in sess.calls[0]
    assert sess.calls[1]["id_below"] == full[-1]["id"]
    assert len(df) == inat.PER_PAGE + 2
    assert df["id"].dtype == "int64"
    assert str(df["taxon_id"].dtype) == "Int64"
    assert str(df["user_id"].dtype) == "Int64"
    assert df["lat"].dtype == "float64"
    assert len(logs) == 2


def test_pull_group_cap_pages():
    pages = [[_obs(1000 - k - 200 * p) for k in range(inat.PER_PAGE)] for p in range(3)]
    sess = FakeSession(pages)
    df = inat.pull_group(
        "Aves",
        d1="2025-01-01",
        freeze="2026-09-11",
        session=sess,
        cap_pages=2,
        sleep=0,
        log=lambda _: None,
    )
    assert len(sess.calls) == 2
    assert len(df) == 2 * inat.PER_PAGE


def test_pull_group_empty():
    sess = FakeSession([[]])
    df = inat.pull_group(
        "Aves", d1="2025-01-01", freeze="2026-09-11", session=sess, sleep=0, log=lambda _: None
    )
    assert df.empty
    assert list(df.columns) == [*inat.COLUMNS, *inat.EXTRA_COLUMNS]
    assert df["id"].dtype == "int64"
    assert str(df["taxon_id"].dtype) == "Int64"


def test_pull_pool_dedupes_and_writes(tmp_path):
    sess = FakeSession([[_obs(5), _obs(6)], [_obs(6), _obs(7)]])
    out = tmp_path / "pool.parquet"
    df = inat.pull_pool(
        ["Aves", "Insecta"],
        d1="2025-01-01",
        freeze="2026-09-11",
        out=out,
        session=sess,
        sleep=0,
        log=lambda _: None,
    )
    assert sorted(df["id"]) == [5, 6, 7]
    back = inat.load_pool(out)
    assert len(back) == 3


class FlakySession(FakeSession):
    """Serves its pages, then fails the way a dropped connection would."""

    def get(self, url, params=None, timeout=None):
        if not self.pages:
            raise inat.requests.ConnectionError("dropped")
        return super().get(url, params=params, timeout=timeout)


class TruncatedResponse(FakeResponse):
    def json(self):
        raise inat.requests.exceptions.JSONDecodeError("Unterminated string", "{", 1)


class TruncatingSession(FakeSession):
    """Cuts off the body of the first ``bad`` responses, then serves its pages."""

    def __init__(self, pages, bad):
        super().__init__(pages)
        self.bad = bad

    def get(self, url, params=None, timeout=None):
        if self.bad:
            self.bad -= 1
            self.calls.append(dict(params))
            return TruncatedResponse([])
        return super().get(url, params=params, timeout=timeout)


def test_pull_group_retries_truncated_body(monkeypatch):
    monkeypatch.setattr(inat.time, "sleep", lambda _: None)
    sess = TruncatingSession([[_obs(3), _obs(2)]], bad=2)
    df = inat.pull_group(
        "Aves", d1="2025-01-01", freeze="2026-09-11", session=sess, sleep=0, log=lambda _: None
    )
    assert df["id"].tolist() == [3, 2]
    assert len(sess.calls) == 3
    assert all("id_below" not in c for c in sess.calls)


def test_pull_group_truncated_body_gives_up(monkeypatch):
    monkeypatch.setattr(inat.time, "sleep", lambda _: None)
    sess = TruncatingSession([], bad=inat.RETRIES)
    with pytest.raises(inat.requests.exceptions.JSONDecodeError):
        inat.pull_group("Aves", d1="2025-01-01", freeze="2026-09-11", session=sess, sleep=0)
    assert len(sess.calls) == inat.RETRIES


def _pool(out, sess, groups=("Aves", "Insecta"), **over):
    kw = {"d1": "2025-01-01", "freeze": "2026-09-11", "out": out, "session": sess, "sleep": 0}
    kw.update(over)
    return inat.pull_pool(list(groups), log=lambda _: None, **kw)


def test_pull_pool_resumes_after_failure(tmp_path):
    out = tmp_path / "pool.parquet"
    with pytest.raises(inat.requests.ConnectionError):
        _pool(out, FlakySession([[_obs(5), _obs(6)]]))
    assert not out.exists()
    assert (tmp_path / "pool.parquet.parts" / "Aves.parquet").exists()
    sess = FakeSession([[_obs(7)]])
    df = _pool(out, sess)
    assert [c["iconic_taxa"] for c in sess.calls] == ["Insecta"]
    assert sorted(df["id"]) == [5, 6, 7]
    assert str(df["taxon_id"].dtype) == "Int64"
    assert not (tmp_path / "pool.parquet.parts").exists()


def _full_pages(n, start=1000):
    """n full pages (PER_PAGE patched small) of descending ids, then a short last page."""
    per = inat.PER_PAGE
    ids = list(range(start, start - per * n - 1, -1))
    return [[_obs(i) for i in ids[k * per : (k + 1) * per]] for k in range(n)] + [[_obs(ids[-1])]]


def _small(monkeypatch, per=3, every=2):
    monkeypatch.setattr(inat, "PER_PAGE", per)
    monkeypatch.setattr(inat, "CHECKPOINT_PAGES", every)


def test_pull_pool_resumes_group_from_cursor(tmp_path, monkeypatch):
    _small(monkeypatch)
    pages = _full_pages(5)
    ref = _pool(tmp_path / "ref.parquet", FakeSession(pages), groups=("Aves",))
    out = tmp_path / "pool.parquet"
    with pytest.raises(inat.requests.ConnectionError):
        _pool(out, FlakySession(pages[:3]), groups=("Aves",))
    parts = tmp_path / "pool.parquet.parts"
    assert (parts / "Aves.partial.parquet").exists()
    assert not (parts / "Aves.parquet").exists()
    saved_cursor = pages[1][-1]["id"]  # last checkpoint was after page 2
    sess = FakeSession(pages[2:])
    df = _pool(out, sess, groups=("Aves",))
    assert sess.calls[0]["id_below"] == saved_cursor
    assert len(sess.calls) == 4
    pd.testing.assert_frame_equal(df, ref)
    assert not parts.exists()


def test_pull_group_partial_removed_after_completion(tmp_path, monkeypatch):
    _small(monkeypatch)
    pages = _full_pages(3)
    out = tmp_path / "pool.parquet"
    with pytest.raises(inat.requests.ConnectionError):
        _pool(out, FlakySession(pages[:3]), groups=("Aves", "Insecta"))
    parts = tmp_path / "pool.parquet.parts"
    assert (parts / "Aves.partial.parquet").exists()
    _pool(out, FakeSession(pages[2:] + [[_obs(1)]]), groups=("Aves", "Insecta"))
    assert not parts.exists()
    with pytest.raises(inat.requests.ConnectionError):
        _pool(tmp_path / "b.parquet", FlakySession([[_obs(9)]]), groups=("Aves", "Insecta"))
    assert not list((tmp_path / "b.parquet.parts").glob("*.partial.parquet"))


def test_pull_group_checkpoint_edge_cases(tmp_path):
    cp = tmp_path / "cp.parquet"
    kw = {"d1": "2025-01-01", "freeze": "2026-09-11", "sleep": 0, "log": lambda _: None}
    empty = inat.pull_group("Aves", session=FakeSession([]), checkpoint=cp, **kw)
    assert empty.empty and not cp.exists()
    one = inat.pull_group("Aves", session=FakeSession([[_obs(5)]]), checkpoint=cp, **kw)
    assert list(one["id"]) == [5] and not cp.exists()


def test_pull_pool_resume_counts_saved_pages_for_cap(tmp_path, monkeypatch):
    _small(monkeypatch)
    pages = _full_pages(6)
    out = tmp_path / "pool.parquet"
    ref = _pool(tmp_path / "ref.parquet", FakeSession(pages), groups=("Aves",), cap_pages=4)
    assert len(ref) == 12
    with pytest.raises(inat.requests.ConnectionError):
        _pool(out, FlakySession(pages[:3]), groups=("Aves",), cap_pages=4)
    sess = FakeSession(pages[2:])
    df = _pool(out, sess, groups=("Aves",), cap_pages=4)
    assert len(sess.calls) == 2  # pages 3 and 4 only; the 2 saved pages count toward the cap
    pd.testing.assert_frame_equal(df, ref)


def test_pull_pool_refuses_mismatched_resume(tmp_path):
    out = tmp_path / "pool.parquet"
    with pytest.raises(inat.requests.ConnectionError):
        _pool(out, FlakySession([[_obs(5)]]))
    with pytest.raises(ValueError, match="remove it first"):
        _pool(out, FakeSession([]), freeze="2026-10-15")


def test_make_session_retries_transient_errors():
    retry = inat.make_session().get_adapter(inat.INAT).max_retries
    assert retry.total == inat.RETRIES
    assert set(retry.status_forcelist) == {429, 500, 502, 503, 504}


def test_load_pool_missing_columns(tmp_path):
    p = tmp_path / "bad.parquet"
    pd.DataFrame({"id": [1], "lat": [0.0]}).to_parquet(p)
    with pytest.raises(ValueError, match="photo_url"):
        inat.load_pool(p)


def test_pool_params_created_d1():
    p = inat.pool_params("Aves", d1="2025-01-01", freeze="2026-09-11", created_d1="2026-09-10")
    assert p["created_d1"] == "2026-09-10"
    p_default = inat.pool_params("Aves", d1="2025-01-01", freeze="2026-09-11")
    assert "created_d1" not in p_default


def test_pool_params_created_d1_accepts_timestamp():
    ts = pd.Timestamp("2026-09-10T08:00:00", tz="UTC")
    p = inat.pool_params("Aves", d1="2025-01-01", freeze="2026-09-11", created_d1=ts)
    assert p["created_d1"] == ts.isoformat()


def test_pool_params_rejects_bad_created_d1():
    with pytest.raises(ValueError, match="created_d1"):
        inat.pool_params("Aves", d1="2025-01-01", freeze="2026-09-11", created_d1="not-a-date")


def test_pull_group_passes_created_d1():
    sess = FakeSession([[]])
    inat.pull_group(
        "Aves",
        d1="2025-01-01",
        freeze="2026-09-11",
        session=sess,
        sleep=0,
        log=lambda _: None,
        created_d1="2026-09-10",
    )
    assert sess.calls[0]["created_d1"] == "2026-09-10"


def test_pull_pool_passes_created_d1(tmp_path):
    sess = FakeSession([[_obs(5)], []])
    out = tmp_path / "pool.parquet"
    inat.pull_pool(
        ["Aves"],
        d1="2025-01-01",
        freeze="2026-09-11",
        out=out,
        session=sess,
        sleep=0,
        log=lambda _: None,
        created_d1="2026-09-10",
    )
    assert all(c["created_d1"] == "2026-09-10" for c in sess.calls)


def test_pull_pool_passes_d2_on_every_page(tmp_path):
    sess = FakeSession([[_obs(5)], []])
    _pool(tmp_path / "pool.parquet", sess, groups=("Aves",), d1="1900-01-01", d2="2024-12-31")
    assert sess.calls and all(c["d2"] == "2024-12-31" for c in sess.calls)
    plain = FakeSession([[_obs(5)], []])
    _pool(tmp_path / "plain.parquet", plain, groups=("Aves",))
    assert all("d2" not in c for c in plain.calls)


def test_pull_pool_refuses_resume_across_d2(tmp_path):
    out = tmp_path / "pool.parquet"
    with pytest.raises(inat.requests.ConnectionError):
        _pool(out, FlakySession([[_obs(5)]]))
    with pytest.raises(ValueError, match="remove it first"):
        _pool(out, FakeSession([]), d2="2024-12-31")


def test_fetch_by_ids_chunks():
    sess = FakeSession([[_obs(1)], [_obs(2)]])
    res = inat.fetch_by_ids([1, 2, 3], session=sess, chunk=2, sleep=0)
    assert [o["id"] for o in res] == [1, 2]
    assert sess.calls[0]["id"] == "1,2" and sess.calls[1]["id"] == "3"
    with pytest.raises(ValueError):
        inat.fetch_by_ids([1], session=sess, chunk=201)


def test_still_open_chunks_and_returns_ids():
    ids = list(range(1, 451))  # 450 ids -> 3 chunks of <=200
    pages = [
        [_obs(i) for i in ids[0:200:20]],  # subset "still open" from chunk 1
        [_obs(i) for i in ids[200:400:20]],  # subset from chunk 2
        [],  # nothing open in the last, short chunk
    ]
    sess = FakeSession(pages)
    result = inat.still_open(ids, session=sess)
    assert len(sess.calls) == 3
    assert [len(c["id"].split(",")) for c in sess.calls] == [200, 200, 50]
    assert all(c["quality_grade"] == "needs_id" for c in sess.calls)
    assert all(c["photos"] == "true" for c in sess.calls)
    assert all(c["place_id"] == inat.BC_PLACE_ID for c in sess.calls)
    expected = set(ids[0:200:20]) | set(ids[200:400:20])
    assert result == expected


def test_still_open_dedupes_and_casts_ids():
    sess = FakeSession([[_obs(1)]])
    result = inat.still_open(["1", 1, 2.0], session=sess)
    assert len(sess.calls) == 1
    assert sess.calls[0]["id"] == "1,2"
    assert result == {1}


def test_still_open_empty_input_makes_no_request():
    sess = FakeSession([[_obs(1)]])
    assert inat.still_open([], session=sess) == set()
    assert sess.calls == []


@pytest.mark.network
def test_pull_amphibia_one_page_live():
    df = inat.pull_group(
        "Amphibia", d1="2025-01-01", freeze="2026-09-11", cap_pages=1, log=lambda _: None
    )
    assert list(df.columns) == [*inat.COLUMNS, *inat.EXTRA_COLUMNS]
    assert not df.empty
    assert df["photo_url"].str.contains("/medium.").all()
    print(f"\nlive rows: {len(df)}")


def _changed(i, grade, updated="2026-09-29T10:00:00-07:00", **over):
    return _obs(i, quality_grade=grade, updated_at=updated, **over)


def test_changed_since_sorts_records_into_pool_and_gone():
    first = [_changed(i, "needs_id") for i in range(1000, 800, -1)]
    second = [
        _changed(9, "research"),
        _changed(8, "casual"),
        _changed(7, "needs_id", photos=[]),
        _changed(6, "needs_id", geojson=None),
        _changed(5, "needs_id", updated="2026-09-30T01:00:00+00:00"),
    ]
    sess = FakeSession([first, second])
    rows, gone, newest = changed_since(
        "2026-09-28T12:00:00Z", d1="1900-01-01", session=sess, sleep=0
    )
    assert sorted(rows["id"]) == [5, *range(801, 1001)]
    assert gone == {6: "needs_id", 7: "needs_id", 8: "casual", 9: "research"}
    assert newest == "2026-09-30T01:00:00+00:00"
    first_call, second_call = sess.calls
    assert first_call["quality_grade"] == "needs_id,research,casual"
    assert "photos" not in first_call and "iconic_taxa" not in first_call
    assert first_call["updated_since"].startswith("2026-09-28T12:00:00")
    assert first_call["place_id"] == inat.BC_PLACE_ID and first_call["d1"] == "1900-01-01"
    assert "id_below" not in first_call and second_call["id_below"] == 801


def test_changed_since_nothing_changed_is_one_request():
    sess = FakeSession([])
    rows, gone, newest = changed_since("2026-09-28", d1="1900-01-01", session=sess, sleep=0)
    assert rows.empty and gone == {} and newest is None
    assert list(rows.columns) == [*inat.COLUMNS, *inat.EXTRA_COLUMNS]
    assert len(sess.calls) == 1


class IdRangeSession:
    """Answers counts and only_id pages for the ids in ``api_ids`` that fall in the asked range."""

    def __init__(self, api_ids):
        self.api_ids = sorted(api_ids)
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append(dict(params))
        hit = [i for i in self.api_ids if params["id_above"] < i < params["id_below"]]
        if params["per_page"] == 0:
            return FakeCountResponse(len(hit))
        return FakeResponse([{"id": i} for i in hit[: params["per_page"]]])


class FakeCountResponse(FakeResponse):
    def __init__(self, total):
        super().__init__([])
        self.total = total

    def json(self):
        return {"total_results": self.total, "results": []}


def _reconcile(pool_ids, api_ids, **kw):
    session = IdRangeSession(api_ids)
    return (*reconcile_ids(pool_ids, d1="1900-01-01", session=session, sleep=0, **kw), session)


def test_reconcile_identical_sets_costs_one_request():
    ids = range(1000, 6000)
    gone, missing, used, session = _reconcile(ids, ids)
    assert (gone, missing, used) == (set(), set(), 1)
    call = session.calls[0]
    assert call["id_above"] == 0 and call["id_below"] == 2**31 - 1
    assert call["place_id"] == inat.BC_PLACE_ID
    assert call["quality_grade"] == "needs_id" and "iconic_taxa" not in call


def test_reconcile_finds_a_deleted_id_in_a_large_set_in_log_requests():
    ids = list(range(1000, 51000))
    gone, missing, used, session = _reconcile(ids, [i for i in ids if i != 33333])
    assert (gone, missing) == ({33333}, set())
    assert used < 40
    listing = [c for c in session.calls if c["per_page"] != 0]
    assert len(listing) == 1 and listing[0]["only_id"] == "true"


def test_reconcile_finds_a_missing_id_and_ids_moved_out_of_the_pool():
    pool = [10, 20, 30, 40]
    gone, missing, _, _ = _reconcile(pool, [10, 25, 26, 30, 40])
    assert (gone, missing) == ({20}, {25, 26})


def test_reconcile_splits_a_range_the_pool_has_almost_no_ids_in():
    api = list(range(5000, 5600))
    gone, missing, _, _ = _reconcile([5300], api)
    assert gone == set() and missing == set(api) - {5300}


def test_reconcile_empty_pool_lists_everything():
    gone, missing, used, _ = _reconcile([], [7, 8, 9])
    assert (gone, missing, used) == (set(), {7, 8, 9}, 2)


def test_reconcile_everything_gone_needs_no_listing():
    gone, missing, used, _ = _reconcile([7, 8], [])
    assert (gone, missing, used) == ({7, 8}, set(), 1)


def test_reconcile_raises_past_max_requests():
    ids = list(range(1000, 51000))
    with pytest.raises(RuntimeError, match="more than 3 requests"):
        _reconcile(ids, ids[:-1], max_requests=3)


def test_reconcile_splits_a_range_whose_top_pool_id_is_its_bound():
    # the first split leaves (0, 501) holding pool ids 100 and 500 but 401 API ids; splitting at
    # the median pool id (500) would give back (0, 501) and loop until the request cap
    api = [*range(100, 501), 900]
    gone, missing, used, _ = _reconcile([100, 500, 900], api)
    assert gone == set() and missing == set(range(101, 500))
    assert used < 40


class CountBehindSession(IdRangeSession):
    """Reports a count of 200 for the whole range while the listing holds more (records arrived)."""

    def get(self, url, params=None, timeout=None):
        if params["per_page"] == 0 and params["id_below"] - params["id_above"] > 2**30:
            self.calls.append(dict(params))
            return FakeCountResponse(200)
        return super().get(url, params)


def test_reconcile_full_listing_after_a_stale_count_does_not_call_ids_gone():
    api = list(range(1000, 1210))
    pool = api[:150]
    session = CountBehindSession(api)
    gone, missing, _ = reconcile_ids(pool, d1="1900-01-01", session=session, sleep=0)
    assert gone == set()
    assert missing == set(api) - set(pool)


def test_reconcile_partial_keeps_what_it_found_at_the_cap():
    # two far apart misses: the cap stops the walk after the first, which is still reported
    ids = list(range(1000, 51000))
    api = [i for i in ids if i not in (1500, 50500)]
    gone, missing, used, _ = _reconcile(ids, api, max_requests=20, partial=True)
    assert (gone, missing, used) == ({50500}, set(), 20)
    full, _, _, _ = _reconcile(ids, api, partial=True)
    assert full == {1500, 50500}


def test_region_from_env():
    env = {**os.environ, "WHAT_TO_ID_PLACE_ID": "6712", "WHAT_TO_ID_NOT_IN_PLACE": "7085"}
    code = (
        "from what_to_id import inat, batches;"
        "p = inat.pool_params('Aves', d1='2025-01-01', freeze='2026-09-11');"
        "assert (p['place_id'], p['not_in_place']) == (6712, 7085), p;"
        "assert 'place_id=6712&not_in_place=7085' in batches.identify_url([1])"
    )
    subprocess.run([sys.executable, "-c", code], env=env, check=True)
    assert "not_in_place" not in inat.pool_params("Aves", d1="2025-01-01", freeze="2026-09-11")
