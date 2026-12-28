"""The look-alikes table: one call a taxon, a rerun that goes on, and the file the page reads."""

import gzip
import json

import pytest
import requests

from what_to_id import look_alikes


class Session:
    """Answers each taxon with the status or error listed for it, else five look-alikes."""

    def __init__(self, bad=()):
        self.bad, self.asked = dict(bad), []

    def get(self, url, params, timeout):
        assert params["place_id"] == 6712  # Canada
        t = params["taxon_id"]
        self.asked.append(t)
        if isinstance(self.bad.get(t), Exception):
            raise self.bad[t]
        r = requests.Response()
        r.status_code = self.bad.get(t, 200)
        r._content = json.dumps(
            {"results": [{"count": 9 - k, "taxon": {"id": t * 10 + k}} for k in range(5)]}
        ).encode()
        return r


def test_a_rerun_asks_only_for_what_the_table_lacks(tmp_path):
    path, waits = tmp_path / "t.jsonl", []
    first = Session({2: 422, 3: 503, 4: requests.ConnectionError()})
    assert look_alikes.collect([1, 2, 3, 4, 1], path, first, waits.append) == 2
    assert first.asked == [1, 2, 3, 4] and min(waits) >= 4 and waits[3] > waits[2]
    assert look_alikes.read_table(path) == {1: [[10, 9], [11, 8], [12, 7], [13, 6]], 2: []}
    with path.open("a") as f:
        f.write("[9, [1")  # stopped in the middle of a line
    again = Session()
    assert look_alikes.collect([1, 2, 3, 4], path, again, waits.append) == 0
    assert again.asked == [3, 4] and list(look_alikes.read_table(path)) == [1, 2, 3, 4]


def test_it_stops_when_inaturalist_keeps_refusing(tmp_path):
    session = Session({t: 429 for t in range(1, 50)})
    with pytest.raises(requests.RequestException):
        look_alikes.collect(list(range(1, 50)), tmp_path / "t.jsonl", session, lambda s: None)
    assert len(session.asked) == look_alikes.GIVE_UP


def test_the_file_is_the_same_bytes_for_the_same_table():
    table = {1: [[2, 9], [3, 1]], 4: [], 5: [6]}  # 5: a line from before the counts
    blob = look_alikes.pack(table)
    assert json.loads(gzip.decompress(blob)) == {"1": [[2, 9], [3, 1]], "4": [], "5": [6]}
    assert blob == look_alikes.pack(table)
