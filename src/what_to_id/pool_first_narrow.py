"""Level 3's part of the first lists (`pool_levels.pack_first`): the order Narrow it down opens in
and what its cards print, so the tab draws without the records.

`scores` is `score()` of identify_gaps.js at its DEFAULT weights: confidence by rank, survey gap,
at-risk value and variety. `risk` is `score()` of identify_www.js: the at-risk value of the
suggestion and of its runner-up, weighed by a softmax of their margin as the why file holds it."""

import numpy as np
import pandas as pd

RISK_WEIGHT, VARY_WEIGHT = 60, 40  # DEFAULT in identify_gaps.js
VARY_CAP = 20_000  # VCAP in identify_gaps.js
TEMP = 0.024  # identify_www.js
MARGIN_STEP, NO_MARGIN = 5, 255  # thousandths of cosine a step of the why file, and none


def margin_codes(margin: np.ndarray, step: float) -> np.ndarray:
    """Thousandths of cosine per record as the page reads them off the why file, 255 none."""
    margin = np.asarray(margin, np.float64)
    q = np.clip(np.floor(np.nan_to_num(margin) / step + 0.5), 0, 254).astype(np.int64)
    return np.where(np.isnan(margin), NO_MARGIN, q * MARGIN_STEP)


def risk(look, runner, code, taxa: list, listed: list) -> np.ndarray:
    """The expected at-risk value 0..1 per record: `look` and `runner` names or None, `code` from
    `margin_codes`, `taxa` the map's table and `listed` its [taxon id, tier, count] rows."""
    tier = {r[0]: r[1] for r in listed}
    ids = {t[0]: t[2] for t in taxa if t[2]}
    value = {n: (4 - tier[t]) / 3 for n, t in ids.items() if t in tier}

    def val(names):
        return pd.Series(names, dtype=object).map(value).fillna(0).to_numpy(np.float64)

    has = pd.notna(runner) & (code != NO_MARGIN)
    w = np.where(has, 1 / (1 + np.exp(code / 1000 / TEMP)), 0)
    return (1 - w) * val(look) + w * val(runner)


def scores(rank, n: int, gap, risk, varied, conf_weight: int, gap_weight: int) -> np.ndarray:
    """The page's default priority per record; `varied` is the farthest-first place, -1 none."""
    s = conf_weight * (1 - rank / n) + gap_weight * gap  # the page's steps: others tie differently
    s = s + RISK_WEIGHT * risk
    seen = (varied >= 0) & (varied < VARY_CAP)
    return (s + np.where(seen, VARY_WEIGHT * (1 - varied / VARY_CAP), 0)) / 100
