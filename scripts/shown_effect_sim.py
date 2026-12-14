"""Effect of being shown on a record's ID count, from design-known show probabilities. Simulated.

Same model as cap_size_sim.py (one group, lists A newest first and C by map score, cap per list).
pi_i = share of assignment redraws in which record i is served. Hajek estimate over records with
0 < pi < 1, against the naive served-minus-unserved mean over the whole pool. The last row gives
each list a fixed number of IDs instead of independent ones per record.
"""

import sys

import numpy as np
from cap_size_sim import CAP, N, served_mask

REPS = 400  # redraws for pi


def one(rng, bg, trend, tool, lift, fixed=False):
    age = rng.permutation(N)
    score = rng.beta(0.5, 2.0, N)
    by_age, by_score = np.argsort(age), np.argsort(-score)
    lab = rng.random(N) < 0.5
    srv = served_mask(lab[None], by_age, by_score)[0]
    lam = np.exp(-age / (N / 10)) if trend else np.ones(N)
    y = rng.poisson(bg * lam / lam.sum()).astype(float)
    gain = tool * np.where(lab, lift, 1.0)  # each record's own effect of being shown
    if fixed:  # a fixed number of IDs per list, so its served records compete for them
        for on in (~lab, lab):
            budget = round(tool * (lift if on is lab else 1.0) * CAP)
            y += np.bincount(rng.choice(np.flatnonzero(srv & on), budget), minlength=N)
    else:
        y += rng.poisson(gain * srv)
    pi = served_mask(rng.random((REPS, N)) < 0.5, by_age, by_score).mean(0)
    ov = (pi > 0.02) & (pi < 0.98)
    w1, w0 = srv[ov] / pi[ov], (~srv[ov]) / (1 - pi[ov])
    hajek = (w1 * y[ov]).sum() / w1.sum() - (w0 * y[ov]).sum() / w0.sum()
    naive = y[srv].mean() - y[~srv].mean()
    # truth on the overlap set: a record there is shown on one list only; mean gain when shown
    truth = (gain[ov] * srv[ov] / pi[ov]).sum() / w1.sum()
    return hajek, naive, truth, ov.sum()


if __name__ == "__main__":
    sims = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    print(f"N={N} cap={CAP} sims={sims}; effect of being shown, IDs per record")
    print(f"{'scenario':38s} truth  hajek(bias, sd)   naive(bias)  overlap n")
    for name, sc in {
        "flat background, tool 0.25": (1000, False, 0.25, 1.0),
        "newer get more, tool 0.25": (1000, True, 0.25, 1.0),
        "newer get more, 3x background": (3000, True, 0.25, 1.0),
        "newer get more, lift 1.2 on C": (1000, True, 0.25, 1.2),
        "newer get more, no tool effect": (1000, True, 0.0, 1.0),
        "lift 1.2, fixed IDs per list": (1000, True, 0.25, 1.2, True),
    }.items():
        rng = np.random.default_rng(0)
        r = np.array([one(rng, *sc) for _ in range(sims)])
        h, n, t = r[:, 0], r[:, 1], r[:, 2]
        bias_h, bias_n = (h - t).mean(), (n - t).mean()
        print(
            f"{name:38s} {t.mean():.3f}  {bias_h:+.4f}, {h.std():.4f}   {bias_n:+.4f}"
            f"      {r[:, 3].mean():.0f}",
            flush=True,
        )
