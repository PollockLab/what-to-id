import numpy as np
import pandas as pd
import pytest

from what_to_id import analysis, confirmatory

ARMS = ["recency", "gap_first", "similarity", "novelty"]
SERVED = pd.DataFrame(
    {
        "id": list(range(1, 9)),
        "arm": [a for a in ARMS for _ in range(2)],
        "cell_score": [0.1, 0.2, 0.9, 0.8, 0.3, 0.4, 0.5, 0.6],
    }
)
USERS = list(range(10, 16))
KW = {"start": "2026-11-01", "cutoff": "2026-12-01", "users": USERS}


def _idents():
    """Participant IDs on records observed by user 99, who is not a participant."""
    rows = []
    for user in USERS:
        for rec in (1, 3, 4, 5, 7):
            if (user + rec) % 3:
                rows.append((rec, user, "2026-11-02T12:00:00Z", "species", 99))
    return pd.DataFrame(rows, columns=["id", "user_id", "created_at", "taxon_rank", "observer_id"])


def test_each_tested_list_has_its_pinned_primary_outcome():
    assert confirmatory.PRIMARY == {
        "gap_first": "cell_score",
        "similarity": "none",
        "novelty": "none",
    }
    assert confirmatory.primary_outcome("gap_first") == "cell_score"
    res = confirmatory.confirmatory(_idents(), SERVED, control="recency", reps=200, **KW)
    prim = res[res["role"] == "primary"].set_index("arm")["outcome"].to_dict()
    assert prim == {"gap_first": "weighted", "similarity": "plain"}
    explo = res[res["role"] == "exploratory"].set_index("arm")["outcome"].to_dict()
    assert explo == {"novelty": "plain"}
    sec = res[res["role"] == "secondary"].set_index("arm")["outcome"].to_dict()
    assert sec == {"gap_first": "plain", "novelty": "weighted", "similarity": "weighted"}
    weighted = analysis.identifier_counts(_idents(), SERVED, weight="cell_score", **KW)
    want = analysis.analyse(weighted, control="recency", reps=200).set_index("arm")
    got = res[res["role"] == "primary"].set_index("arm")
    assert got.loc["gap_first", "p_signflip"] == want.loc["gap_first", "p"]
    assert got.loc["gap_first", "p_sign"] == want.loc["gap_first", "p_sign"]
    assert got.loc["gap_first", "mean_diff"] == pytest.approx(want.loc["gap_first", "mean_diff"])


def _record_p(arm, weight, alternative):
    w = None if weight == "none" else weight
    totals = analysis.record_totals(_idents(), SERVED, weight=w, **KW)
    return analysis.record_shuffle_p(
        totals, SERVED, arm=arm, control="recency", reps=200, seed=7, alternative=alternative
    )


def test_primary_p_is_the_one_sided_record_level_p_and_holm_runs_over_h1_and_h2():
    res = confirmatory.confirmatory(_idents(), SERVED, control="recency", reps=200, seed=7, **KW)
    assert list(res["role"]) == ["primary"] * 2 + ["exploratory"] + ["secondary"] * 3
    prim = res[res["role"] == "primary"].set_index("arm")
    assert confirmatory.HOLM_FAMILY == ("gap_first", "similarity")
    want = {
        arm: _record_p(arm, confirmatory.PRIMARY[arm], "greater")
        for arm in ("gap_first", "similarity")
    }
    assert prim["p"].to_dict() == pytest.approx(want)
    assert prim["p_holm"].to_dict() == pytest.approx(analysis.holm(want))
    assert list(res.columns) == list(confirmatory.COLUMNS)


def test_h3_is_exploratory_two_sided_and_unadjusted():
    res = confirmatory.confirmatory(_idents(), SERVED, control="recency", reps=200, seed=7, **KW)
    h3 = res[res["role"] == "exploratory"].set_index("arm")
    assert list(h3.index) == ["novelty"] and h3.loc["novelty", "outcome"] == "plain"
    assert h3.loc["novelty", "p"] == pytest.approx(_record_p("novelty", "none", "two-sided"))
    assert np.isnan(h3.loc["novelty", "p_holm"])
    sec = res[res["role"] == "secondary"].set_index("arm")
    for arm in confirmatory.PRIMARY:
        other = "none" if confirmatory.PRIMARY[arm] == "cell_score" else "cell_score"
        assert sec.loc[arm, "p"] == pytest.approx(_record_p(arm, other, "two-sided"))


def test_an_id_on_the_identifiers_own_record_does_not_count():
    idents = _idents()
    own = pd.DataFrame(
        [(2, 10, "2026-11-02T12:00:00Z", "species", 10)], columns=list(idents.columns)
    )
    with_own = pd.concat([idents, own], ignore_index=True)
    for weight in (None, "cell_score"):
        base = analysis.identifier_counts(idents, SERVED, weight=weight, **KW)
        got = analysis.identifier_counts(with_own, SERVED, weight=weight, **KW)
        pd.testing.assert_frame_equal(got, base)
        base_totals = analysis.record_totals(idents, SERVED, weight=weight, **KW)
        got_totals = analysis.record_totals(with_own, SERVED, weight=weight, **KW)
        pd.testing.assert_series_equal(got_totals, base_totals)
    # The same ID on someone else's record counts.
    other = with_own.assign(observer_id=with_own["observer_id"].where(with_own["id"] != 2, 99))
    assert analysis.identifier_counts(other, SERVED, **KW).loc[10, "recency"] == 2
    with pytest.raises(ValueError, match="observer_id"):
        analysis.identifier_counts(idents.drop(columns="observer_id"), SERVED, **KW)


def test_the_family_needs_participants():
    kw = {k: v for k, v in KW.items() if k != "users"}
    for users in (None, []):
        with pytest.raises(ValueError, match="participants only"):
            confirmatory.confirmatory(_idents(), SERVED, control="recency", users=users, **kw)


def test_a_list_with_nothing_served_stops_the_family():
    served = SERVED[SERVED["arm"] != "novelty"]
    with pytest.raises(ValueError, match=r"no served records: \['novelty'\]"):
        confirmatory.confirmatory(_idents(), served, control="recency", reps=10, **KW)


def test_holm_runs_over_the_h1_and_h2_p_values_only():
    def frame(ps):
        # p_signflip is set to 1 so a Holm over it instead of p would show.
        rows = [
            {c: 0 for c in analysis.RESULT_COLUMNS}
            | {"arm": a, "control": "recency", "p": p, "p_signflip": 1.0}
            for a, p in ps.items()
        ]
        return pd.DataFrame(rows).assign(p_holm=1.0)

    plain = frame({"gap_first": 0.001, "similarity": 0.02, "novelty": 0.04})
    weighted = frame({"gap_first": 0.01, "similarity": 0.0001, "novelty": 0.0002})
    res = confirmatory.family({"none": plain, "cell_score": weighted}).set_index(["role", "arm"])
    prim = res.loc["primary"]
    assert sorted(prim.index) == ["gap_first", "similarity"]
    # Holm over two: 0.01 * 2 and max(0.02, 0.02 * 1). Over three it would be 0.03 and 0.04.
    assert prim.loc["gap_first", "p_holm"] == pytest.approx(0.02)
    assert prim.loc["similarity", "p_holm"] == pytest.approx(0.02)
    assert res.loc["exploratory"].loc["novelty", "p"] == 0.04
    assert np.isnan(res.loc["exploratory"].loc["novelty", "p_holm"])
    assert res.loc["secondary", "p_holm"].isna().all()
    assert res.loc["secondary"].loc["similarity", "p"] == 0.0001
    with pytest.raises(ValueError, match="missing weightings"):
        confirmatory.family({"none": plain})


def test_a_list_with_no_pinned_outcome_fails_and_names_the_list():
    served = SERVED.assign(arm=SERVED["arm"].replace({"novelty": "surprise"}))
    with pytest.raises(ValueError, match="no primary outcome pinned for list 'surprise'"):
        confirmatory.confirmatory(_idents(), served, control="recency", reps=10, **KW)
    with pytest.raises(ValueError, match="'surprise'"):
        confirmatory.primary_outcome("surprise")
    with pytest.raises(ValueError, match="control arm"):
        confirmatory.confirmatory(_idents(), SERVED, control="nope", reps=10, **KW)


def test_cli_default_is_the_confirmatory_family(tmp_path, capsys):
    _idents().to_parquet(tmp_path / "i.parquet")
    SERVED.to_parquet(tmp_path / "s.parquet")
    args = ["--idents", str(tmp_path / "i.parquet"), "--served", str(tmp_path / "s.parquet")]
    args += ["--control", "recency", "--start", KW["start"], "--cutoff", KW["cutoff"]]
    with pytest.raises(SystemExit):
        analysis.main([*args, "--reps", "100"])
    assert "give --users" in capsys.readouterr().err
    (tmp_path / "u.txt").write_text("\n".join(map(str, USERS)))
    args += ["--users", str(tmp_path / "u.txt")]
    assert analysis.main([*args, "--reps", "100"]) == 0
    out = capsys.readouterr().out
    assert analysis.PRIMARY_NOTE in out and analysis.RECORD_NOTE not in out
    lines = out.splitlines()
    head = next(ln for ln in lines if ln.startswith("| arm |"))
    cols = [c.strip() for c in head.strip("|").split("|")]
    assert cols == list(confirmatory.COLUMNS)
    rows = [[c.strip() for c in ln.strip("|").split("|")] for ln in lines if ln.startswith("| ")]
    body = [r for r in rows if r[0] in ARMS]
    assert [r[:4] for r in body if r[3] != "secondary"] == [
        ["gap_first", "recency", "weighted", "primary"],
        ["similarity", "recency", "plain", "primary"],
        ["novelty", "recency", "plain", "exploratory"],
    ]
    assert all(r[cols.index("p_holm")] == "nan" for r in body if r[3] != "primary")
    assert np.isfinite([float(r[cols.index("p")]) for r in body]).all()


def test_ratio_interval_exact_ordered_and_seeded():
    counts = pd.DataFrame({"recency": [1, 2, 3, 4], "novelty": [2, 2, 6, 6]})
    ratio, lo, hi = confirmatory.ratio_interval(counts, "novelty", "recency", reps=500, seed=3)
    assert ratio == 1.6 and lo <= ratio <= hi
    assert (ratio, lo, hi) == confirmatory.ratio_interval(
        counts, "novelty", "recency", reps=500, seed=3
    )


def test_ratio_interval_is_nan_without_a_control_total_or_two_participants():
    zero = pd.DataFrame({"recency": [0, 0, 0], "novelty": [1, 2, 3]})
    one = pd.DataFrame({"recency": [2], "novelty": [3]})
    for counts in (zero, one):
        got = confirmatory.ratio_interval(counts, "novelty", "recency", reps=100, seed=0)
        assert all(np.isnan(got))


def test_ratio_interval_one_sided_gives_a_lower_bound_only():
    counts = pd.DataFrame({"recency": [1, 2, 3, 4], "novelty": [2, 2, 6, 6]})
    kw = {"reps": 500, "seed": 3}
    _, lo2, hi2 = confirmatory.ratio_interval(counts, "novelty", "recency", **kw)
    ratio, lo1, hi1 = confirmatory.ratio_interval(
        counts, "novelty", "recency", one_sided=True, **kw
    )
    assert hi1 == np.inf and 0 <= lo1 <= ratio and lo1 >= lo2 and hi2 < np.inf


def test_ratio_interval_all_nan_bootstrap_and_zero_numerator():
    # Control is nonzero for one participant only: most resamples have a zero control total.
    counts = pd.DataFrame({"recency": [0, 0, 0, 5], "novelty": [1, 2, 3, 4]})
    ratio, lo, hi = confirmatory.ratio_interval(counts, "novelty", "recency", reps=200, seed=1)
    assert ratio == 2.0 and (np.isnan(lo) or lo <= ratio <= hi)
    # No resample has a finite studentised ratio (every participant counts the same): no bounds.
    flat = pd.DataFrame({"recency": [2, 2], "novelty": [2, 2]})
    got = confirmatory.ratio_interval(flat, "novelty", "recency", reps=50, seed=0)
    assert got[0] == 1.0 and np.isnan(got[1:]).all()
    zero_list = pd.DataFrame({"recency": [1, 2, 3], "novelty": [0, 0, 0]})
    ratio, lo, hi = confirmatory.ratio_interval(
        zero_list, "novelty", "recency", reps=100, seed=0, one_sided=True
    )
    # A list with no count has no spread to studentise by: ratio 0, no bounds.
    assert ratio == 0.0 and np.isnan([lo, hi]).all()


def test_primary_rows_report_a_lower_bound_and_the_rest_two_sided_intervals():
    res = confirmatory.confirmatory(_idents(), SERVED, control="recency", reps=200, seed=7, **KW)
    one_sided = res["role"].eq("primary")
    assert one_sided.sum() == 2
    assert np.isinf(res.loc[one_sided, "ratio_hi"]).all()
    assert np.isfinite(res.loc[~one_sided, "ratio_hi"].dropna()).all()


def test_ratio_columns_follow_mean_diff_and_leave_the_tests_unchanged():
    res = confirmatory.confirmatory(_idents(), SERVED, control="recency", reps=200, seed=7, **KW)
    cols = list(confirmatory.COLUMNS)
    assert list(res.columns) == cols
    assert cols[cols.index("mean_diff") + 1 : cols.index("p")] == [
        "ratio",
        "ratio_lo",
        "ratio_hi",
        "ratio_exposure",
    ]
    for weight in confirmatory.OUTCOME:
        w = None if weight == "none" else weight
        counts = analysis.identifier_counts(_idents(), SERVED, weight=w, **KW)
        want = analysis.analyse(counts, control="recency", reps=200, seed=7).set_index("arm")
        got = res[res["outcome"] == confirmatory.OUTCOME[weight]].set_index("arm")
        for col in ("total", "total_control", "mean_diff", "p_sign"):
            assert (got[col] == want.loc[got.index, col]).all()
        assert (got["p_signflip"] == want.loc[got.index, "p"]).all()
        for arm in got.index:
            assert got.loc[arm, "ratio"] == pytest.approx(
                counts[arm].sum() / counts["recency"].sum()
            )
    primary = res[res["role"] == "primary"].set_index("arm")
    assert primary.loc["gap_first", "p"] == _record_p("gap_first", "cell_score", "greater")


def _one_id(n):
    rows = [(1, 10, "2026-11-02T12:00:00Z", "species", 99)][:n]
    return pd.DataFrame(rows, columns=["id", "user_id", "created_at", "taxon_rank", "observer_id"])


def test_participants_without_ids_count_in_n_identifiers():
    idents = _idents()
    idents = idents[idents["user_id"] != USERS[0]]
    res = confirmatory.confirmatory(idents, SERVED, control="recency", reps=200, **KW)
    assert set(res["n_identifiers"]) == {len(USERS)}


def test_no_counted_ids_raises():
    with pytest.raises(ValueError, match="no participant has a counted identification"):
        confirmatory.confirmatory(_one_id(0), SERVED, control="recency", reps=50, **KW)


def test_single_identifier_warns():
    with pytest.warns(UserWarning, match="only 1 participant"):
        confirmatory.confirmatory(_one_id(1), SERVED, control="recency", reps=50, **KW)


def test_at_risk_rows_are_secondary_and_outside_holm():
    risk = SERVED.assign(at_risk=[1, 0, 1, 0, 1, 0, 1, 0])
    res = confirmatory.at_risk_rows(_idents(), risk, control="recency", reps=200, **KW)
    assert set(res["arm"]) == {"gap_first", "similarity", "novelty"}
    assert (res["outcome"] == "at_risk").all() and (res["role"] == "secondary").all()
    assert res["p_holm"].isna().all()
    assert list(res.columns) == list(confirmatory.COLUMNS)
    assert "at_risk" not in confirmatory.HOLM_FAMILY
    with pytest.raises(ValueError, match="at_risk"):
        confirmatory.at_risk_rows(_idents(), SERVED, control="recency", **KW)


def _expo(rows):
    """Exposure frame (users by lists) from {user: (recency, gap_first, similarity, novelty)}."""
    return pd.DataFrame.from_dict(rows, orient="index", columns=ARMS)


def test_exposure_ratio_divides_each_count_by_the_records_reviewed():
    counts = pd.DataFrame({"recency": [2, 2], "novelty": [4, 4]}, index=[1, 2])
    # Same counts, but twice the novelty exposure: per reviewed record novelty is no better.
    expo = _expo({1: (2, 0, 0, 4), 2: (2, 0, 0, 4)})
    assert confirmatory.exposure_ratio(counts, expo, "novelty", "recency") == pytest.approx(1.0)
    assert counts["novelty"].sum() / counts["recency"].sum() == 2.0


def test_exposure_ratio_skips_zero_exposure_and_one_list_participants():
    counts = pd.DataFrame({"recency": [2, 3, 5], "novelty": [4, 9, 9]}, index=[1, 2, 3])
    # User 2 reviewed only recency, user 3 only novelty: both drop; user 1 alone gives 4/2 over 2/2.
    expo = _expo({1: (2, 0, 0, 2), 2: (4, 0, 0, 0), 3: (0, 0, 0, 5)})
    assert confirmatory.exposure_ratio(counts, expo, "novelty", "recency") == pytest.approx(2.0)
    # A participant missing from expo has zero exposure everywhere, so none qualifies here.
    assert np.isnan(confirmatory.exposure_ratio(counts, expo.drop(index=1), "novelty", "recency"))
    none = _expo({1: (0, 0, 0, 0), 2: (0, 0, 0, 0), 3: (0, 0, 0, 0)})
    assert np.isnan(confirmatory.exposure_ratio(counts, none, "novelty", "recency"))


def test_exposure_ratio_is_nan_when_the_control_count_is_zero():
    counts = pd.DataFrame({"recency": [0, 0], "novelty": [1, 2]}, index=[1, 2])
    expo = _expo({1: (3, 0, 0, 3), 2: (3, 0, 0, 3)})
    assert np.isnan(confirmatory.exposure_ratio(counts, expo, "novelty", "recency"))


def test_obs_adds_ratio_exposure_without_changing_anything_else():
    obs = pd.DataFrame({"id": range(1, 9), "reviewed_by": [USERS] * 8})
    kw = {"control": "recency", "reps": 200, "seed": 7, **KW}
    base = confirmatory.confirmatory(_idents(), SERVED, **kw)
    with_obs = confirmatory.confirmatory(_idents(), SERVED, obs=obs, **kw)
    assert base["ratio_exposure"].isna().all()
    assert with_obs["ratio_exposure"].notna().any()
    pd.testing.assert_frame_equal(
        base.drop(columns="ratio_exposure"), with_obs.drop(columns="ratio_exposure")
    )
    # Every participant reviewed every served record, so equal exposure: ratio equals ratio.
    ok = with_obs["ratio_exposure"].notna() & with_obs["ratio"].notna()
    np.testing.assert_allclose(with_obs.loc[ok, "ratio_exposure"], with_obs.loc[ok, "ratio"])


def _pool_kw():
    return {"control": "recency", "reps": 200, "seed": 7, **KW}


def test_p_pool_is_nan_without_a_pool_and_leaves_the_other_columns_alone():
    base = confirmatory.confirmatory(_idents(), SERVED, **_pool_kw())
    with_pool = confirmatory.confirmatory(_idents(), SERVED, pool=SERVED, **_pool_kw())
    assert base["p_pool"].isna().all()
    assert with_pool["p_pool"].between(0, 1).all()
    pool_cols = ["p_pool", "p_twoway", "p_twoway_wild"]
    pd.testing.assert_frame_equal(base.drop(columns=pool_cols), with_pool.drop(columns=pool_cols))


def test_p_pool_counts_ids_on_unserved_pool_records_and_ignores_unidentified_ones():
    # Records 9 to 30 are on the pool but were never served: 9 on the control, the rest unused.
    extra = pd.DataFrame({"id": range(9, 31), "arm": "recency", "cell_score": 0.5})
    pool = pd.concat([SERVED, extra], ignore_index=True)
    same = confirmatory.confirmatory(_idents(), SERVED, pool=pool, **_pool_kw())
    served_only = confirmatory.confirmatory(_idents(), SERVED, pool=SERVED, **_pool_kw())
    pd.testing.assert_frame_equal(same, served_only)
    on_nine = pd.DataFrame(
        [(9, u, "2026-11-02T12:00:00Z", "species", 99) for u in USERS], columns=_idents().columns
    )
    idents = pd.concat([_idents(), on_nine], ignore_index=True)
    moved = confirmatory.confirmatory(idents, SERVED, pool=pool, **_pool_kw())
    # Six more IDs on the control's unserved record: the served-only p cannot see them.
    assert moved["p"].equals(same["p"])
    row = moved["arm"].eq("similarity") & moved["role"].eq("primary")
    assert moved.loc[row, "p_pool"].item() > same.loc[row, "p_pool"].item()


def test_a_served_record_missing_from_the_pool_or_on_another_list_stops():
    with pytest.raises(ValueError, match="1 served ids missing from pool"):
        confirmatory.confirmatory(_idents(), SERVED, pool=SERVED.iloc[1:], **_pool_kw())
    other = SERVED.assign(arm=SERVED["arm"].where(SERVED["id"] != 3, "novelty"))
    with pytest.raises(ValueError, match="on another list"):
        confirmatory.confirmatory(_idents(), SERVED, pool=other, **_pool_kw())
