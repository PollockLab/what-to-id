import pandas as pd
import pytest

from what_to_id.assign import assign_keyed
from what_to_id.pool_arms import pool_arms, read_ids

ARMS = ["recency", "gap_first", "similarity", "novelty"]
KEY = b"test-key"


def _pool(ids):
    return pd.DataFrame({"id": ids, "iconic_taxon": "Aves", "user_id": 1})


def test_each_named_pool_record_once_with_the_builds_keyed_list():
    day1, day2 = _pool(range(1, 41)), _pool(range(21, 61))
    out = pool_arms([day1, day2], {5, 30, 55, 999}, ARMS, key=KEY)
    assert out["id"].tolist() == [5, 30, 55]  # 30 is in both days, 999 in neither
    build = assign_keyed(_pool(range(1, 61)), ARMS, key=KEY).set_index("id")["arm"]
    assert out["arm"].tolist() == build.loc[[5, 30, 55]].tolist()


def test_no_pool_record_named_stops():
    with pytest.raises(ValueError, match="none of the ids"):
        pool_arms([_pool(range(1, 5))], {99}, ARMS, key=KEY)
    with pytest.raises(ValueError, match="no pool files"):
        pool_arms([], {1}, ARMS, key=KEY)


def test_read_ids_takes_served_logs_and_identification_tables(tmp_path):
    pd.DataFrame({"id": [1, 2], "label": "A"}).to_parquet(tmp_path / "served.parquet")
    pd.DataFrame({"observation_id": [2, 3]}).to_parquet(tmp_path / "idents.parquet")
    pd.DataFrame({"x": [1]}).to_parquet(tmp_path / "other.parquet")
    assert read_ids([tmp_path / "served.parquet", tmp_path / "idents.parquet"]) == {1, 2, 3}
    with pytest.raises(ValueError, match="no column of"):
        read_ids([tmp_path / "other.parquet"])
