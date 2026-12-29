"""Pre-registered read-back analysis for the rotation design.

Under ``rotation`` every identifier's batches cycle through all arms in equal share, so an
identifier's own count of species-level identifications in each arm is comparable across arms
without knowing which records they opened. The primary test, fixed before the blitz, is the
record-level re-randomisation in ``record_totals`` and ``record_shuffle_p``: it redraws the unit
the design randomises, the record, between the tested list and the control only, and recomputes
the summed per-identifier difference (treatment minus control). Its null is that, for every
record, sitting on the tested list or the control does not change whether, when or by whom the
record is identified; other lists may have effects. ``confirmatory`` runs it on each tested
list's pinned count:
one-sided for ``gap_first`` and ``similarity`` with Holm over those two, two-sided and
unadjusted for the exploratory ``novelty``. ``analyse`` runs the paired sign-flip permutation
test on the same differences, one per treatment arm, and ``sign_test_p`` the exact binomial
sign test (positive vs negative differences, zeros dropped); both are two-sided, secondary and
reported next to the primary p.
An identification the observer made on their own record never counts: ``observer_id`` in the
idents, written by the read-back, names each record's observer. A record an identifier gave
several species-level identifications counts once, unless ``identifier_counts`` is weighted by
``cell_score``, in which case each distinct (user, record) pair contributes that record's cell
score (0 when missing) instead of 1, so the primary count favours identifications in data-poor
cells. Organic identifiers who never saw the page are not balanced across arms: each arm serves
its own top records, and the recency arm serves the newest, which draw the most organic
attention on iNaturalist. The test is therefore restricted to the blitz participants' user ids
(``users``), and a placebo run over a pre-blitz period on the same served sets measures how far
organic attention alone separates the arms. The sign-flip test also runs on simulated counts
(``power.identifier_power``). Naive timestamps are read as UTC.
``exposure`` counts the served records each participant marked reviewed, per arm, from the
read-back's ``reviewed_by``; it has no timestamps, so it is a compliance check on the equal
share rotation assumes, not an input to the test. ``served_arms`` normalises either a
single-build batches frame or a cumulative served log (mapped through a label -> arm map) to
one row per served id, and is shared by the analysis and read-back CLIs so a build served under
several daily labels is read as one arm assignment.

The CLI's default ``--weight primary`` runs the confirmatory family (``confirmatory``): each
tested list on its own pinned outcome, with the record-level p as ``p`` (one-sided for the two
primary rows, Holm over those two only; two-sided and unadjusted for the exploratory row), the
sign-flip and sign test p as ``p_signflip`` and ``p_sign``, and each list's
other count as an unadjusted secondary row. ``--weight none`` or ``cell_score`` runs every list
on one count with Holm over the sign-flip p of all of them, as ``analyse`` does, and prints
``p_record`` after ``p_holm``: the record-level p with the same users, weighting, window, reps
and seed, not Holm-adjusted.

Either way the record-level p redraws only the tested list's and the control's records between
those two lists (``strata`` None), because the served inputs carry no stratum. It is valid only
when every record in a list is served: when a cap on batches binds, which records a list
serves depends on the split, and holding each record's identifications fixed under a redrawn
split no longer matches the design.
The CLI cannot check this: a batches frame or a served log holds only the served records, not
the pool, and not the cap. Check the build record (every list and taxon group has fewer batches
than ``max_batches``, or no cap) before reading it.
With ``--pool-arms`` (the file ``what_to_id.pool_arms`` builds: list and map score of every pool
record participants identified, not the ``--pool`` file of the at-risk rows) the confirmatory
table adds ``p_pool``, the same test redrawn over the whole pool, which stays exact under the cap.
"""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Mapping, Sequence
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import binomtest, norm
from scipy.stats import t as student_t

from what_to_id.taxon_status import at_risk_flags

SPECIES_RANKS = frozenset({"species", "hybrid", "subspecies", "variety", "form", "infrahybrid"})
IDENT_NEEDS = ("id", "user_id", "created_at", "taxon_rank", "observer_id")
EXACT_MAX = 12
WEIGHTS = ("none", "cell_score", "at_risk")
ALTERNATIVES = ("two-sided", "greater")
RESULT_COLUMNS = (
    "arm",
    "control",
    "n_identifiers",
    "total",
    "total_control",
    "mean_diff",
    "p",
    "p_sign",
)
RECORD_NOTE = (
    "p_record: secondary record-level re-randomisation check, keyed split, not Holm-adjusted. "
    "Valid only if every record in a list is served (no cap on batches binds); the served "
    "files cannot show this, so check the build record."
)
PRIMARY_NOTE = (
    "p: record-level re-randomisation test, keyed split. Primary rows (gap_first, similarity): "
    "one-sided, tested list ahead of the control, Holm over those two. Exploratory row "
    "(novelty) and secondary rows: two-sided, not Holm-adjusted. p_signflip and p_sign are "
    "secondary. ratio, ratio_lo, ratio_hi: list total over control total, with a 95% bootstrap "
    "interval from resampling participants (primary rows: one-sided lower bound, ratio_hi inf); "
    "it does not use the record-level randomisation, so p decides. ratio_exposure (with --obs): "
    "the same ratio per served record the participant reviewed, over participants with reviews on "
    "both lists; secondary. "
    "Valid only if every record in a list is served (no "
    "cap on batches binds); the served files cannot show this, so check the build record. "
    "p_pool (with --pool-arms): the same test redrawn over the whole pool, served or not; exact "
    "with or without the cap."
)


def _utc(value) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def served_arms(served: pd.DataFrame, label_map: Mapping[str, str] | None = None) -> pd.DataFrame:
    """One row per distinct served id: ``id``, ``arm``, ``cell_score``.

    Accepts either a single-build batches frame (an ``arm`` column) or a cumulative served log
    (a ``label`` column, mapped through ``label_map`` to arm names). Raises a clear ValueError
    if a label has no entry in ``label_map``, or if an id is served under two different arms.
    ``cell_score`` is the first non-null value seen for the id, NaN if none or the column is
    absent. An ``at_risk`` 0/1 column, when the input has one, is kept the same way.
    """
    if "arm" in served.columns:
        pairs = served[["id", "arm"]]
    elif "label" in served.columns:
        if label_map is None:
            raise ValueError("served has a 'label' column; label_map is required to map it")
        unknown = sorted(set(served["label"].unique()) - set(label_map))
        if unknown:
            raise ValueError(f"labels not in label_map: {unknown}")
        pairs = pd.DataFrame({"id": served["id"], "arm": served["label"].map(label_map)})
    else:
        raise ValueError("served missing columns ['arm'] or ['label']")
    n_arms = pairs.groupby("id")["arm"].nunique()
    conflicts = sorted(n_arms[n_arms > 1].index.tolist())
    if conflicts:
        raise ValueError(f"ids served under more than one arm: {conflicts}")
    arm_of = pairs.drop_duplicates("id").set_index("id")["arm"]
    if "cell_score" in served.columns:
        scored = served[["id", "cell_score"]].dropna(subset=["cell_score"])
        score_of = scored.drop_duplicates("id", keep="first").set_index("id")["cell_score"]
    else:
        score_of = pd.Series(dtype="float64")
    out = pd.DataFrame({"id": arm_of.index, "arm": arm_of.to_numpy()})
    out["cell_score"] = out["id"].map(score_of).astype("float64")
    if "at_risk" in served.columns:
        flagged = served[["id", "at_risk"]].dropna(subset=["at_risk"])
        score = flagged.drop_duplicates("id").set_index("id")["at_risk"]
        out["at_risk"] = out["id"].map(score).astype("float64")
    return out.reset_index(drop=True)


def _served_lookup(served: pd.DataFrame) -> pd.DataFrame:
    return served_arms(served).set_index("id")


def _by_arm(pairs: pd.DataFrame, arm_of: pd.Series) -> pd.DataFrame:
    """Distinct (user_id, id) pairs to a users-by-arms count frame with every served arm."""
    arms = sorted(arm_of.unique())
    if pairs.empty:
        return pd.DataFrame(columns=arms, dtype="int64")
    pairs = pairs.drop_duplicates().reset_index(drop=True)
    pairs = pairs.assign(arm=pairs["id"].map(arm_of))
    out = pairs.groupby(["user_id", "arm"]).size().unstack("arm", fill_value=0)
    return out.reindex(columns=arms, fill_value=0).astype("int64")


def _score(lookup: pd.DataFrame, weight: str) -> pd.Series:
    """The per-record weight: cell_score, or the 0/1 ``at_risk`` flag (all 0 when none given)."""
    if weight == "at_risk" and "at_risk" not in lookup.columns:
        return pd.Series(0.0, index=lookup.index)
    return lookup[weight]


def _by_arm_weighted(pairs: pd.DataFrame, arm_of: pd.Series, score_of: pd.Series) -> pd.DataFrame:
    """Distinct (user_id, id) pairs to a users-by-arms frame summing cell_score (NaN as 0)."""
    arms = sorted(arm_of.unique())
    if pairs.empty:
        return pd.DataFrame(columns=arms, dtype="float64")
    pairs = pairs.drop_duplicates().reset_index(drop=True)
    pairs = pairs.assign(arm=pairs["id"].map(arm_of), score=pairs["id"].map(score_of).fillna(0.0))
    out = pairs.groupby(["user_id", "arm"])["score"].sum().unstack("arm", fill_value=0.0)
    return out.reindex(columns=arms, fill_value=0.0).astype("float64")


def _counted_pairs(
    idents: pd.DataFrame,
    ids: pd.Index,
    *,
    start,
    cutoff,
    users: Sequence[int] | None,
    current_only: bool = False,
) -> pd.DataFrame:
    """Distinct (user_id, id) pairs that count: species level, in the window, on a served record.

    An identification the observer made on their own record is dropped. Primary counts keep
    ``current_only=False`` so counts stay fixed at blitz end (``docs/protocol.md``) even if an
    identifier later refines or replaces an ID before read-back; pass ``current_only=True`` for
    the read-back sensitivity check that drops ``current == False`` rows. A record with no known
    observer has no own IDs to drop.
    """
    missing = [c for c in IDENT_NEEDS if c not in idents.columns]
    if missing:
        raise ValueError(
            f"idents missing columns {missing}; read back with taxon_rank and observer_id"
        )
    t0, t1 = _utc(start), _utc(cutoff)
    if t1 <= t0:
        raise ValueError(f"cutoff {cutoff} is not after start {start}")
    ts = pd.to_datetime(idents["created_at"], utc=True, errors="coerce")
    by = pd.to_numeric(idents["user_id"], errors="coerce")
    own = by.eq(pd.to_numeric(idents["observer_id"], errors="coerce")).fillna(False).astype(bool)
    keep = (
        idents["id"].isin(ids)
        & by.notna()
        & ~own
        & ts.ge(t0)
        & ts.lt(t1)
        & idents["taxon_rank"].isin(SPECIES_RANKS)
    )
    if current_only and "current" in idents.columns:
        keep &= idents["current"].fillna(True).astype(bool)
    if users is not None:
        keep &= idents["user_id"].isin({int(u) for u in users})
    return idents.loc[keep, ["user_id", "id"]].drop_duplicates()


def identifier_counts(
    idents: pd.DataFrame,
    served: pd.DataFrame,
    *,
    start,
    cutoff,
    users: Sequence[int] | None = None,
    weight: str | None = None,
    current_only: bool = False,
) -> pd.DataFrame:
    """Records given a species-level identification, per identifier (rows) and arm (columns).

    ``weight="cell_score"`` sums each distinct (user, record) pair's served cell_score (0 when
    missing) instead of counting 1, so the counts are float; the default counts records.
    ``weight="at_risk"`` counts only records flagged 0/1 in served's ``at_risk`` column (missing
    is 0), the species-level IDs on SARA-listed or BC S1-S3 taxa. IDs the observer made on their
    own record are left out.
    """
    if weight is not None and weight not in WEIGHTS:
        raise ValueError(f"weight must be one of {WEIGHTS}, got {weight!r}")
    lookup = _served_lookup(served)
    arm_of = lookup["arm"]
    pairs = _counted_pairs(
        idents, arm_of.index, start=start, cutoff=cutoff, users=users, current_only=current_only
    )
    if weight in ("cell_score", "at_risk"):
        return _by_arm_weighted(pairs, arm_of, _score(lookup, weight))
    return _by_arm(pairs, arm_of)


def exposure(
    obs: pd.DataFrame, served: pd.DataFrame, *, users: Sequence[int] | None = None
) -> pd.DataFrame:
    """Served records each user marked reviewed, per user (rows) and arm (columns)."""
    missing = [c for c in ("id", "reviewed_by") if c not in obs.columns]
    if missing:
        raise ValueError(f"obs missing columns {missing}; read back with reviewed_by")
    arm_of = _served_lookup(served)["arm"]
    sub = obs.loc[obs["id"].isin(arm_of.index), ["id", "reviewed_by"]]
    sub = sub.dropna(subset=["reviewed_by"]).explode("reviewed_by").dropna(subset=["reviewed_by"])
    sub = sub.rename(columns={"reviewed_by": "user_id"}).astype({"user_id": "int64"})
    if users is not None:
        sub = sub[sub["user_id"].isin({int(u) for u in users})]
    return _by_arm(sub[["user_id", "id"]], arm_of)


def exposure_summary(expo: pd.DataFrame) -> pd.DataFrame:
    """Per arm: users who reviewed any of its records, records reviewed, share of all reviews."""
    total = int(expo.to_numpy().sum())
    return pd.DataFrame(
        {
            "arm": list(expo.columns),
            "n_users": [int((expo[a] > 0).sum()) for a in expo.columns],
            "reviewed": [int(expo[a].sum()) for a in expo.columns],
            "share": [float(expo[a].sum() / total) if total else 0.0 for a in expo.columns],
        }
    )


def sign_flip_p(
    diff: Sequence[float], *, reps: int = 10000, seed: int = 0, alternative: str = "two-sided"
) -> float:
    """p of the summed paired differences; exact up to EXACT_MAX non-zero pairs.

    ``alternative`` "two-sided" counts sign flips whose absolute sum reaches the observed one;
    "greater" counts flips whose sum reaches the observed signed sum, the one-sided test that the
    differences lean positive.
    """
    if alternative not in ALTERNATIVES:
        raise ValueError(f"alternative must be one of {ALTERNATIVES}, got {alternative!r}")
    d = np.asarray(diff, dtype=np.float64)
    d = d[d != 0]
    if d.size == 0:
        return 1.0
    two_sided = alternative == "two-sided"
    obs = abs(d.sum()) if two_sided else d.sum()

    def stat(signs):
        s = signs @ d
        return np.abs(s) if two_sided else s

    if d.size <= EXACT_MAX:
        signs = np.array(list(product((-1.0, 1.0), repeat=d.size)))
        return float((stat(signs) >= obs - 1e-9).mean())
    if reps < 1:
        raise ValueError("reps must be >= 1")
    rng = np.random.default_rng(seed)
    signs = rng.choice((-1.0, 1.0), size=(reps, d.size))
    return float((1 + (stat(signs) >= obs - 1e-9).sum()) / (reps + 1))


def record_totals(
    idents: pd.DataFrame,
    served: pd.DataFrame,
    *,
    start,
    cutoff,
    users: Sequence[int] | None = None,
    weight: str | None = None,
    current_only: bool = False,
) -> pd.Series:
    """Per served record: what it contributes to the summed per-identifier difference.

    The primary statistic, the sum over identifiers of (count on an arm minus count on the
    control), collapses to a per-record total: distinct (user, record) pairs on the arm's
    records minus those on the control's. This returns that per-record total, indexed by served
    id and 0 for a served record nobody identified, so the record-level re-randomisation test
    can recompute the same statistic under a redrawn assignment. It counts the same pairs as
    ``identifier_counts``, so IDs the observer made on their own record are left out here too.
    """
    if weight is not None and weight not in WEIGHTS:
        raise ValueError(f"weight must be one of {WEIGHTS}, got {weight!r}")
    lookup = _served_lookup(served)
    ids = lookup.index
    pairs = _counted_pairs(
        idents, ids, start=start, cutoff=cutoff, users=users, current_only=current_only
    )
    per_id = pairs.groupby("id").size().astype("float64")
    if weight in ("cell_score", "at_risk"):
        per_id = per_id * _score(lookup, weight).reindex(per_id.index).fillna(0.0)
    return per_id.reindex(ids).fillna(0.0).astype("float64")


def record_shuffle_p(
    totals: pd.Series,
    served: pd.DataFrame,
    *,
    arm: str,
    control: str,
    strata: pd.Series | None = None,
    arms: Sequence[str] | None = None,
    reps: int = 10000,
    seed: int = 0,
    alternative: str = "two-sided",
) -> float:
    """p of the same summed difference under a redrawn record-to-arm assignment.

    This is the primary test. It re-randomises the unit the design randomises, the record,
    where the sign-flip test re-randomises signs within identifiers. With ``strata`` None it
    redraws only the records on ``arm`` or ``control``, each to either with probability 1/2 and
    independently, and leaves every other record on its list. With ``strata`` given, one label
    per served id, it permutes those records' observed labels inside each stratum. ``arms`` is the
    design's lists, used only to validate ``arm``, ``control`` and the served lists; left None it
    is the lists that were served. The null is that, for every record, sitting on ``arm`` or on
    ``control`` does not change whether, when or by whom it is identified; the other lists may
    have effects, which a four-list redraw would count as noise. It asks whether the observed
    difference is unusual when only that split changes, with each record's identifications held
    fixed. The observed split counts as one redraw, so p is never 0.

    ``alternative`` "two-sided" (the default) counts redraws whose absolute difference reaches
    the observed one; "greater" counts redraws whose difference (``arm`` minus ``control``)
    reaches the observed signed difference, the one-sided test that ``arm`` is ahead. Both use
    the same redraws and the same tie tolerance.
    """
    if reps < 1:
        raise ValueError("reps must be >= 1")
    if alternative not in ALTERNATIVES:
        raise ValueError(f"alternative must be one of {ALTERNATIVES}, got {alternative!r}")
    two_sided = alternative == "two-sided"
    served = served_arms(served)
    seen = sorted(served["arm"].unique())
    arms = seen if arms is None else sorted(arms)
    missing = [name for name in (arm, control) if name not in arms]
    if missing:
        raise ValueError(f"arms {missing} not in {arms}")
    extra = [name for name in seen if name not in arms]
    if extra:
        raise ValueError(f"served arms {extra} not in the design's lists {arms}")
    w = served["id"].map(totals).fillna(0.0).to_numpy(dtype=np.float64)
    code = served["arm"].map({a: i for i, a in enumerate(arms)}).to_numpy(dtype=np.int64)
    i_arm, i_ctl = arms.index(arm), arms.index(control)
    obs = float(w[code == i_arm].sum() - w[code == i_ctl].sum())
    if two_sided:
        obs = abs(obs)
    rng = np.random.default_rng(seed)
    if strata is None:
        labels = None
    else:
        labels = served["id"].map(strata)
        if labels.isna().any():
            raise ValueError("strata is missing a label for at least one served id")
    # Only the tested list's and the control's records move; the other lists stay put.
    pair = (code == i_arm) | (code == i_ctl)
    w, code = w[pair], code[pair]
    if labels is None:
        blocks = None
    else:
        labels = labels.to_numpy()[pair]
        blocks = [np.flatnonzero(labels == s) for s in sorted(set(labels))]
    hits = 0
    for _ in range(reps):
        if blocks is None:
            drawn = np.where(rng.integers(2, size=w.size) == 1, i_arm, i_ctl)
        else:
            drawn = code.copy()
            for block in blocks:
                drawn[block] = rng.permutation(code[block])
        stat = w[drawn == i_arm].sum() - w[drawn == i_ctl].sum()
        hits += (abs(stat) if two_sided else stat) >= obs - 1e-9
    return float((1 + hits) / (reps + 1))


def sign_test_p(diff: Sequence[float]) -> float:
    """Two-sided exact binomial sign test on positive vs negative differences, zeros dropped."""
    d = np.asarray(diff, dtype=np.float64)
    d = d[d != 0]
    if d.size == 0:
        return 1.0
    positive = int((d > 0).sum())
    return float(binomtest(positive, d.size, 0.5, alternative="two-sided").pvalue)


def _twoway_components(
    idents: pd.DataFrame,
    pool: pd.DataFrame,
    *,
    arm: str,
    control: str,
    start,
    cutoff,
    users: Sequence[int] | None,
    weight: str | None = None,
    current_only: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    """Return (user_diffs, centered_record_cross_terms) for two-way cluster-robust inference."""
    lookup = _served_lookup(pool)
    sub_lookup = lookup[lookup["arm"].isin((arm, control))]
    pairs = _counted_pairs(
        idents, sub_lookup.index, start=start, cutoff=cutoff, users=users, current_only=current_only
    )
    if users is not None:
        u_index = sorted({int(u) for u in users})
    else:
        u_index = sorted(pairs["user_id"].unique().tolist())
    if len(u_index) < 2 or pairs.empty:
        return np.zeros(len(u_index), dtype=np.float64), np.zeros(0, dtype=np.float64)

    arm_of = sub_lookup["arm"]
    if weight in ("cell_score", "at_risk"):
        w_map = _score(sub_lookup, weight).fillna(0.0)
        w_vals = pairs["id"].map(w_map).to_numpy(dtype=np.float64)
    else:
        w_vals = np.ones(len(pairs), dtype=np.float64)
    p_df = pairs.assign(arm=pairs["id"].map(arm_of), w=w_vals)
    p_df["signed_w"] = np.where(p_df["arm"].eq(arm), p_df["w"], -p_df["w"])

    u_series = p_df.groupby("user_id")["signed_w"].sum().reindex(u_index, fill_value=0.0)
    user_diffs = u_series.to_numpy(dtype=np.float64)

    # Within-arm centered shared-record cross-participant covariance terms c_i
    c_terms = []
    for a_name in (control, arm):
        sub_p = p_df[p_df["arm"].eq(a_name)]
        if sub_p.empty:
            continue
        rec_g = sub_p.groupby("id")["w"]
        r_sum = rec_g.sum().to_numpy(dtype=np.float64)
        r_sq = sub_p.assign(w2=sub_p["w"] ** 2).groupby("id")["w2"].sum().to_numpy(dtype=np.float64)
        if r_sum.size > 1:
            ct = np.maximum(0.0, (r_sum - r_sum.mean()) ** 2 - r_sq)
            ct = ct[ct > 0]
            if ct.size:
                c_terms.append(ct)
    c_vec = np.concatenate(c_terms) if c_terms else np.zeros(0, dtype=np.float64)
    return user_diffs, c_vec


def twoway_pool_p(
    idents: pd.DataFrame,
    pool: pd.DataFrame,
    *,
    arm: str,
    control: str,
    start,
    cutoff,
    users: Sequence[int] | None,
    weight: str | None = None,
    alternative: str = "two-sided",
    current_only: bool = False,
) -> float:
    """Within-arm centered two-way cluster-robust whole-pool t_{n-1} test (Theorem 3).

    Eliminates serving-cap dual contamination (whole-pool contrast), batch-ICC variance inflation
    (participant-demeaned variance), shared-record cross-participant overlap covariance (within-arm
    centered record cross-terms), and phantom O(n^2 w_bar^2) power collapse.
    """
    if alternative not in ALTERNATIVES:
        raise ValueError(f"alternative must be one of {ALTERNATIVES}, got {alternative!r}")
    user_diffs, c_vec = _twoway_components(
        idents,
        pool,
        arm=arm,
        control=control,
        start=start,
        cutoff=cutoff,
        users=users,
        weight=weight,
        current_only=current_only,
    )
    n = user_diffs.size
    if n < 2 or not np.any(user_diffs != 0):
        return 1.0
    T = float(user_diffs.sum())
    dm = user_diffs - user_diffs.mean()
    v_u = float(np.sum(dm**2)) * (n / (n - 1))
    v_c = float(c_vec.sum())
    v_tot = max(v_u + v_c, v_u, 1e-12)
    t_stat = T / math.sqrt(v_tot)
    if alternative == "greater":
        return float(student_t.sf(t_stat, n - 1))
    return float(2.0 * student_t.sf(abs(t_stat), n - 1))


def twoway_wild_p(
    idents: pd.DataFrame,
    pool: pd.DataFrame,
    *,
    arm: str,
    control: str,
    start,
    cutoff,
    users: Sequence[int] | None,
    weight: str | None = None,
    reps: int = 2000,
    seed: int = 0,
    alternative: str = "two-sided",
    current_only: bool = False,
) -> float:
    """Studentized Two-Way Rademacher Wild Cluster Bootstrap (Theorem 3 companion).

    Matches exact centered two-way variance V_2way while preserving finite-sample heavy-tailed
    participant skewness/kurtosis (calibrated down to n=15 and under Gini=0.892 blitz effort).
    """
    if reps < 1:
        raise ValueError("reps must be >= 1")
    if alternative not in ALTERNATIVES:
        raise ValueError(f"alternative must be one of {ALTERNATIVES}, got {alternative!r}")
    user_diffs, c_vec = _twoway_components(
        idents,
        pool,
        arm=arm,
        control=control,
        start=start,
        cutoff=cutoff,
        users=users,
        weight=weight,
        current_only=current_only,
    )
    n = user_diffs.size
    if n < 2 or not np.any(user_diffs != 0):
        return 1.0
    T = float(user_diffs.sum())
    dm = user_diffs - user_diffs.mean()
    sum_dm2 = float(np.sum(dm**2))
    v_u = sum_dm2 * (n / (n - 1))
    v_c = float(c_vec.sum())
    v_tot = max(v_u + v_c, v_u, 1e-12)
    t_obs = T / math.sqrt(v_tot)

    rng = np.random.default_rng(seed)
    Ru = rng.integers(0, 2, size=(reps, n), dtype=np.int8) * 2 - 1
    Ru_dm = Ru @ dm
    T_u = Ru_dm * math.sqrt(n / (n - 1))
    if c_vec.size > 0:
        if c_vec.size <= 1500:
            Rr = rng.integers(0, 2, size=(reps, c_vec.size), dtype=np.int8) * 2 - 1
            T_c = Rr @ np.sqrt(c_vec)
        else:
            T_c = rng.normal(0.0, math.sqrt(v_c), size=reps)
    else:
        T_c = np.zeros(reps)
    T_star = T_u + T_c
    vu_b = (n / (n - 1)) * np.maximum(1e-12, sum_dm2 - (Ru_dm**2) / n)
    t_star = T_star / np.sqrt(vu_b + v_c)
    if alternative == "greater":
        return float((1 + (t_star >= t_obs - 1e-9).sum()) / (reps + 1))
    return float((1 + (np.abs(t_star) >= abs(t_obs) - 1e-9).sum()) / (reps + 1))


def twoway_evalue(
    idents: pd.DataFrame,
    pool: pd.DataFrame,
    *,
    arm: str,
    control: str,
    start,
    cutoff,
    users: Sequence[int] | None,
    weight: str | None = None,
    rho: float | None = None,
    alpha: float = 0.025,
    alternative: str = "greater",
    current_only: bool = False,
) -> dict[str, float]:
    """Anytime-valid two-way cluster-robust e-value (Howard et al. 2021 / Ramdas et al. 2023).

    Evaluates a Gaussian-mixture e-process on cumulative whole-pool contrast T and finite-sample
    adjusted centered two-way variance V_adj = V_2way * n / max(1, n - 3). Safe under arbitrary
    daily peeking and optional stopping (rejects whenever e_value >= 1/alpha, anytime_p <= alpha).
    """
    if alternative not in ALTERNATIVES:
        raise ValueError(f"alternative must be one of {ALTERNATIVES}, got {alternative!r}")
    if not (0.0 < alpha < 1.0):
        raise ValueError(f"alpha must be in (0, 1), got {alpha}")
    user_diffs, c_vec = _twoway_components(
        idents,
        pool,
        arm=arm,
        control=control,
        start=start,
        cutoff=cutoff,
        users=users,
        weight=weight,
        current_only=current_only,
    )
    n = user_diffs.size
    if n < 4 or not np.any(user_diffs != 0):
        return {"e_value": 1.0, "anytime_p": 1.0, "T": 0.0, "V_2way": 0.0}
    T = float(user_diffs.sum())
    dm = user_diffs - user_diffs.mean()
    v_u = float(np.sum(dm**2)) * (n / (n - 1))
    v_c = float(c_vec.sum())
    v_2way = max(v_u + v_c, v_u, 1e-12)
    v_adj = v_2way * (n / (n - 3))
    rho_val = float(rho) if rho is not None else max(v_adj / (2.0 * math.log(1.0 / alpha)), 1.0)
    r = rho_val / (rho_val + v_adj)
    exp_term = math.exp(min(500.0, 0.5 * (T**2) / (rho_val + v_adj)))
    if alternative == "greater":
        if T <= 0.0:
            ev = 0.0
        else:
            z_m = T / math.sqrt(v_adj * (v_adj / rho_val + 1.0))
            ev = float(2.0 * math.sqrt(r) * exp_term * norm.cdf(z_m))
    else:
        ev = float(math.sqrt(r) * exp_term)
    anytime_p = float(min(1.0, 1.0 / ev)) if ev > 0.0 else 1.0
    return {"e_value": ev, "anytime_p": anytime_p, "T": T, "V_2way": v_2way}


def active_speed_table(
    idents: pd.DataFrame,
    served: pd.DataFrame,
    *,
    control: str,
    start,
    cutoff,
    users: Sequence[int] | None = None,
    burst_cap_s: float = 180.0,
    min_gaps: int = 2,
    reps: int = 10000,
    seed: int = 0,
) -> pd.DataFrame:
    """Readback-only within-burst active identification speed (H2b, zero extra telemetry).

    Computes consecutive inter-ID intervals 0 < dt <= burst_cap_s within each (user, arm)
    stream, summarises each participant's median active rate 60 / median(dt) (IDs/min), and
    tests paired within-participant log-speed differences against ``control``.
    """
    lookup = _served_lookup(served)
    t0, t1 = _utc(start), _utc(cutoff)
    ts = pd.to_datetime(idents["created_at"], utc=True, errors="coerce")
    by = pd.to_numeric(idents["user_id"], errors="coerce")
    own = by.eq(pd.to_numeric(idents["observer_id"], errors="coerce")).fillna(False).astype(bool)
    keep = (
        idents["id"].isin(lookup.index)
        & by.notna()
        & ~own
        & ts.ge(t0)
        & ts.lt(t1)
        & idents["taxon_rank"].isin(SPECIES_RANKS)
    )
    if "current" in idents.columns:
        keep &= idents["current"].fillna(True).astype(bool)
    if users is not None:
        keep &= idents["user_id"].isin({int(u) for u in users})
    df = idents.loc[keep, ["id", "user_id"]].assign(ts=ts[keep])
    df["arm"] = df["id"].map(lookup["arm"])
    df = df.sort_values(["user_id", "ts"]).drop_duplicates(["user_id", "id"])
    df["prev_arm"] = df.groupby("user_id")["arm"].shift(1)
    df["dt"] = df.groupby("user_id")["ts"].diff().dt.total_seconds()
    burst = df[(df["arm"] == df["prev_arm"]) & (df["dt"] > 0) & (df["dt"] <= burst_cap_s)]

    per_ua = burst.groupby(["user_id", "arm"])["dt"].agg(["count", "median"]).unstack("arm")
    arms = [a for a in sorted(lookup["arm"].unique()) if a != control]
    rows = []
    for arm in arms:
        if ("count", arm) not in per_ua.columns or ("count", control) not in per_ua.columns:
            rows.append(
                {
                    "arm": arm,
                    "control": control,
                    "n_paired": 0,
                    "median_dt_s": np.nan,
                    "median_dt_ctrl_s": np.nan,
                    "speed_ratio": np.nan,
                    "p_signflip": 1.0,
                }
            )
            continue
        valid = (per_ua[("count", arm)] >= min_gaps) & (per_ua[("count", control)] >= min_gaps)
        sub = per_ua.loc[valid]
        if sub.empty:
            rows.append(
                {
                    "arm": arm,
                    "control": control,
                    "n_paired": 0,
                    "median_dt_s": np.nan,
                    "median_dt_ctrl_s": np.nan,
                    "speed_ratio": np.nan,
                    "p_signflip": 1.0,
                }
            )
            continue
        dt_a = sub[("median", arm)].to_numpy(dtype=np.float64)
        dt_c = sub[("median", control)].to_numpy(dtype=np.float64)
        log_gain = np.log(dt_c) - np.log(dt_a)
        rows.append(
            {
                "arm": arm,
                "control": control,
                "n_paired": int(len(sub)),
                "median_dt_s": float(np.median(dt_a)),
                "median_dt_ctrl_s": float(np.median(dt_c)),
                "speed_ratio": float(np.median(dt_c / dt_a)),
                "p_signflip": sign_flip_p(log_gain, reps=reps, seed=seed, alternative="greater"),
            }
        )
    return pd.DataFrame(rows)


def batch_echo_audit(
    idents: pd.DataFrame,
    obs: pd.DataFrame,
    *,
    start,
    cutoff,
    users: Sequence[int] | None = None,
    burst_cap_s: float = 180.0,
    min_run: int = 3,
) -> pd.DataFrame:
    """Within-participant batch-echo audit: error rate at run k >= min_run vs k == 0."""
    t0, t1 = _utc(start), _utc(cutoff)
    ts = pd.to_datetime(idents["created_at"], utc=True, errors="coerce")
    by = pd.to_numeric(idents["user_id"], errors="coerce")
    own = by.eq(pd.to_numeric(idents["observer_id"], errors="coerce")).fillna(False).astype(bool)
    keep = by.notna() & ~own & ts.ge(t0) & ts.lt(t1) & idents["taxon_rank"].isin(SPECIES_RANKS)
    if users is not None:
        keep &= idents["user_id"].isin({int(u) for u in users})
    df = idents.loc[keep].assign(ts=ts[keep]).sort_values(["user_id", "ts"]).copy()
    if df.empty or "taxon_id" not in df.columns:
        return pd.DataFrame(
            columns=[
                "user_id",
                "n_singleton",
                "n_long_run",
                "err_singleton",
                "err_long_run",
                "diff",
            ]
        )

    df["dt"] = df.groupby("user_id")["ts"].diff().dt.total_seconds()
    df["prev_tx"] = df.groupby("user_id")["taxon_id"].shift(1)
    same = (
        (df["taxon_id"].notna())
        & (df["taxon_id"] == df["prev_tx"])
        & (df["dt"] > 0)
        & (df["dt"] <= burst_cap_s)
    )
    runs = []
    cur = 0
    for s in same.to_numpy():
        cur = cur + 1 if s else 0
        runs.append(cur)
    df["run_k"] = runs

    err = np.zeros(len(df), dtype=bool)
    if "current" in df.columns:
        err |= ~df["current"].fillna(True).astype(bool)
    if "taxon_id" in obs.columns:
        final_tx = obs.drop_duplicates("id").set_index("id")["taxon_id"]
        mapped = df["id"].map(final_tx)
        err |= mapped.notna() & df["taxon_id"].notna() & (mapped != df["taxon_id"])
    df["is_err"] = err.astype(float)

    g0 = df[df["run_k"] == 0].groupby("user_id")["is_err"].agg(["count", "mean"])
    g_hi = df[df["run_k"] >= min_run].groupby("user_id")["is_err"].agg(["count", "mean"])
    joined = g0.merge(g_hi, left_index=True, right_index=True, suffixes=("_0", "_hi")).dropna()
    if joined.empty:
        return pd.DataFrame(
            columns=[
                "user_id",
                "n_singleton",
                "n_long_run",
                "err_singleton",
                "err_long_run",
                "diff",
            ]
        )
    return pd.DataFrame(
        {
            "user_id": joined.index.astype(int),
            "n_singleton": joined["count_0"].astype(int),
            "n_long_run": joined["count_hi"].astype(int),
            "err_singleton": joined["mean_0"].astype(float),
            "err_long_run": joined["mean_hi"].astype(float),
            "diff": (joined["mean_hi"] - joined["mean_0"]).astype(float),
        }
    ).reset_index(drop=True)


def _arm_blocks(
    idents: pd.DataFrame,
    pool: pd.DataFrame,
    *,
    start,
    cutoff,
    users: Sequence[int] | None = None,
    weight: str | None = None,
    session_gap_s: float = 1800.0,
) -> pd.DataFrame:
    """Segment each participant's readback stream into contiguous same-arm blitz blocks."""
    if weight is not None and weight not in WEIGHTS:
        raise ValueError(f"weight must be one of {WEIGHTS}, got {weight!r}")
    if session_gap_s <= 0:
        raise ValueError(f"session_gap_s must be > 0, got {session_gap_s}")
    lookup = _served_lookup(pool)
    t0, t1 = _utc(start), _utc(cutoff)
    ts = pd.to_datetime(idents["created_at"], utc=True, errors="coerce")
    by = pd.to_numeric(idents["user_id"], errors="coerce")
    own = by.eq(pd.to_numeric(idents["observer_id"], errors="coerce")).fillna(False).astype(bool)
    keep = (
        idents["id"].isin(lookup.index)
        & by.notna()
        & ~own
        & ts.ge(t0)
        & ts.lt(t1)
        & idents["taxon_rank"].isin(SPECIES_RANKS)
    )
    if "current" in idents.columns:
        keep &= idents["current"].fillna(True).astype(bool)
    if users is not None:
        keep &= idents["user_id"].isin({int(u) for u in users})
    cols = ["user_id", "arm", "n_ids", "value", "is_session_end"]
    if not keep.any():
        return pd.DataFrame(columns=cols)
    df = idents.loc[keep, ["id", "user_id"]].assign(ts=ts[keep])
    df["arm"] = df["id"].map(lookup["arm"])
    if weight in ("cell_score", "at_risk"):
        df["val"] = df["id"].map(_score(lookup, weight)).fillna(0.0).astype(np.float64)
    else:
        df["val"] = 1.0
    df = df.sort_values(["user_id", "ts"]).drop_duplicates(["user_id", "id"])
    g = df.groupby("user_id", sort=False)
    dt_prev = g["ts"].diff().dt.total_seconds()
    dt_next = -g["ts"].diff(-1).dt.total_seconds()
    prev_arm = g["arm"].shift(1)
    new_sess = dt_prev.isna() | (dt_prev > session_gap_s)
    new_block = new_sess | df["arm"].ne(prev_arm)
    df["block_id"] = new_block.cumsum()
    df["is_end"] = dt_next.isna() | (dt_next > session_gap_s)
    out = (
        df.groupby(["user_id", "block_id", "arm"], sort=False)
        .agg(n_ids=("id", "size"), value=("val", "sum"), is_session_end=("is_end", "any"))
        .reset_index()
        .drop(columns=["block_id"])
    )
    out["user_id"] = out["user_id"].astype(int)
    out["n_ids"] = out["n_ids"].astype(int)
    out["value"] = out["value"].astype(float)
    out["is_session_end"] = out["is_session_end"].astype(bool)
    return out


def _expected_reach_from_quits(quit_rates: Mapping[str, float]) -> dict[str, float]:
    """Closed-form expected reach probability per cycle in K-arm random-permutation rotation."""
    arms = list(quit_rates.keys())
    k = len(arms)
    if k == 0:
        return {}
    if k == 1:
        return {arms[0]: 1.0}
    q = {a: float(np.clip(quit_rates[a], 0.0, 0.999)) for a in arms}
    # Exact DP over subset survival weights handles arbitrary K without K! blowup.
    # For each target arm a, E[surv before a] = (1/K) * sum_{r=0}^{K-1} e_r(S \ {a}) / C(K-1, r)
    out: dict[str, float] = {}
    for a in arms:
        others = [1.0 - q[b] for b in arms if b != a]
        # Elementary symmetric polynomials e_0..e_{K-1} of survival probs of other arms
        e = [0.0] * k
        e[0] = 1.0
        for s in others:
            for r in range(k - 1, 0, -1):
                e[r] += e[r - 1] * s
        reach = sum(e[r] / math.comb(k - 1, r) for r in range(k)) / k
        out[a] = float(reach)
    return out


def session_attrition_audit(
    idents: pd.DataFrame,
    pool: pd.DataFrame,
    *,
    control: str,
    start,
    cutoff,
    users: Sequence[int] | None = None,
    session_gap_s: float = 1800.0,
    min_block_ids: int = 2,
) -> pd.DataFrame:
    """Zero-telemetry audit of endogenous session-stopping bias ('Quitter's Bonus').

    Segments public timestamped identifications into contiguous same-arm blitz blocks
    (filtering length-1 ambient singletons via ``min_block_ids``) and tests whether any
    treatment arm terminates volunteer sessions more often than ``control``. Also reports
    the closed-form K-arm exposure inflation ratio implied by the empirical quit hazards.
    """
    if min_block_ids < 1:
        raise ValueError(f"min_block_ids must be >= 1, got {min_block_ids}")
    lookup = _served_lookup(pool)
    arms = sorted(lookup["arm"].unique())
    if control not in arms:
        raise ValueError(f"control arm {control!r} not in {arms}")
    blocks = _arm_blocks(
        idents,
        pool,
        start=start,
        cutoff=cutoff,
        users=users,
        session_gap_s=session_gap_s,
    )
    blocks = blocks[blocks["n_ids"] >= min_block_ids]
    n_blk = {a: int((blocks["arm"] == a).sum()) for a in arms}
    n_end = {a: int(((blocks["arm"] == a) & blocks["is_session_end"]).sum()) for a in arms}
    q_hat = {a: (n_end[a] / n_blk[a] if n_blk[a] > 0 else 0.0) for a in arms}
    reach = _expected_reach_from_quits(q_hat)
    rows = []
    for arm in arms:
        if arm == control:
            continue
        tot_ends = n_end[arm] + n_end[control]
        share = float(n_end[arm] / tot_ends) if tot_ends > 0 else np.nan
        p_val = (
            float(binomtest(n_end[arm], tot_ends, 0.5, alternative="two-sided").pvalue)
            if tot_ends > 0
            else 1.0
        )
        bias_ratio = float(reach[arm] / reach[control]) if reach[control] > 0 else np.nan
        rows.append(
            {
                "arm": arm,
                "control": control,
                "n_blocks": n_blk[arm],
                "n_blocks_ctrl": n_blk[control],
                "n_ends": n_end[arm],
                "n_ends_ctrl": n_end[control],
                "quit_rate": float(q_hat[arm]),
                "quit_rate_ctrl": float(q_hat[control]),
                "end_share_vs_ctrl": share,
                "p_end_share": p_val,
                "exposure_bias_ratio": bias_ratio,
            }
        )
    return pd.DataFrame(rows)


def block_mean_contrast(
    idents: pd.DataFrame,
    pool: pd.DataFrame,
    *,
    arm: str,
    control: str,
    start,
    cutoff,
    users: Sequence[int] | None = None,
    weight: str | None = None,
    session_gap_s: float = 1800.0,
    min_block_ids: int = 2,
    alternative: str = "two-sided",
) -> dict[str, float]:
    """Paired within-participant per-block mean contrast robust to endogenous quitting.

    Divides each participant's arm total by their observed contiguous arm-block count
    (excluding length < ``min_block_ids`` ambient singletons) and weights paired contrasts
    by ``min(B_arm, B_ctrl)``, neutralizing post-batch Quitter's Bonus exposure inflation.
    """
    if alternative not in ALTERNATIVES:
        raise ValueError(f"alternative must be one of {ALTERNATIVES}, got {alternative!r}")
    if min_block_ids < 1:
        raise ValueError(f"min_block_ids must be >= 1, got {min_block_ids}")
    blocks = _arm_blocks(
        idents,
        pool,
        start=start,
        cutoff=cutoff,
        users=users,
        weight=weight,
        session_gap_s=session_gap_s,
    )
    blocks = blocks[blocks["arm"].isin((arm, control)) & (blocks["n_ids"] >= min_block_ids)]
    empty = {
        "n_paired": 0,
        "mean_per_block": float("nan"),
        "mean_per_block_ctrl": float("nan"),
        "ratio": float("nan"),
        "p_t": 1.0,
    }
    if blocks.empty:
        return empty
    agg = blocks.groupby(["user_id", "arm"])["value"].agg(["count", "mean"]).unstack("arm")
    if ("count", arm) not in agg.columns or ("count", control) not in agg.columns:
        return empty
    valid = (agg[("count", arm)] >= 1) & (agg[("count", control)] >= 1)
    sub = agg.loc[valid]
    n = len(sub)
    if n < 2:
        return {**empty, "n_paired": int(n)}
    w = np.minimum(
        sub[("count", arm)].to_numpy(dtype=np.float64),
        sub[("count", control)].to_numpy(dtype=np.float64),
    )
    ma = sub[("mean", arm)].to_numpy(dtype=np.float64)
    mc = sub[("mean", control)].to_numpy(dtype=np.float64)
    diffs = w * (ma - mc)
    tot_a = float((w * ma).sum())
    tot_c = float((w * mc).sum())
    w_sum = float(w.sum())
    ratio = tot_a / tot_c if tot_c > 0 else float("nan")
    dm = diffs - diffs.mean()
    v_u = float(np.sum(dm**2)) * (n / (n - 1))
    if v_u <= 1e-12:
        p_t = 1.0
    else:
        t_stat = float(diffs.sum()) / math.sqrt(v_u)
        p_t = (
            float(student_t.sf(t_stat, n - 1))
            if alternative == "greater"
            else float(2.0 * student_t.sf(abs(t_stat), n - 1))
        )
    return {
        "n_paired": int(n),
        "mean_per_block": tot_a / w_sum,
        "mean_per_block_ctrl": tot_c / w_sum,
        "ratio": float(ratio),
        "p_t": p_t,
    }


def holm(p: Mapping[str, float]) -> dict[str, float]:
    """Holm step-down adjusted p values, same keys."""
    keys = sorted(p, key=lambda k: p[k])
    out, running = {}, 0.0
    for i, k in enumerate(keys):
        running = max(running, min(1.0, (len(keys) - i) * p[k]))
        out[k] = running
    return out


def _total(col: pd.Series) -> int | float:
    """Column sum, kept fractional for weighted (float) counts."""
    return float(col.sum()) if col.dtype.kind == "f" else int(col.sum())


def analyse(
    counts: pd.DataFrame, *, control: str, reps: int = 10000, seed: int = 0
) -> pd.DataFrame:
    """One row per treatment arm against ``control``, with raw and Holm-adjusted p.

    ``p`` is the paired sign-flip permutation p, Holm-adjusted into ``p_holm``; ``p_sign`` is
    the exact binomial sign test on the same differences, reported unadjusted. This is the
    exploratory one-count comparison; the primary test is the record-level one that
    ``confirmatory`` runs, and there this sign-flip p is a secondary column.
    """
    if control not in counts.columns:
        raise ValueError(f"control arm {control!r} not in {list(counts.columns)}")
    rows = []
    for arm in (c for c in counts.columns if c != control):
        d = (counts[arm] - counts[control]).to_numpy()
        rows.append(
            {
                "arm": arm,
                "control": control,
                "n_identifiers": int(len(counts)),
                "total": _total(counts[arm]),
                "total_control": _total(counts[control]),
                "mean_diff": float(d.mean()) if d.size else 0.0,
                "p": sign_flip_p(d, reps=reps, seed=seed),
                "p_sign": sign_test_p(d),
            }
        )
    out = pd.DataFrame(rows, columns=list(RESULT_COLUMNS))
    adj = holm(dict(zip(out["arm"], out["p"], strict=True)))
    return out.assign(p_holm=out["arm"].map(adj))


def _print(res: pd.DataFrame) -> None:
    print("| " + " | ".join(res.columns) + " |")
    print("|" + "|".join("---" for _ in res.columns) + "|")
    for row in res.itertuples(index=False):
        print("| " + " | ".join(f"{v:.4g}" if isinstance(v, float) else str(v) for v in row) + " |")


def _users(path: Path) -> list[int]:
    lines = [ln.strip() for ln in path.read_text().splitlines()]
    try:
        return [int(ln) for ln in lines if ln and not ln.startswith("#")]
    except ValueError as e:
        raise SystemExit(f"{path}: one iNaturalist user id per line ({e})") from e


def _label_map(path: Path | None) -> dict[str, str] | None:
    if path is None:
        return None
    return json.loads(path.read_text())


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Pre-registered per-identifier arm comparison.",
        epilog=f"{PRIMARY_NOTE} {RECORD_NOTE}",
    )
    ap.add_argument("--idents", required=True, type=Path, help="read-back idents parquet")
    ap.add_argument(
        "--served",
        required=True,
        type=Path,
        nargs="+",
        help="one or more batches (id, arm) or served-log (id, label) parquet files",
    )
    ap.add_argument(
        "--label-map", type=Path, help="JSON {label: arm}, required if --served files are logs"
    )
    ap.add_argument(
        "--weight",
        choices=("primary", "none", "cell_score"),
        default="primary",
        help="primary: each list on its pinned outcome, one-sided with Holm over gap_first and "
        "similarity, novelty exploratory; none or cell_score: "
        "every list on one count (cell_score sums each identifier's served cell_score)",
    )
    ap.add_argument("--control", required=True)
    ap.add_argument("--start", required=True, help="blitz start timestamp")
    ap.add_argument("--cutoff", required=True, help="count identifications made before this")
    ap.add_argument("--users", type=Path, help="participant iNaturalist user ids, one per line")
    ap.add_argument("--placebo-start", help="also test [placebo-start, start), e.g. the freeze")
    ap.add_argument("--pool", type=Path, help="pool parquet (id, taxon_id); adds the at-risk rows")
    ap.add_argument("--taxon-status", type=Path, help="state/taxon_status.parquet, with --pool")
    ap.add_argument("--obs", type=Path, help="read-back obs parquet; adds the exposure check")
    ap.add_argument(
        "--pool-arms",
        type=Path,
        nargs="+",
        help="parquet files (id, arm, cell_score) of every pool record, served or not; adds "
        "p_pool. --idents must then cover the participants' IDs on unserved pool records",
    )
    ap.add_argument("--reps", type=int, default=10000)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    if a.weight == "primary" and a.users is None:
        ap.error("--weight primary counts participants only; give --users")
    if (a.pool is None) != (a.taxon_status is None):
        ap.error("--pool and --taxon-status go together")
    idents = pd.read_parquet(a.idents, engine="pyarrow")
    served_raw = pd.concat(
        [pd.read_parquet(p, engine="pyarrow") for p in a.served], ignore_index=True
    )
    served = served_arms(served_raw, _label_map(a.label_map))
    if a.weight != "none":
        n_missing = int(served["cell_score"].isna().sum())
        print(f"{n_missing} served record(s) with no cell_score (weighted as 0)")
    users = _users(a.users) if a.users else None
    windows = [("blitz", a.start, a.cutoff)]
    if a.placebo_start:
        windows.append(("placebo", a.placebo_start, a.start))
    print(PRIMARY_NOTE if a.weight == "primary" else RECORD_NOTE)
    for label, t0, t1 in windows:
        kw = {"start": t0, "cutoff": t1, "users": users}
        print(f"{label}: [{t0}, {t1})" + ("" if users is not None else ", all identifiers"))
        if a.weight == "primary":
            # Imported here: confirmatory builds on this module.
            from what_to_id.confirmatory import at_risk_rows, confirmatory

            # The record-level p is already the primary p here, so no p_record column.
            obs = pd.read_parquet(a.obs, engine="pyarrow") if a.obs else None
            pool_arms = None
            if a.pool_arms:
                pool_arms = pd.concat(
                    [pd.read_parquet(p, engine="pyarrow") for p in a.pool_arms], ignore_index=True
                )
            res = confirmatory(
                idents,
                served,
                control=a.control,
                reps=a.reps,
                seed=a.seed,
                obs=obs,
                pool=pool_arms,
                **kw,
            )
            if a.pool:
                flags = at_risk_flags(pd.read_parquet(a.pool), pd.read_parquet(a.taxon_status))
                risk = served.assign(at_risk=served["id"].map(flags))
                res = pd.concat(
                    [
                        res,
                        at_risk_rows(
                            idents, risk, control=a.control, reps=a.reps, seed=a.seed, **kw
                        ),
                    ],
                    ignore_index=True,
                )
        else:
            weight = None if a.weight == "none" else a.weight
            counts = identifier_counts(idents, served, weight=weight, **kw)
            res = analyse(counts, control=a.control, reps=a.reps, seed=a.seed)
            totals = record_totals(idents, served, weight=weight, **kw)
            res["p_record"] = [
                record_shuffle_p(
                    totals, served, arm=arm, control=a.control, reps=a.reps, seed=a.seed
                )
                for arm in res["arm"]
            ]
        _print(res)
    if a.obs:
        expo = exposure(pd.read_parquet(a.obs, engine="pyarrow"), served, users=users)
        who = "participants" if users is not None else "all users"
        print(f"exposure: served records marked reviewed, {who}, no timestamps")
        _print(exposure_summary(expo))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
