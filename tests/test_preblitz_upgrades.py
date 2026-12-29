"""Tests for pre-blitz arm, inference, speed, batch-echo, and readback upgrades."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from what_to_id import analysis, confirmatory, readback
from what_to_id.arms import ARMS, CoVal, Novelty, Similarity, interleave_contrastive


def _synthetic_pool(n: int = 60, d: int = 16, seed: int = 42):
    rng = np.random.default_rng(seed)
    c_a = rng.normal(size=d)
    c_b = rng.normal(size=d)
    c_a /= np.linalg.norm(c_a)
    c_b /= np.linalg.norm(c_b)
    half = n // 2
    E = np.vstack(
        [
            c_a + 0.08 * rng.normal(size=(half, d)),
            c_b + 0.08 * rng.normal(size=(n - half, d)),
        ]
    ).astype(np.float32)
    E /= np.linalg.norm(E, axis=1, keepdims=True)
    # Cluster A (0..half-1): older + high cell_score; Cluster B (half..n-1): newer + low cell_score.
    ts_old = pd.date_range("2026-01-01", periods=half, freq="h", tz="UTC")
    ts_new = pd.date_range("2026-06-01", periods=n - half, freq="h", tz="UTC")
    pool = pd.DataFrame(
        {
            "id": np.arange(1, n + 1, dtype=np.int64),
            "created_at": list(ts_old) + list(ts_new),
            "iconic_taxon": ["Aves"] * n,
            "cell_score": np.r_[np.full(half, 0.9), np.full(n - half, 0.1)],
            "taxon_id": np.r_[np.full(half, 101), np.full(n - half, 202)],
        }
    )
    return pool, E, c_a, c_b


def test_similarity_default_recency_unconfounds_cell_score(tmp_path):
    pool, E, _, _ = _synthetic_pool(n=40)
    npz = tmp_path / "emb.npz"
    np.savez(npz, ids=pool["id"].to_numpy(), E=E, backbone="synthetic")

    # Default cluster_order="recency" puts newer Cluster B (20..39) first despite lower cell_score.
    ord_rec = Similarity(npz, batch_size=20).order(pool, seed=0)
    assert set(ord_rec[:20].tolist()) == set(range(20, 40))

    # Legacy cluster_order="cell_score" puts higher cell_score Cluster A (rows 0..19) first.
    ord_cs = Similarity(npz, batch_size=20, cluster_order="cell_score").order(pool, seed=0)
    assert set(ord_cs[:20].tolist()) == set(range(0, 20))


def test_novelty_text_cone_gate_demotes_off_manifold_artifacts(tmp_path):
    rng = np.random.default_rng(7)
    d = 32
    bio = np.zeros(d, dtype=np.float32)
    bio[0] = 1.0
    # Common refs: bio + axis 1; rare species: bio + axis 2; artifacts: orthogonal to bio.
    refs = np.tile(bio, (10, 1))
    refs[:, 1] = 0.6
    refs /= np.linalg.norm(refs, axis=1, keepdims=True)

    n_comm, n_rare, n_art = 20, 5, 5
    X_comm = np.tile(bio, (n_comm, 1))
    X_comm[:, 1] = 0.6 + 0.02 * rng.normal(size=n_comm)
    X_rare = np.tile(bio, (n_rare, 1))
    X_rare[:, 2] = 0.8 + 0.02 * rng.normal(size=n_rare)
    X_art = np.zeros((n_art, d), dtype=np.float32)
    X_art[:, 3] = 1.0  # orthogonal to bio text axis AND far from refs!
    X = np.vstack([X_comm, X_rare, X_art]).astype(np.float32)
    X /= np.linalg.norm(X, axis=1, keepdims=True)

    ids = np.arange(1, len(X) + 1, dtype=np.int64)
    pool = pd.DataFrame(
        {
            "id": ids,
            "created_at": pd.date_range("2026-05-01", periods=len(X), freq="h", tz="UTC"),
            "iconic_taxon": ["Plantae"] * len(X),
        }
    )
    emb_p = tmp_path / "emb.npz"
    ref_p = tmp_path / "ref.npz"
    np.savez(emb_p, ids=ids, E=X, backbone="bio")
    np.savez(ref_p, ids=np.arange(1000, 1010, dtype=np.int64), E=refs, backbone="bio")

    # Without text gate, artifacts (rows 25..29) dominate top-5 because d_ref = 1.0.
    raw_ord = Novelty(emb_p, ref_p).order(pool, seed=0)
    assert set(raw_ord[:5].tolist()) == set(range(25, 30))

    # Text-cone gate (q=0.17 drops 5 orthogonal artifacts) puts rare species (20..24) in top-5.
    gated_ord = Novelty(emb_p, ref_p, text_embeddings=bio, text_gate_quantile=0.17).order(
        pool, seed=0
    )
    assert set(gated_ord[:5].tolist()) == set(range(20, 25))
    assert set(gated_ord[-5:].tolist()) == set(range(25, 30))


def test_coval_and_contrastive_run_cap(tmp_path):
    assert "coval" in ARMS
    pool, E, _, _ = _synthetic_pool(n=60)
    # Give mixed species labels inside the high-gap cluster so contrastive pairing can interleave.
    pool.loc[:29, "taxon_id"] = [101] * 20 + [102] * 10
    npz = tmp_path / "emb.npz"
    np.savez(npz, ids=pool["id"].to_numpy(), E=E, backbone="synthetic")

    arm = CoVal(
        npz, batch_size=15, gap_fraction=0.50, text_gate_quantile=0.0, contrastive_max_run=2
    )
    order = arm.order(pool, seed=0)
    assert sorted(order.tolist()) == list(range(60))
    # Top 30 must come from high cell_score Cluster A (rows 0..29).
    assert set(order[:30].tolist()) == set(range(30))

    # Verify interleave_contrastive caps identical runs at <=2 when an alternate label exists.
    labels = np.array([1, 1, 1, 1, 1, 1, 2, 2, 2, 2])
    reord = interleave_contrastive(np.arange(10), labels, batch_size=10, max_run=2)
    seq = labels[reord]
    max_run = 1
    cur = 1
    for a, b in zip(seq[:-1], seq[1:], strict=True):
        cur = cur + 1 if a == b else 1
        max_run = max(max_run, cur)
    assert max_run <= 2


def test_twoway_pool_and_wild_p_and_confirmatory_columns():
    rng = np.random.default_rng(123)
    n_rec = 80
    pool = pd.DataFrame(
        {
            "id": np.arange(1, n_rec + 1, dtype=np.int64),
            "arm": ["recency"] * 40 + ["gap_first"] * 40,
            "cell_score": np.r_[np.full(40, 0.2), np.full(40, 0.8)],
        }
    )
    users = list(range(1, 17))
    rows = []
    for u in users:
        for r in rng.choice(np.arange(1, 41), size=4, replace=False):
            rows.append((int(r), u, "2026-11-05T12:00:00Z", "species", 999, True))
        for r in rng.choice(np.arange(41, 81), size=6, replace=False):
            rows.append((int(r), u, "2026-11-05T12:05:00Z", "species", 999, True))
    # Add a withdrawn ID (current=False) that must be ignored by default!
    rows.append((1, 1, "2026-11-05T12:01:00Z", "species", 999, False))
    idents = pd.DataFrame(
        rows, columns=["id", "user_id", "created_at", "taxon_rank", "observer_id", "current"]
    )
    kw = {"start": "2026-11-01", "cutoff": "2026-12-01", "users": users}
    p_tw = analysis.twoway_pool_p(
        idents,
        pool,
        arm="gap_first",
        control="recency",
        weight="cell_score",
        alternative="greater",
        **kw,
    )
    p_wb = analysis.twoway_wild_p(
        idents,
        pool,
        arm="gap_first",
        control="recency",
        weight="cell_score",
        reps=500,
        seed=0,
        alternative="greater",
        **kw,
    )
    assert 0.0 < p_tw < 0.01
    assert 0.0 < p_wb < 0.02

    # Primary counts stay fixed at blitz end (current_only=False default) even if a participant
    # later refines or withdraws an ID before read-back; current_only=True is the sensitivity row.
    idents_w = pd.DataFrame(
        [
            (1, 1, "2026-11-05T12:00:00Z", "species", 999, True),
            (2, 1, "2026-11-05T12:01:00Z", "species", 999, False),
        ],
        columns=["id", "user_id", "created_at", "taxon_rank", "observer_id", "current"],
    )
    cnts_primary = analysis.identifier_counts(idents_w, pool, **kw)
    cnts_sens = analysis.identifier_counts(idents_w, pool, current_only=True, **kw)
    assert int(cnts_primary.loc[1, "recency"]) == 2
    assert int(cnts_sens.loc[1, "recency"]) == 1


def test_active_speed_table_and_batch_echo_audit():
    # 8 users: recency IDs every 30s, similarity IDs every 12s -> ~2.5x speedup!
    rows = []
    served_rows = []
    rid = 1
    for u in range(1, 9):
        t0 = pd.Timestamp("2026-11-02T10:00:00Z")
        for k in range(6):
            served_rows.append((rid, "recency", 0.2))
            rows.append(
                (
                    rid,
                    u,
                    (t0 + pd.Timedelta(seconds=30 * k)).isoformat(),
                    "species",
                    999,
                    100 + k,
                    True,
                )
            )
            rid += 1
        t1 = pd.Timestamp("2026-11-02T11:00:00Z")
        for k in range(6):
            served_rows.append((rid, "similarity", 0.2))
            # Consecutive same taxon_id=555 (run k=0..5), mark last one withdrawn for echo audit
            rows.append(
                (
                    rid,
                    u,
                    (t1 + pd.Timedelta(seconds=12 * k)).isoformat(),
                    "species",
                    999,
                    555,
                    k < 5,
                )
            )
            rid += 1
    served = pd.DataFrame(served_rows, columns=["id", "arm", "cell_score"])
    idents = pd.DataFrame(
        rows,
        columns=["id", "user_id", "created_at", "taxon_rank", "observer_id", "taxon_id", "current"],
    )
    spd = analysis.active_speed_table(
        idents, served, control="recency", start="2026-11-01", cutoff="2026-12-01", reps=500, seed=0
    )
    assert len(spd) == 1
    assert spd.loc[0, "speed_ratio"] == pytest.approx(2.5)
    assert spd.loc[0, "p_signflip"] < 0.02

    obs = pd.DataFrame({"id": served["id"], "taxon_id": 555})
    echo = analysis.batch_echo_audit(
        idents, obs, start="2026-11-01", cutoff="2026-12-01", min_run=3
    )
    assert len(echo) == 8
    assert (echo["err_long_run"] > 0).all()


def test_readback_outcomes_counts_infraspecies_and_active_ratio_interval():
    obs = pd.DataFrame(
        {
            "id": [1, 2, 3],
            "quality_grade": ["needs_id", "needs_id", "needs_id"],
            "community_rank": ["subspecies", "variety", "genus"],
            "ident_count": [2, 2, 2],
        }
    )
    assign = pd.DataFrame({"id": [1, 2, 3], "arm": ["a", "a", "a"]})
    pool = pd.DataFrame({"id": [1, 2, 3], "ident_count": [1, 1, 1], "cell_score": [0.5, 0.5, 0.5]})
    out = readback.outcomes(obs, assign, pool)
    assert out.loc[0, "share_species"] == pytest.approx(2 / 3)

    # Inactive zero-zero enrolled users should not shift ratio_interval!
    active_df = pd.DataFrame({"a": [10.0, 15.0, 11.0, 18.0], "c": [5.0, 6.0, 7.0, 8.0]})
    padded_df = pd.concat(
        [active_df, pd.DataFrame({"a": [0.0] * 20, "c": [0.0] * 20})], ignore_index=True
    )
    r1 = confirmatory.ratio_interval(active_df, "a", "c", reps=500, seed=0)
    r2 = confirmatory.ratio_interval(padded_df, "a", "c", reps=500, seed=0)
    assert all(np.isfinite(r1))
    assert r1 == pytest.approx(r2)


def test_taxon_status_flags_national_natureserve_n1_to_n3():
    from what_to_id import taxon_status

    status = pd.DataFrame(
        {
            "taxon_id": [1, 2, 3, 4, 5, 6],
            "natureserve_bc_srank": [None, None, None, None, "S5", None],
            "natureserve_n_rank": ["N1", "N2N3", "N3N4", "N4", "NH", "NX"],
            "sara_status": [None, None, None, None, None, None],
        }
    )
    pool = pd.DataFrame({"id": [10, 11, 12, 13, 14, 15], "taxon_id": [1, 2, 3, 4, 5, 6]})
    got = taxon_status.at_risk_flags(pool, status)
    assert got.tolist() == [1, 1, 1, 0, 0, 0]


def test_stage2_coval_cli_and_confirmatory(tmp_path):
    from what_to_id import cli

    pool, E, c_a, _ = _synthetic_pool(n=60)
    emb_p = tmp_path / "emb_Aves.npz"
    txt_p = tmp_path / "text_cone.npz"
    np.savez(emb_p, ids=pool["id"].to_numpy(), E=E, backbone="synthetic")
    np.savez(txt_p, T_clade=c_a[None, :].astype(np.float32))

    # Build Stage-2 2-arm (gap_first vs coval) arms via _make_arms with text cone gating.
    arms = cli._make_arms(
        ["gap_first", "coval"],
        batch_size=15,
        emb={"Aves": emb_p},
        ref={},
        text_embeddings=txt_p,
        text_gate_quantile=0.15,
    )
    assert set(arms) == {"gap_first", "coval"}
    order = arms["coval"].order(pool, seed=0)
    assert sorted(order.tolist()) == list(range(len(pool)))

    # Confirmatory Stage-2 head-to-head (coval vs gap_first) with two-way p-values.
    served = pd.DataFrame(
        {
            "id": np.arange(1, 21, dtype=np.int64),
            "arm": ["gap_first"] * 10 + ["coval"] * 10,
            "cell_score": np.r_[np.full(10, 0.4), np.full(10, 0.8)],
        }
    )
    users = list(range(1, 11))
    rows = []
    for u in users:
        for r in range(1, 5):
            rows.append((r, u, "2027-01-24T12:00:00Z", "species", 999, True))
        for r in range(11, 18):
            rows.append((r, u, "2027-01-24T12:05:00Z", "species", 999, True))
    idents = pd.DataFrame(
        rows, columns=["id", "user_id", "created_at", "taxon_rank", "observer_id", "current"]
    )
    res = confirmatory.confirmatory(
        idents,
        served,
        control="gap_first",
        start="2027-01-23",
        cutoff="2027-01-30",
        users=users,
        reps=300,
        seed=0,
        pool=served,
        primary={"coval": "cell_score"},
        holm_family=("coval",),
    )
    prim = res[res["role"] == "primary"].iloc[0]
    assert prim["arm"] == "coval" and prim["outcome"] == "weighted"
    assert prim["p_twoway"] < 0.01 and prim["p_twoway_wild"] < 0.02
