"""Each province's Identify files (`pool_prov`): put back at their records' places in the pool,
every province's together are the pool's files, for every record that has a level."""

import gzip
import json

import numpy as np
import pytest

from what_to_id import page_identify, pool_first_prov, pool_prov, site_files
from what_to_id.identify import NARROW

from . import test_identify_browser as ib
from .embeddings_fixture import pool_frame
from .test_identify_fit_browser import write_ranges

N = 600
PLACES = ["Ontario", "Quebec", "Ontario", None, "Prince Edward Island"]


def build(root, places, levels=None):
    frame = pool_frame(np.random.default_rng(1).choice(2**32 - 2, N, replace=False) + 1)
    if places:
        frame["admin1"] = np.resize(np.array(places, dtype=object), N)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(page_identify, "PLACE_ID", 6712)
        score = np.random.default_rng(2).normal(size=N).astype("float32")
        ib.serve(root, frame, score, ranges=write_ranges, levels=levels)[0].shutdown()
    return site_files.read_meta((root / site_files.MAP_NAME).read_text())


def test_every_provinces_files_together_are_the_pools(tmp_path):
    meta = build(tmp_path, PLACES)
    files = meta["files"]

    def raw(key):
        return gzip.decompress((tmp_path / files[key]).read_bytes())

    def planes(key, n, end=""):
        """A file's JSON and its byte planes over n records."""
        blob = raw(key + end)
        at = pool_prov._head(blob) if pool_prov.OVER[key][1] and not end else 0
        return blob[:at], np.frombuffer(blob, "u1", offset=at).reshape(-1, n)

    levels = np.frombuffer(raw("levels"), "u1")
    kind = levels & 15
    assert {"range", "fit", "looks", "why", "rank", "pct", "places"} <= files.keys()
    over = {
        k: kind > -1 if v[0] is None else np.isin(kind, v[0]) for k, v in pool_prov.OVER.items()
    }
    back = {k: np.zeros_like(planes(k, over[k].sum())[1]) for k in over}
    fit = np.unpackbits(np.frombuffer(raw("fit"), "u1"), bitorder="little")[
        : (kind == NARROW).sum()
    ]
    seen, fits, ids = np.zeros(N, int), np.zeros_like(fit), []
    rows = raw("rows")
    head = json.loads(rows[4 : pool_prov._head(rows)])
    assert set(meta["admin1"]) == {"Ontario", "Quebec", "Prince Edward Island", "Unknown"}
    for (state, mine), name in zip(
        pool_first_prov.states(pool_first_prov.read(tmp_path)), meta["admin1"], strict=True
    ):
        end = "_" + state
        own = raw("levels" + end)
        m = len(own) // 5
        at = np.cumsum(np.frombuffer(own, "u1", 4 * m).reshape(4, m).T.copy().view("<u4").ravel())
        assert (np.frombuffer(own, "u1", offset=4 * m) == levels[at]).all()
        assert (at == np.flatnonzero(mine & (kind > 0))).all()
        seen[at] += 1
        for k in over:
            mask = np.zeros(N, bool)
            mask[at] = True
            back[k][:, mask[over[k]]] = planes(k, (mask & over[k]).sum(), end)[1]
        three = mask[kind == NARROW]
        fits[three] = np.unpackbits(np.frombuffer(raw("fit" + end), "u1"), bitorder="little")[
            : three.sum()
        ]
        part = raw("rows" + end)
        cut = pool_prov._head(part)
        mine_head = json.loads(part[4:cut])
        assert mine_head["prov"] == {
            "name": name,
            "all": int(mine.sum()),
            "n3": int((kind == NARROW).sum()),
        }
        assert mine_head | {"n": head["n"]} == head | {"prov": mine_head["prov"]}
        assert mine_head["n"] == m and part.endswith(rows[len(rows) - 4 * head["taxa"] :])
        body = np.frombuffer(part, "u1", len(part) - 4 * head["taxa"] - cut, cut).reshape(-1, m)
        ids.append((at, np.cumsum(body[:4].T.copy().view("<u4").ravel()), body[4:]))
    assert (seen == (kind > 0)).all()  # each record with a level in one province's files
    for k in over:
        json_, want = planes(k, over[k].sum())
        assert json_ == (raw(k + pool_prov.HEAD) if json_ else b"")
        assert (back[k] == want)[:, (kind > 0)[over[k]]].all(), k
    assert (fits == fit).all()
    cut = pool_prov._head(rows)
    body = np.frombuffer(rows, "u1", len(rows) - 4 * head["taxa"] - cut, cut).reshape(-1, head["n"])
    place = np.cumsum(kind > 0) - 1  # a pool record's row
    for at, got, rest in ids:
        assert (got == np.cumsum(body[:4].T.copy().view("<u4").ravel())[place[at]]).all()
        assert (rest == body[4:, place[at]]).all()


def test_a_pool_without_provinces_gets_no_such_file(tmp_path):
    files = build(tmp_path, None)["files"]
    assert "rows" in files and "admin1" not in files
    assert not [k for k in files if pool_prov.PROV in k or k.endswith(pool_prov.HEAD)]


def test_a_level_no_record_has_leaves_its_files_to_the_pool(tmp_path):
    files = build(tmp_path, PLACES, np.ones(N, "int8"))["files"]
    assert "rows_prov=Ontario" in files and "places_prov=Ontario" in files
    assert files["rows_prov=Ontario"].startswith("pool-rows-prov-ontario.")
    assert files["rows_prov=Quebec"].startswith("pool-rows-prov-quebec.")
    assert files["rows_prov=Prince%20Edward%20Island"].startswith(
        "pool-rows-prov-prince-edward-island."
    )
    assert "rank" in files and not [k for k in files if k.startswith(("rank_", "pct_", "looks_"))]
