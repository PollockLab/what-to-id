"""Unit tests for Frontier Round 2: Quitter's Bonus attrition audit and block-mean contrast."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from what_to_id.analysis import (
    _expected_reach_from_quits,
    block_mean_contrast,
    session_attrition_audit,
    twoway_pool_p,
)


def _synth_attrition_df(
    *,
    n_users: int = 36,
    q_good: float = 0.15,
    q_bad: float = 0.50,
    delta_yield: float = 0.0,
    n_sessions: int = 6,
    seed: int = 42,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    arms = ["recency", "gap_first", "similarity", "novelty"]
    pool_rows = []
    ident_rows = []
    rec_id = 1
    t0 = pd.Timestamp("2027-01-11T00:00:00Z")
    for u in range(1, n_users + 1):
        t_cur = t0 + pd.Timedelta(hours=u)
        for _ in range(n_sessions):
            perm = rng.permutation(len(arms))
            for a_idx in perm:
                arm = arms[int(a_idx)]
                p_y = 0.55 * (1.0 + delta_yield if arm == "gap_first" else 1.0)
                y = int(rng.binomial(15, min(0.95, max(0.05, p_y))))
                for _k in range(y):
                    pool_rows.append({"id": rec_id, "arm": arm, "cell_score": 0.4})
                    ident_rows.append(
                        {
                            "id": rec_id,
                            "user_id": u,
                            "observer_id": 999999,
                            "created_at": t_cur,
                            "taxon_rank": "species",
                            "current": True,
                        }
                    )
                    rec_id += 1
                    t_cur += pd.Timedelta(seconds=15)
                q = q_bad if arm == "gap_first" else q_good
                if rng.random() < q:
                    break
            t_cur += pd.Timedelta(hours=2)
    return pd.DataFrame(ident_rows), pd.DataFrame(pool_rows)


def test_expected_reach_exact_k4():
    import itertools

    q = {"a": 0.50, "b": 0.15, "c": 0.15, "d": 0.15}
    reach = _expected_reach_from_quits(q)
    # Cross-check exact DP against brute-force enumeration over all 4! = 24 permutations
    arms = list(q.keys())
    brute = {a: 0.0 for a in arms}
    perms = list(itertools.permutations(arms))
    for perm in perms:
        surv = 1.0
        for arm in perm:
            brute[arm] += surv
            surv *= 1.0 - q[arm]
    for arm in arms:
        assert reach[arm] == pytest.approx(brute[arm] / len(perms), abs=1e-12)
    assert reach["a"] == pytest.approx(0.79665625, abs=1e-6)
    assert reach["b"] == pytest.approx(0.6546875, abs=1e-6)
    assert reach["a"] / reach["b"] == pytest.approx(1.21685, abs=1e-4)


def test_session_attrition_audit_detects_quitter_bonus_and_block_mean_neutralizes():
    idents, pool = _synth_attrition_df(
        n_users=45, q_good=0.15, q_bad=0.55, delta_yield=0.0, n_sessions=6, seed=7
    )
    t0, t1 = "2027-01-10T00:00:00Z", "2027-01-30T00:00:00Z"
    users = list(range(1, 46))

    audit = session_attrition_audit(
        idents, pool, control="recency", start=t0, cutoff=t1, users=users
    )
    gap_row = audit.set_index("arm").loc["gap_first"]
    assert gap_row["quit_rate"] > gap_row["quit_rate_ctrl"] + 0.15
    assert gap_row["end_share_vs_ctrl"] > 0.65
    assert gap_row["p_end_share"] < 1e-4
    assert gap_row["exposure_bias_ratio"] > 1.12

    # Whole-pool two-way test gets fooled by the Quitter's Bonus under the sharp null
    p_whole = twoway_pool_p(
        idents,
        pool,
        arm="gap_first",
        control="recency",
        start=t0,
        cutoff=t1,
        users=users,
        alternative="greater",
    )
    assert p_whole < 0.01

    # Zero-telemetry block_mean_contrast removes the phantom exposure bonus
    blk = block_mean_contrast(
        idents,
        pool,
        arm="gap_first",
        control="recency",
        start=t0,
        cutoff=t1,
        users=users,
        alternative="greater",
    )
    assert blk["n_paired"] >= 35
    assert 0.94 <= blk["ratio"] <= 1.06
    assert blk["p_t"] > 0.10


def test_block_mean_contrast_detects_true_lift_and_handles_empty():
    idents, pool = _synth_attrition_df(
        n_users=35, q_good=0.20, q_bad=0.20, delta_yield=0.25, n_sessions=5, seed=11
    )
    t0, t1 = "2027-01-10T00:00:00Z", "2027-01-30T00:00:00Z"
    users = list(range(1, 36))

    blk = block_mean_contrast(
        idents,
        pool,
        arm="gap_first",
        control="recency",
        start=t0,
        cutoff=t1,
        users=users,
        weight="cell_score",
        alternative="greater",
    )
    assert blk["ratio"] > 1.15
    assert blk["p_t"] < 0.005

    # Empty window boundary case
    blk_empty = block_mean_contrast(
        idents,
        pool,
        arm="gap_first",
        control="recency",
        start="2028-01-01T00:00:00Z",
        cutoff="2028-01-02T00:00:00Z",
        users=users,
    )
    assert blk_empty["n_paired"] == 0
    assert blk_empty["p_t"] == 1.0
