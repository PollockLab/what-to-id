"""Power of the pool-wide redraw with a label-blind restriction and adjustment. Simulated.

Same model as cap_size_sim.py, plain count, one-sided "C ahead of A". Every variant redraws the
lists over the whole pool and changes only what it sums, by rules fixed before the lists are drawn,
so each is exact:
  pool  : every record (p_pool)
  reach : only records in the top 2.5 * CAP of either order, the ones a list could serve
  adjust: the count minus its mean in a 20 by 20 bin of age rank and score rank, over all records
  both  : adjust, on the reach records

Usage: python scripts/pool_adjust_sim.py [runs per row] [seed]. Prints the share of runs with
p <= 0.05. Planning values with no source, as in cap_size_sim.py. The pool here is 8 times the
cap; in the real groups it is 250 to 600 times, where reach matters most and adjust does nothing
(cap_null_real.py).
"""

import sys

import numpy as np
from cap_size_sim import ALPHA, CAP, REPS, N, served_mask

BINS = 20


def one(rng, bg, trend, tool, lift):
    age = rng.permutation(N)
    score = rng.beta(0.5, 2.0, N)
    by_age, by_score = np.argsort(age), np.argsort(-score)
    lab = rng.random(N) < 0.5
    srv = served_mask(lab[None], by_age, by_score)[0]
    lam = np.exp(-age / (N / 10)) if trend else np.ones(N)
    y = rng.poisson(bg * lam / lam.sum()).astype(float)
    if tool:
        y += rng.poisson(tool * srv * np.where(lab, lift, 1.0))
    srank = np.empty(N, int)
    srank[by_score] = np.arange(N)
    reach = (age < 2.5 * CAP) | (srank < 2.5 * CAP)
    cell = (age * BINS // N) * BINS + srank * BINS // N
    means = np.bincount(cell, y, BINS * BINS) / np.bincount(cell, minlength=BINS * BINS)
    adj = y - means[cell]
    sign = np.where(lab, 1.0, -1.0)
    dsign = np.where(rng.random((REPS, N)) < 0.5, 1.0, -1.0)
    return [
        (1 + ((dsign @ w) >= (w * sign).sum() - 1e-9).sum()) / (REPS + 1)
        for w in (y, y * reach, adj, adj * reach)
    ]


SCEN = {  # (background IDs over the pool, recency trend, tool IDs per served record, lift on C)
    "lift 1.2, off-page 0.19, newer": (300, True, 0.25, 1.2),
    "lift 1.2, off-page 0.43, newer": (1000, True, 0.25, 1.2),
    "lift 1.2, off-page 0.69, newer": (3000, True, 0.25, 1.2),
    "lift 1.2, off-page 0.69, flat": (3000, False, 0.25, 1.2),
    "no lift, off-page 0.71, newer": (3000, True, 0.25, 1.0),
    "no lift, off-page 0.71, flat": (3000, False, 0.25, 1.0),
    "null: background only, newer": (1000, True, 0.0, 1.0),
    "null: background only, flat": (1000, False, 0.0, 1.0),
}

if __name__ == "__main__":
    sims = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    print(f"N={N} cap={CAP} reps={REPS} sims={sims} seed={seed} alpha={ALPHA} one-sided")
    print(f"{'scenario':32s} pool   reach  adjust both")
    for name, scen in SCEN.items():
        rng = np.random.default_rng(seed)
        r = (np.array([one(rng, *scen) for _ in range(sims)]) <= ALPHA).mean(0)
        print(f"{name:32s} {r[0]:.3f}  {r[1]:.3f}  {r[2]:.3f}  {r[3]:.3f}", flush=True)
