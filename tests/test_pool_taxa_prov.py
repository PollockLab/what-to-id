"""The taxa-by-province file: each province's records per taxa row, read back as the tree does."""

import gzip
import json

import numpy as np
import pandas as pd

from what_to_id import map_points, pool_taxa_prov
from what_to_id.map_points import decode_admin1, decode_points, encode_points

from .embeddings_fixture import TREE, pool_frame


def national():
    frame = pool_frame(range(1, 301))
    frame["admin1"] = np.repeat(["Quebec", "Ontario", "Yukon", None], [100, 150, 1, 49])
    frame.loc[frame.index[:7], "taxon_id"] = None  # Quebec records with no taxon
    return frame


def test_each_provinces_counts_are_its_records_per_taxon():
    blobs, meta = encode_points(national(), TREE)
    blob = blobs[meta["files"]["taxa_prov"]]
    pool = decode_points(blobs, meta)  # in id order, as the frame; the admin1 file in shard order
    assert len(meta["shards"]) == 1  # so shard order is id order
    prov = decode_admin1(blobs, meta)
    own, total = pool_taxa_prov.unpack(blob, n_taxa := len(_taxa(blobs, meta)))
    assert own.shape == (len(meta["admin1"]), n_taxa) and total.sum() == meta["n"] == 300
    rows = {t[2]: k for k, t in enumerate(_taxa(blobs, meta))}
    for k, name in enumerate(meta["admin1"]):
        ids = pool["taxon_id"][prov == name]
        assert total[k] == len(ids)
        want = np.bincount([rows[i] for i in ids.dropna()], minlength=n_taxa)
        assert (own[k] == want).all()
    quebec = meta["admin1"].index("Quebec")
    assert total[quebec] - own[quebec].sum() == 7  # no taxon: in the total, on no row
    assert encode_points(national(), TREE)[0][meta["files"]["taxa_prov"]] == blob  # same bytes


def test_a_shuffled_pool_in_several_shards_counts_as_its_source_frame(monkeypatch):
    monkeypatch.setattr(map_points, "SHARD_MAX", 40)
    rng = np.random.default_rng(5)
    frame = pool_frame(range(1, 301))
    day = pd.Timestamp("2025-01-01") + pd.to_timedelta(rng.integers(0, 600, 300), unit="D")
    frame["observed_on"] = [d.date().isoformat() for d in day]
    frame["admin1"] = rng.choice(["Quebec", "Ontario", "Yukon"], 300)
    frame = frame.sample(frac=1, random_state=5).reset_index(drop=True)  # not in id order
    blobs, meta = encode_points(frame, TREE)
    assert len(meta["shards"]) > 2  # so shard order is not the frame's
    taxa = _taxa(blobs, meta)
    own, total = pool_taxa_prov.unpack(blobs[meta["files"]["taxa_prov"]], len(taxa))
    got = {
        (name, taxa[r][2]): int(own[k, r])
        for k, name in enumerate(meta["admin1"])
        for r in np.flatnonzero(own[k])
    }
    assert got == frame.groupby(["admin1", "taxon_id"]).size().to_dict()
    assert dict(zip(meta["admin1"], total.tolist(), strict=True)) == {
        n: int((frame["admin1"] == n).sum()) for n in meta["admin1"]
    }


def test_a_pool_without_provinces_has_no_such_file():
    blobs, meta = encode_points(pool_frame(range(1, 301)), TREE)
    assert "files" not in meta and not [n for n in blobs if "prov" in n]


def test_empty_provinces_and_rows_past_the_table_round_trip():
    taxon = np.array([0, 2, 2, 9, 1], dtype="<u2")  # 9: past a table of 3 rows, so no taxon
    blob = pool_taxa_prov.pack(taxon, np.array([2, 2, 2, 2, 0], dtype="u1"), 3, 4)
    own, total = pool_taxa_prov.unpack(blob, 3)
    assert own.tolist() == [[0, 1, 0], [0, 0, 0], [1, 0, 2], [0, 0, 0]]
    assert total.tolist() == [1, 0, 4, 0]


def _taxa(blobs, meta):
    return json.loads(gzip.decompress(blobs[meta["taxa"]]))
