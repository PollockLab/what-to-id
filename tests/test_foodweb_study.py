import pytest

from what_to_id import foodweb_study

ROW = {
    "photo_id": "1", "obs_id": "10", "photo_url": "u", "photo_position": "0",
    "predator_rank_d64": "3", "in_index": "true", "predator_class": "Aves",
    "predator_order": "Strigiformes", "slice": "census", "weight": "1", "manifest_version": "v",
}  # fmt: skip


def test_build_carries_the_predators_class_and_order():
    p = foodweb_study.build([ROW])["photos"]["1"]
    assert (p["c"], p["od"]) == ("Aves", "Strigiformes")


@pytest.mark.parametrize("col", ["predator_class", "predator_order"])
def test_build_names_the_csv_and_the_missing_column(col):
    row = {k: v for k, v in ROW.items() if k != col}
    with pytest.raises(ValueError, match=f"m.csv: no {col} column"):
        foodweb_study.build([row], "m.csv")


def test_build_checks_the_header_once_so_a_later_row_is_not_the_header():
    assert foodweb_study.build([ROW, {**ROW, "photo_id": "2"}])["photos"].keys() == {"1", "2"}
    assert foodweb_study.build([])["photos"] == {}
