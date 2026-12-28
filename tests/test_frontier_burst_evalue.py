"""Tests for Frontier Round 1 upgrades: observer-burst dedup and anytime-valid e-values."""

from __future__ import annotations

import numpy as np
import pandas as pd

from what_to_id import analysis
from what_to_id.arms import CoVal, dedup_observer_bursts


def test_dedup_observer_bursts_demotes_same_encounter_visual_duplicates():
    rng = np.random.default_rng(7)
    d = 16
    v_a = rng.normal(size=d).astype(np.float32)
    v_a /= np.linalg.norm(v_a)
    v_b = rng.normal(size=d).astype(np.float32)
    v_b /= np.linalg.norm(v_b)

    # Observer 1 takes 3 near-identical photos of species A + 1 of species B (same day+1km);
    # Observer 2 takes 1 photo of species A (different observer -> must be kept).
    X = np.vstack(
        [
            v_a,
            v_a + 0.02 * rng.normal(size=d).astype(np.float32),
            v_a + 0.02 * rng.normal(size=d).astype(np.float32),
            v_b,
            v_a,
        ]
    )
    X /= np.linalg.norm(X, axis=1, keepdims=True)
    pool = pd.DataFrame(
        {
            "id": [1, 2, 3, 4, 5],
            "user_id": [10, 10, 10, 10, 20],
            "observed_on": ["2026-06-01"] * 5,
            "lat": [49.25] * 5,
            "lon": [-123.10] * 5,
        }
    )
    mask = dedup_observer_bursts(pool, X, cos_thresh=0.82)
    assert mask.tolist() == [True, False, False, True, True]


def test_coval_demotes_observer_burst_duplicates_to_tail(tmp_path):
    rng = np.random.default_rng(11)
    d = 16
    v_a = rng.normal(size=d).astype(np.float32)
    v_a /= np.linalg.norm(v_a)
    # 10 high-gap photos: 5 are duplicate burst photos from observer 1, 5 are distinct observers.
    E_dup = np.tile(v_a, (5, 1))
    E_dist = np.vstack([v_a + 0.05 * rng.normal(size=d).astype(np.float32) for _ in range(15)])
    E = np.vstack([E_dup, E_dist]).astype(np.float32)
    E /= np.linalg.norm(E, axis=1, keepdims=True)
    pool = pd.DataFrame(
        {
            "id": np.arange(1, 21, dtype=np.int64),
            "created_at": pd.date_range("2026-05-01", periods=20, freq="h", tz="UTC"),
            "observed_on": ["2026-05-01"] * 20,
            "iconic_taxon": ["Plantae"] * 20,
            "user_id": [1, 1, 1, 1, 1] + list(range(2, 17)),
            "lat": [49.25] * 20,
            "lon": [-123.10] * 20,
            "cell_score": np.r_[np.full(5, 0.95), np.linspace(0.90, 0.20, 15)],
        }
    )
    emb_p = tmp_path / "emb.npz"
    np.savez(emb_p, ids=pool["id"].to_numpy(), E=E, backbone="synthetic")
    arm = CoVal(
        emb_p, batch_size=5, gap_fraction=0.50, text_gate_quantile=0.0, burst_dedup_cos=0.82
    )
    order = arm.order(pool, seed=0)
    assert sorted(order.tolist()) == list(range(20))
    # First 5-record batch contains row 0 (observer 1's first photo) but NOT rows 1..4 (duplicates)!
    top5 = set(order[:5].tolist())
    assert 0 in top5
    assert top5.isdisjoint({1, 2, 3, 4})


def test_twoway_evalue_detects_strong_signal_and_respects_null():
    rng = np.random.default_rng(42)
    pool = pd.DataFrame(
        {
            "id": np.arange(1, 101, dtype=np.int64),
            "arm": ["recency"] * 50 + ["gap_first"] * 50,
            "cell_score": np.r_[np.full(50, 0.15), np.full(50, 0.85)],
        }
    )
    users = list(range(1, 21))
    rows = []
    for u in users:
        for r in rng.choice(np.arange(1, 51), size=4, replace=False):
            rows.append((int(r), u, "2027-01-12T10:00:00Z", "species", 999, True))
        for r in rng.choice(np.arange(51, 101), size=6, replace=False):
            rows.append((int(r), u, "2027-01-12T10:05:00Z", "species", 999, True))
    idents = pd.DataFrame(
        rows, columns=["id", "user_id", "created_at", "taxon_rank", "observer_id", "current"]
    )
    kw = {"start": "2027-01-11", "cutoff": "2027-01-20", "users": users}
    ev_sig = analysis.twoway_evalue(
        idents, pool, arm="gap_first", control="recency", weight="cell_score", **kw
    )
    assert ev_sig["e_value"] > 40.0
    assert ev_sig["anytime_p"] < 0.025
    assert ev_sig["T"] > 0.0 and ev_sig["V_2way"] > 0.0

    # Reversing direction (recency > gap_first) must give e_value == 0.0 and anytime_p == 1.0!
    ev_rev = analysis.twoway_evalue(
        idents, pool, arm="recency", control="gap_first", weight="cell_score", **kw
    )
    assert ev_rev["e_value"] == 0.0 and ev_rev["anytime_p"] == 1.0
