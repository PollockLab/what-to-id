import pandas as pd
import pyarrow.parquet as pq
import pytest
import requests

from what_to_id import blitz_ids
from what_to_id.blitz_ids import API

PROJECT = 319905
IDENTS = f"{API}/identifications"
OBS = f"{API}/observations"


class FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            err = requests.HTTPError(f"{self.status_code}")
            err.response = self
            raise err

    def json(self):
        return self._payload


class FakeSession:
    """Maps a URL to a queue of responses; each ``get`` pops the next one for that URL."""

    def __init__(self, routes):
        self.routes = {url: list(pages) for url, pages in routes.items()}
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        queue = self.routes.get(url)
        if not queue and url.startswith(blitz_ids.WWW):
            return FakeResponse({}, status=404)  # no add time queued: the pull goes on without it
        if not queue:
            raise AssertionError(f"no fake response queued for {url}")
        return queue.pop(0)


def _ident(ident_id, user_id, obs_id, added_by=None, project=PROJECT):
    """The keys a real /v1/identifications result carries, trimmed to what the module reads."""
    pos = []
    if added_by is not None:
        po_id = obs_id * 10
        pos = [
            {"id": po_id, "project": {"id": project}, "user_id": added_by, "user": {"id": added_by}}
        ]
    return {
        "id": ident_id,
        "created_at": "2026-12-08T10:00:00-08:00",
        "current": True,
        "category": "improving",
        "own_observation": False,
        "taxon_id": 47219,
        "user": {"id": user_id, "login": f"u{user_id}"},
        "observation": {
            "id": obs_id,
            "quality_grade": "needs_id",
            "user": {"id": 99},
            "project_observations": pos,
        },
    }


def _page(*idents):
    return FakeResponse({"total_results": len(idents), "results": list(idents)})


def _members(*user_ids):
    return FakeResponse({"results": [{"user_id": u, "user": {"id": u}} for u in user_ids]})


def _obs(obs_id, added_by, project=PROJECT):
    return {
        "id": obs_id,
        "project_observations": [{"project": {"id": project}, "user_id": added_by}],
    }


def _session(members, *ident_pages, obs_pages=None):
    return FakeSession(
        {
            f"{API}/projects/{PROJECT}/members": [_members(*members)],
            OBS: list(obs_pages or [_page()]),
            IDENTS: list(ident_pages),
        }
    )


def _pull(sess, out, d1="2027-01-10", d2="2027-01-31", prev=None):
    return blitz_ids.pull(str(PROJECT), d1, d2, out, prev=prev, session=sess, sleep=0)


def _add(obs_id, at="2026-12-08T18:00:03.137Z", ident=1, project=PROJECT):
    """www.inaturalist.org/observations/<id>.json, trimmed: the only place the add's time shows."""
    po = {
        "id": obs_id * 10,
        "project_id": project,
        "created_at": at,
        "curator_identification_id": ident,
    }
    return FakeResponse({"id": obs_id, "project_observations": [{"id": 7, "project_id": 1}, po]})


def _www(obs_id):
    return f"{blitz_ids.WWW}/observations/{obs_id}.json"


def test_pages_with_id_above(monkeypatch):
    monkeypatch.setattr(blitz_ids, "PER_PAGE", 2)
    sess = FakeSession(
        {IDENTS: [_page(_ident(5, 1, 50), _ident(9, 1, 90)), _page(_ident(12, 1, 120))]}
    )
    rows = blitz_ids.fetch_identifications(
        1, PROJECT, "2027-01-10", "2027-01-31", session=sess, per_page=2, sleep=0
    )
    assert [r["identification_id"] for r in rows] == [5, 9, 12]
    assert [c[1]["id_above"] for c in sess.calls] == [0, 9]
    assert all("page" not in c[1] for c in sess.calls)
    assert sess.calls[0][1]["place_id"] == blitz_ids.BC_PLACE_ID


def test_link_site_other_none(tmp_path):
    out = tmp_path / "ids.parquet"
    sess = _session(
        [10],
        _page(
            _ident(1, 10, 100, added_by=10),
            _ident(2, 10, 200, added_by=77),
            _ident(3, 10, 300),
            _ident(4, 10, 400, added_by=10, project=1),  # in another project only
        ),
    )
    frame, members = _pull(sess, out)
    assert members == 1
    assert list(frame["link"]) == ["site", "other", "none", "none"]
    assert list(frame["in_project"]) == [True, True, False, False]
    assert list(frame["added_by"][:2]) == [10, 77]
    assert frame["added_by"].isna().tolist() == [False, False, True, True]
    disk = pd.read_parquet(out)
    assert list(disk.columns) == list(blitz_ids.COLUMNS)
    meta = pq.read_schema(out).metadata
    assert meta[b"project_id"] == b"319905"
    assert meta[b"d1"] == b"2027-01-10"
    assert meta[b"d2"] == b"2027-01-31"
    assert b"pulled_at" in meta


def test_no_members_raises_and_writes_nothing(tmp_path):
    out = tmp_path / "ids.parquet"
    sess = _session([])
    with pytest.raises(ValueError, match="no members"):
        _pull(sess, out)
    assert not out.exists()
    assert list(tmp_path.iterdir()) == []


def test_http_error_mid_pull_writes_nothing(tmp_path):
    out = tmp_path / "ids.parquet"
    sess = _session([10, 11], _page(_ident(1, 10, 100)), FakeResponse({}, status=500))
    with pytest.raises(requests.HTTPError):
        _pull(sess, out)
    assert list(tmp_path.iterdir()) == []


def test_zero_identifications_writes_empty_table(tmp_path):
    out = tmp_path / "ids.parquet"
    frame, members = _pull(_session([10], _page()), out)
    assert members == 1
    assert len(frame) == 0
    disk = pd.read_parquet(out)
    assert len(disk) == 0
    assert list(disk.columns) == list(blitz_ids.COLUMNS)
    assert str(disk["identification_id"].dtype) == "int64"
    assert str(disk["added_by"].dtype) == "Int64"
    assert str(disk["created_at"].dtype) == "datetime64[ns, UTC]"
    assert str(disk["in_project"].dtype) == "bool"


def test_no_end_date_leaves_d2_out_of_the_request(tmp_path):
    sess = _session([10], _page(_ident(5, 10, 50)))
    frame, _ = blitz_ids.pull(
        str(PROJECT), "2026-12-08", None, tmp_path / "ids.parquet", session=sess, sleep=0
    )
    assert frame["created_at"].iloc[0] == pd.Timestamp("2026-12-08T18:00:00Z")
    idents = [c[1] for c in sess.calls if c[0].endswith("/identifications")]
    assert idents and all("d2" not in c and c["d1"] == "2026-12-08" for c in idents)


def test_adders_who_never_joined_are_pulled(tmp_path):
    obs = [_page(_obs(50, 10), _obs(60, 20), _obs(80, 30, project=1))]
    sess = _session([10], _page(_ident(5, 10, 50, 10)), _page(_ident(6, 20, 60, 20)), obs_pages=obs)
    frame, people = _pull(sess, tmp_path / "ids.parquet")
    assert people == 2
    assert sorted(frame["user_id"]) == [10, 20]


def test_adders_page_with_id_above():
    sess = FakeSession({OBS: [_page(_obs(50, 10), _obs(60, 20)), _page(_obs(70, 20))]})
    assert blitz_ids.fetch_adders(PROJECT, session=sess, per_page=2, sleep=0) == {10, 20}
    assert [c[1]["id_above"] for c in sess.calls] == [0, 60]


@pytest.mark.parametrize(
    ("d1", "d2"), [("2027-02-01", "2027-01-31"), ("2027-1-1", "2027-01-31"), ("2027-01-10", "soon")]
)
def test_bad_dates_rejected(tmp_path, d1, d2):
    out = tmp_path / "ids.parquet"
    with pytest.raises(ValueError, match="d1|d2"):
        _pull(FakeSession({}), out, d1=d1, d2=d2)
    assert not out.exists()


def test_main_prints_summary_and_defaults(tmp_path, monkeypatch, capsys):
    seen = {}

    def fake_pull(project, d1, d2, out, **kw):
        seen.update(project=project, d1=d1, d2=d2)
        frame = pd.DataFrame({"link": ["site", "none", "none"]})
        return frame, 4

    monkeypatch.setattr(blitz_ids, "pull", fake_pull)
    assert blitz_ids.main(["--out", str(tmp_path / "x.parquet")]) == 0
    assert seen == {"project": "319905", "d1": blitz_ids.SINCE, "d2": None}
    assert "4 people, 3 identifications (site 1, other 0, none 2)" in capsys.readouterr().out


def test_add_time_read_once_and_kept_from_the_earlier_table(tmp_path):
    out = tmp_path / "ids.parquet"
    idents = _page(_ident(1, 10, 100, added_by=10), _ident(2, 10, 300))
    sess = _session([10], idents)
    sess.routes[_www(100)] = [_add(100)]
    frame, _ = _pull(sess, out)
    assert frame["added_at"][0] == pd.Timestamp("2026-12-08T18:00:03.137Z")
    assert (frame["added_at"][0] - frame["created_at"][0]).total_seconds() == pytest.approx(3.137)
    assert frame["add_identification_id"].tolist()[0] == 1
    assert frame["added_at"].isna().tolist() == [False, True]
    assert list(pd.read_parquet(out).columns) == list(blitz_ids.COLUMNS)
    again = _session([10], _page(_ident(1, 10, 100, added_by=10), _ident(2, 10, 300)))
    frame2, _ = _pull(again, tmp_path / "next.parquet", prev=out)
    assert frame2["added_at"].tolist()[0] == frame["added_at"].tolist()[0]
    assert not [c for c in again.calls if c[0].startswith(blitz_ids.WWW)]


def test_add_time_failure_keeps_the_identifications(tmp_path, capsys):
    out = tmp_path / "ids.parquet"
    sess = _session([10], _page(_ident(1, 10, 100, added_by=10), _ident(2, 10, 200, added_by=10)))
    sess.routes[_www(100)] = [FakeResponse({}, status=503)]
    frame, _ = _pull(sess, out)
    assert len(frame) == 2 and frame["added_at"].isna().all()
    assert "add times: stopped after 0 of 2" in capsys.readouterr().out
    assert out.exists()


def test_add_time_cap_and_old_table_without_the_columns(tmp_path, monkeypatch):
    old = tmp_path / "old.parquet"
    pd.DataFrame({"identification_id": [1]}).to_parquet(old)
    monkeypatch.setattr(blitz_ids, "ADDS_CAP", 1)
    sess = _session([10], _page(_ident(1, 10, 100, added_by=10), _ident(2, 10, 200, added_by=10)))
    sess.routes[_www(100)] = [_add(100)]
    frame, _ = _pull(sess, tmp_path / "ids.parquet", prev=old)
    assert frame["added_at"].isna().tolist() == [False, True]
