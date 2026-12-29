"""The confirmatory family: each tested list against the control, on its own primary outcome.

The pre-registration fixes one pinned outcome per tested list before the blitz, and ``PRIMARY``
pins it here: the weighted count (``cell_score``) for ``gap_first`` (H1), the plain count for
``similarity`` (H2) and ``novelty`` (H3). ``confirmatory`` counts participants only (``users``
is required), leaves out IDs the observer made on their own record, and runs on both counts the
record-level re-randomisation test (``analysis.record_totals`` and
``analysis.record_shuffle_p``, the records on the tested list or the control redrawn between
those two lists with probability 1/2 each, the other lists left in place). Its null is that for
every record, sitting on the tested list or the control does not change whether, when or by whom
it is identified; other lists may have effects. That p is each row's ``p``.

Only H1 and H2 (``HOLM_FAMILY``) are confirmatory: their pinned-count rows have role
"primary", a one-sided p in the direction of the tested list ahead of the control, and Holm
over those two p values only (family-wise 0.05). H3's pinned-count row has role
"exploratory": a two-sided p, reported unadjusted, with ``p_holm`` NaN. Each list's other count
is a "secondary" row with a two-sided p and no Holm adjustment. The paired sign-flip p
(``p_signflip``) and the exact sign test (``p_sign``) are two-sided and reported on every row as
secondary checks. A tested list with no pinned outcome raises a ValueError that names it, so no
list enters the family without a stated outcome, and so does a design list (the control or a
tested list) with no served records.
"""

from __future__ import annotations

import warnings
from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd

from what_to_id.analysis import (
    analyse,
    exposure,
    holm,
    identifier_counts,
    record_shuffle_p,
    record_totals,
    served_arms,
    twoway_pool_p,
    twoway_wild_p,
)

PRIMARY: dict[str, str] = {"gap_first": "cell_score", "similarity": "none", "novelty": "none"}
# H1 and H2: one-sided, Holm over these two. The other pinned list (novelty, H3) is exploratory.
HOLM_FAMILY = ("gap_first", "similarity")
ROLES = ("primary", "exploratory", "secondary")
OUTCOME = {"cell_score": "weighted", "none": "plain"}
COLUMNS = (
    "arm",
    "control",
    "outcome",
    "role",
    "n_identifiers",
    "total",
    "total_control",
    "mean_diff",
    "ratio",
    "ratio_lo",
    "ratio_hi",
    "ratio_exposure",
    "p",
    "p_pool",
    "p_twoway",
    "p_twoway_wild",
    "p_signflip",
    "p_sign",
    "p_holm",
)


def ratio_interval(
    counts: pd.DataFrame,
    arm: str,
    control: str,
    *,
    reps: int,
    seed: int,
    level: float = 0.95,
    one_sided: bool = False,
) -> tuple[float, float, float]:
    """Ratio of the list's total to the control's, with a bootstrap-t interval over participants.

    Participants are resampled; each resample's ratio is studentised with the delta-method
    standard error of a ratio of sums. Calibration (``python -m what_to_id.calibration``) found
    it closer to nominal than the percentile and BCa methods with 10 to 20 participants.
    ``one_sided`` gives a lower bound at ``level`` with ``ratio_hi = inf``, matching a one-sided
    test; otherwise a two-sided interval. The interval describes variation between participants
    only; it does not use the record-level redraw, so the test decides a finding. NaN when the
    control total is 0 or fewer than 2 rows; NaN bounds when no resample has a finite statistic.
    """
    a, c = counts[arm].to_numpy(float), counts[control].to_numpy(float)
    active = (a + c) > 0
    a, c = a[active], c[active]
    if len(a) < 2 or c.sum() == 0:
        return (np.nan, np.nan, np.nan)
    ratio = a.sum() / c.sum()
    idx = np.random.default_rng(seed).integers(0, len(a), size=(min(reps, 2000), len(a)))
    with np.errstate(divide="ignore", invalid="ignore"):
        ab, cb = a[idx], c[idx]
        rb = ab.sum(1) / cb.sum(1)
        t = (rb - ratio) / (np.sqrt(((ab - rb[:, None] * cb) ** 2).sum(1)) / cb.sum(1))
    t = t[np.isfinite(t)]
    if t.size == 0:
        return (ratio, np.nan, np.nan)
    se = np.sqrt(((a - ratio * c) ** 2).sum()) / c.sum()
    tail = 1 - level if one_sided else (1 - level) / 2
    lo = max(0.0, ratio - se * np.quantile(t, 1 - tail))
    return (
        float(ratio),
        float(lo),
        np.inf if one_sided else float(ratio - se * np.quantile(t, tail)),
    )


def exposure_ratio(counts: pd.DataFrame, expo: pd.DataFrame, arm: str, control: str) -> float:
    """Ratio of the list's count per reviewed record to the control's, secondary to ``ratio``.

    ``expo`` is ``analysis.exposure``: served records each participant marked reviewed, per list.
    Only participants with exposure on both lists enter, so an uneven rotation split does not
    move the ratio. NaN when no participant qualifies or the control's count there is 0.
    """
    e = expo.reindex(index=counts.index, columns=[arm, control], fill_value=0)
    both = (e > 0).all(axis=1).to_numpy()
    if not both.any() or counts.loc[both, control].sum() == 0:
        return np.nan
    rate = counts.loc[both, [arm, control]].sum() / e.loc[both].sum()
    return float(rate[arm] / rate[control])


def primary_outcome(arm: str, *, primary: Mapping[str, str] = PRIMARY) -> str:
    """The pinned primary weighting of a tested list; a clear error names a list with none."""
    if arm not in primary:
        raise ValueError(f"no primary outcome pinned for list {arm!r}; pinned: {sorted(primary)}")
    return primary[arm]


def role(
    arm: str,
    weight: str,
    *,
    primary: Mapping[str, str] = PRIMARY,
    holm_family: Sequence[str] = HOLM_FAMILY,
) -> str:
    """Row role: primary for Holm-family pinned counts, exploratory for others, else secondary."""
    if primary_outcome(arm, primary=primary) != weight:
        return "secondary"
    return "primary" if arm in holm_family else "exploratory"


def alternative(
    arm: str,
    weight: str,
    *,
    primary: Mapping[str, str] = PRIMARY,
    holm_family: Sequence[str] = HOLM_FAMILY,
) -> str:
    """The record-level test's direction: one-sided ("greater") on primary rows only."""
    return (
        "greater"
        if role(arm, weight, primary=primary, holm_family=holm_family) == "primary"
        else "two-sided"
    )


def family(
    results: Mapping[str, pd.DataFrame],
    *,
    primary: Mapping[str, str] = PRIMARY,
    holm_family: Sequence[str] = HOLM_FAMILY,
) -> pd.DataFrame:
    """Primary, exploratory and secondary rows from per-weighting results, Holm on primaries.

    ``results`` maps each weighting in ``OUTCOME`` to a frame with one row per tested list:
    the ``analyse`` columns, with ``p`` the record-level p (sided as ``alternative`` says) and
    the sign-flip p in ``p_signflip``. Holm runs over the primary rows' ``p`` only; the
    exploratory and secondary rows get ``p_holm`` NaN. Any ``p_holm`` already there, which
    would adjust over every arm on one count, is dropped.
    """
    missing = [w for w in OUTCOME if w not in results]
    if missing:
        raise ValueError(f"results missing weightings {missing}")
    rows = []
    for weight, res in results.items():
        for row in res.drop(columns="p_holm", errors="ignore").to_dict("records"):
            rows.append(
                {
                    **row,
                    "outcome": OUTCOME[weight],
                    "role": role(row["arm"], weight, primary=primary, holm_family=holm_family),
                }
            )
    out = pd.DataFrame(rows, columns=[c for c in COLUMNS if c != "p_holm"])
    is_primary = out["role"].eq("primary")
    adj = holm(dict(zip(out.loc[is_primary, "arm"], out.loc[is_primary, "p"], strict=True)))
    out["p_holm"] = np.where(is_primary, out["arm"].map(adj), np.nan)
    # The family comes first, then the exploratory row, then the secondary rows.
    out = out.sort_values(
        ["role", "arm"], key=lambda c: c.map(ROLES.index) if c.name == "role" else c
    )
    return out.reset_index(drop=True)


def confirmatory(
    idents: pd.DataFrame,
    served: pd.DataFrame,
    *,
    control: str,
    start,
    cutoff,
    users: Sequence[int] | None,
    reps: int = 10000,
    seed: int = 0,
    obs: pd.DataFrame | None = None,
    pool: pd.DataFrame | None = None,
    primary: Mapping[str, str] | None = None,
    holm_family: Sequence[str] | None = None,
    current_only: bool = False,
) -> pd.DataFrame:
    """Each tested list against ``control`` on its pinned outcome, Holm over H1 and H2.

    ``pool`` (id, arm, cell_score for every pool record on the design's lists, served or not)
    adds ``p_pool``: the same redraw over the whole pool, each record's identifications counted
    whether or not it was served. ``p`` redraws only the served records, and under a binding cap
    those are the top of each list's own order, so their lists are not exchangeable; the pool's
    are, so ``p_pool`` is exact with or without the cap. It is NaN without ``pool``. ``idents``
    must then hold the participants' identifications on unserved pool records too.

    ``obs`` (the read-back, with ``reviewed_by``) adds ``ratio_exposure``, the ratio per reviewed
    record; it is secondary, outside the Holm family, and NaN without ``obs``.

    ``users`` is the participant list and must not be empty: the family counts participants
    only. Every design list, ``control`` and each list in ``PRIMARY``, must have served records,
    and the record-level redraw runs over those lists.
    """
    if users is None or len(users) == 0:
        raise ValueError("confirmatory counts participants only; users must not be empty")
    served = served_arms(served)
    if pool is not None:
        pool = served_arms(pool)
        on_pool = served["id"].map(pool.set_index("id")["arm"])
        wrong = served.loc[on_pool.ne(served["arm"]), "id"].tolist()
        if wrong:
            raise ValueError(f"{len(wrong)} served ids missing from pool or on another list there")
    prim_map = PRIMARY if primary is None else primary
    h_fam = HOLM_FAMILY if holm_family is None else tuple(holm_family)
    arms = sorted(served["arm"].unique())
    if control not in arms:
        raise ValueError(f"control arm {control!r} not in {arms}")
    for arm in arms:
        if arm != control:
            primary_outcome(arm, primary=prim_map)
    design = sorted([control, *prim_map])
    empty = [arm for arm in design if arm not in arms]
    if empty:
        raise ValueError(f"lists with no served records: {empty}; the family needs every list")
    kw = {"start": start, "cutoff": cutoff, "users": users, "current_only": current_only}
    results = {}
    for weight in OUTCOME:
        w = None if weight == "none" else weight
        counts = identifier_counts(idents, served, weight=w, **kw)
        counts = counts.reindex(sorted({int(u) for u in users}), fill_value=0)
        if w is None:
            n_ided = int((counts.sum(axis=1) > 0).sum())
            if n_ided == 0:
                raise ValueError("no participant has a counted identification; nothing to test")
            if n_ided < 2:
                warnings.warn(f"only {n_ided} participant has a counted ID", stacklevel=2)
        res = analyse(counts, control=control, reps=reps, seed=seed)
        ci = [
            ratio_interval(
                counts,
                a,
                control,
                reps=reps,
                seed=seed,
                one_sided=role(a, weight, primary=prim_map, holm_family=h_fam) == "primary",
            )
            for a in res["arm"]
        ]
        res[["ratio", "ratio_lo", "ratio_hi"]] = ci
        res["ratio_exposure"] = np.nan
        if obs is not None:
            expo = exposure(obs, served, users=users)
            res["ratio_exposure"] = [exposure_ratio(counts, expo, a, control) for a in res["arm"]]

        def record_p(frame: pd.DataFrame, w=w, weight=weight, res=res) -> list[float]:
            totals = record_totals(idents, frame, weight=w, **kw)
            return [
                record_shuffle_p(
                    totals,
                    frame,
                    arm=arm,
                    control=control,
                    arms=design,
                    reps=reps,
                    seed=seed,
                    alternative=alternative(arm, weight, primary=prim_map, holm_family=h_fam),
                )
                for arm in res["arm"]
            ]

        pool_p = np.nan
        tw_p = np.nan
        wb_p = np.nan
        if pool is not None:
            # A record nobody identified adds 0 under every redraw, so only the others are drawn.
            ided = record_totals(idents, pool, weight=None, **kw)
            pool_p = record_p(pool[pool["id"].isin(ided.index[ided > 0])])
            tw_p = [
                twoway_pool_p(
                    idents,
                    pool,
                    arm=arm,
                    control=control,
                    weight=w,
                    alternative=alternative(arm, weight, primary=prim_map, holm_family=h_fam),
                    **kw,
                )
                for arm in res["arm"]
            ]
            wb_p = [
                twoway_wild_p(
                    idents,
                    pool,
                    arm=arm,
                    control=control,
                    weight=w,
                    reps=min(reps, 2000),
                    seed=seed,
                    alternative=alternative(arm, weight, primary=prim_map, holm_family=h_fam),
                    **kw,
                )
                for arm in res["arm"]
            ]
        res = res.rename(columns={"p": "p_signflip"})
        results[weight] = res.assign(
            p=record_p(served), p_pool=pool_p, p_twoway=tw_p, p_twoway_wild=wb_p
        )
    return family(results, primary=prim_map, holm_family=h_fam)


def at_risk_rows(
    idents: pd.DataFrame,
    served: pd.DataFrame,
    *,
    control: str,
    start,
    cutoff,
    users: Sequence[int] | None,
    reps: int = 10000,
    seed: int = 0,
    current_only: bool = False,
) -> pd.DataFrame:
    """The at-risk outcome beside the family: species-level IDs on SARA or BC S1-S3 records.

    ``served`` carries the 0/1 ``at_risk`` column (``taxon_status.at_risk_flags``). A secondary,
    descriptive outcome, not in ``HOLM_FAMILY``: two-sided record-level p per tested list,
    ``p_holm`` NaN. Same inputs and checks as ``confirmatory``, for the tested lists only.
    """
    if users is None or len(users) == 0:
        raise ValueError("at_risk_rows counts participants only; users must not be empty")
    served = served_arms(served)
    if "at_risk" not in served.columns:
        raise ValueError("served has no at_risk column")
    kw = {"start": start, "cutoff": cutoff, "users": users, "current_only": current_only}
    counts = identifier_counts(idents, served, weight="at_risk", **kw)
    res = analyse(counts, control=control, reps=reps, seed=seed)
    totals = record_totals(idents, served, weight="at_risk", **kw)
    record = [
        record_shuffle_p(totals, served, arm=arm, control=control, reps=reps, seed=seed)
        for arm in res["arm"]
    ]
    res = res.rename(columns={"p": "p_signflip"}).assign(p=record, p_holm=np.nan)
    res = res.assign(outcome="at_risk", role="secondary")
    return res.reindex(columns=list(COLUMNS))
