"""Agreement between Food web annotators' CSV exports."""

import math

import pytest

from what_to_id import eating_agreement as ea

HEAD = "observation_id,answer,prey\n"


def export(tmp_path, name, rows):
    p = tmp_path / f"{name}.csv"
    p.write_text(HEAD + "".join(f'"{i}","{a}","{y}"\n' for i, a, y in rows))
    return p


def test_alpha_matches_krippendorffs_worked_example():
    # Krippendorff (2011), "Computing Krippendorff's Alpha-Reliability", the binary example with
    # two observers: 4 mismatches in 10 units, 14 zeros and 6 ones, alpha = 1 - 19*4/(14*6) = 0.095
    a = "0010000000"
    b = "1110010100"
    assert ea.alpha([list(p) for p in zip(a, b, strict=True)]) == pytest.approx(0.095, abs=5e-4)


def test_only_photos_with_two_answers_count_and_blanks_are_no_answer(tmp_path):
    one = export(tmp_path, "part-1", [(1, "yes", "Vole"), (2, "no", ""), (3, "yes", "Vole")])
    two = export(tmp_path, "part-2", [(1, "yes", "Mouse"), (2, "yes", ""), (4, "no", "")])
    out = ea.agreement(ea.read_exports([one, two])).set_index("column")
    assert out.loc["answer", "photos"] == 2
    assert out.loc["answer", "same"] == 0.5
    assert out.loc["prey", "photos"] == 1
    assert out.loc["prey", "same"] == 0.0


def test_full_agreement_on_one_value_has_no_alpha(tmp_path):
    files = [export(tmp_path, n, [(1, "yes", ""), (2, "yes", "")]) for n in ("a", "b")]
    out = ea.agreement(ea.read_exports(files)).set_index("column")
    assert out.loc["answer", "same"] == 1.0
    assert math.isnan(out.loc["answer", "alpha"])
    assert out.loc["prey", "photos"] == 0


def test_no_exports_is_an_empty_table():
    assert ea.agreement(ea.read_exports([]))["photos"].tolist() == [0] * len(ea.COLUMNS)


def test_two_files_with_one_name_are_refused(tmp_path):
    p = export(tmp_path, "a", [(1, "yes", "")])
    with pytest.raises(SystemExit):
        ea.main([str(p), str(p)])


def test_against_key_scores_each_annotator_on_the_observers_named_prey(tmp_path):
    import pandas as pd

    key = pd.DataFrame(
        [("1", "preys on", "Columba livia"), ("2", "eats", "Aves"), ("3", "eaten by", "Buteo")],
        columns=["obs_id", "globi", "taxon"],
    )
    a = export(tmp_path, "a", [(1, "yes", "Columba"), (2, "yes", "Turdus"), (3, "yes", "Buteo")])
    b = export(tmp_path, "b", [(1, "no", ""), (4, "yes", "Mus")])
    out = ea.against_key(ea.read_exports([a, b]), key).set_index("annotator")
    # photo 3's field names the predator: not scored
    assert out.loc["a"].tolist()[:3] == [2, 1.0, 0.5]
    assert out.loc["a", "by_observer"] == 0  # a key without the column: none is the observer's
    key["by_observer"] = ["0", "1", "0"]
    own = ea.against_key(ea.read_exports([a, b]), key).set_index("annotator")
    assert own.loc["a", ["by_observer", "same_genus_observer"]].tolist() == [1, 0.0]
    assert out.loc["b", "photos"] == 1 and out.loc["b", "eating"] == 0.0
    assert math.isnan(out.loc["b", "same_genus"])
    assert ea.against_key(ea.read_exports([]), key).empty
