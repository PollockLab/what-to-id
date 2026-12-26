"""Level 3's order and card words in the first lists: the arithmetic of identify_gaps.js and
identify_www.js at their defaults."""

import numpy as np

from what_to_id import pool_first_narrow as fn

TAXA = [["Apis c", "", 7], ["Bombus a", "", 8], ["Bombus b", "", 9], ["Apis c", "", 0]]
LISTED = [[7, 1, 3], [9, 3, 2]]  # Apis c listed in Canada, Bombus b in the third tier


def test_the_margin_is_the_one_the_why_file_rounds_to():
    got = fn.margin_codes([0.012, 0.0, np.nan, 0.254, 0.2551, 9.0], 0.005)
    assert got.tolist() == [10, 0, 255, 255, 255, 1270]  # 51 steps read as none, as in the page


def test_risk_weighs_the_runner_up_by_its_margin():
    look = np.array(["Apis c", "Bombus a", "Bombus a", "Bombus a", None], dtype=object)
    runner = np.array(["Bombus a", "Apis c", "Apis c", None, None], dtype=object)
    got = fn.risk(look, runner, np.array([0, 0, 255, 0, 255]), TAXA, LISTED)
    assert got.tolist() == [0.5, 0.5, 0, 0, 0]  # no margin: the suggestion alone
    near, far = fn.risk(look[1:3], runner[1:3], np.array([5, 60]), TAXA, LISTED)
    assert 0.5 > near > far > 0
    assert fn.risk(["Bombus b"], [None], np.array([255]), TAXA, LISTED).tolist() == [1 / 3]


def test_scores_add_the_four_defaults():
    got = fn.scores(
        np.array([0, 50, 0, 0]), 100, np.array([0, 0, 1, 0]), np.array([0, 0, 0, 1.0]),
        np.array([-1, 0, 20_000, 10_000]), 40, 100,
    )  # fmt: skip
    assert np.allclose(got, [0.4, 0.6, 1.4, 1.2])
