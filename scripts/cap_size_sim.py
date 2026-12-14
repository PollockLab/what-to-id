"""Size and power of three record-level tests under the batch cap. Simulated, simplified model.

One taxon group, two lists in play: A = newest first (control), C = tested list ordered by a
map score. Each list serves the top CAP of its own order. Tests, all one-sided "C ahead of A":
  served : labels flipped only among the served records (the current primary test)
  pool   : labels flipped over the whole pool, statistic sums every pool record (intent to treat)
  rebuild: labels flipped over the whole pool, served sets rebuilt, statistic sums served only

Usage: python scripts/cap_size_sim.py [runs per row] [scenario index | share]. Prints the share
of runs with p <= 0.05. "share" sweeps the background IDs under the lift 1.2 row, plain count.
The planning values (pool size, ID volumes, score and recency shapes) have no
source; the table shows how the tests behave, not what the blitz will give.
"""

import sys

import numpy as np

N, CAP, REPS, SIMS, ALPHA = 20_000, 2_400, 299, 300, 0.05


def served_mask(lab, by_age, by_score):
    """lab: (R, N) bool, True = C. Rows of served flags under each list's own order and cap."""
    out = np.zeros_like(lab)
    a = ~lab[:, by_age]
    np.put_along_axis(out, by_age[None, :], a & (np.cumsum(a, 1) <= CAP), 1)
    c = lab[:, by_score]
    keep = np.zeros_like(lab)
    np.put_along_axis(keep, by_score[None, :], c & (np.cumsum(c, 1) <= CAP), 1)
    return out | keep


def one(rng, scen, weighted):
    age = rng.permutation(N)  # 0 = newest
    score = rng.beta(0.5, 2.0, N)
    by_age, by_score = np.argsort(age), np.argsort(-score)
    lab = rng.random(N) < 0.5
    srv = served_mask(lab[None], by_age, by_score)[0]
    bg, trend, tool, lift = scen
    lam = np.exp(-age / (N / 10)) if trend else np.ones(N)
    y = rng.poisson(bg * lam / lam.sum()).astype(float)
    if tool:  # IDs made through the page: served records only, the tested list times lift
        y += rng.poisson(tool * srv * np.where(lab, lift, 1.0))
    w = y * score if weighted else y
    sign = np.where(lab, 1.0, -1.0)
    obs_pool, obs_srv = (w * sign).sum(), (w * sign * srv).sum()
    draws = rng.random((REPS, N)) < 0.5
    dsign = np.where(draws, 1.0, -1.0)
    t_pool = dsign @ w
    t_srv = dsign[:, srv] @ w[srv]
    t_reb = (dsign * served_mask(draws, by_age, by_score)) @ w
    pairs = ((t_srv, obs_srv), (t_pool, obs_pool), (t_reb, obs_srv))
    return tuple((1 + (t >= o - 1e-9).sum()) / (REPS + 1) for t, o in pairs)


SCEN = {  # (background IDs over the pool, recency trend, tool IDs per served record, lift on C)
    "null: background only, flat": (1000, False, 0.0, 1.0),
    "null: background only, newer get more": (1000, True, 0.0, 1.0),
    "tool, no lift, flat background": (300, False, 0.25, 1.0),
    "tool, no lift, newer background": (300, True, 0.25, 1.0),
    "tool, lift 1.2 on C": (300, True, 0.25, 1.2),
    "tool, C at 0.6 rate": (300, True, 0.25, 0.6),
}

if __name__ == "__main__":
    sims = int(sys.argv[1]) if len(sys.argv) > 1 else SIMS
    print(f"N={N} cap={CAP} reps={REPS} sims={sims} alpha={ALPHA} one-sided, C ahead of A")
    print(f"{'scenario':40s} {'count':8s} served  pool  rebuild")
    if sys.argv[2:] == ["share"]:
        page = CAP * 0.25 * (1 + 1.2)  # expected IDs made through the page
        for bg in (0, 30, 100, 300, 1000, 3000):
            rng = np.random.default_rng(0)
            ps = np.array([one(rng, (bg, True, 0.25, 1.2), False) for _ in range(sims)])
            r = (ps <= ALPHA).mean(0)
            name = f"lift 1.2, off-page share {bg / (bg + page):.2f}"
            print(f"{name:40s} {'plain':8s} {r[0]:.3f}  {r[1]:.3f}  {r[2]:.3f}", flush=True)
        sys.exit()
    pick = slice(int(sys.argv[2]), int(sys.argv[2]) + 1) if len(sys.argv) > 2 else slice(None)
    for name, scen in list(SCEN.items())[pick]:
        for weighted in (False, True):
            rng = np.random.default_rng(0)
            ps = np.array([one(rng, scen, weighted) for _ in range(sims)])
            r = (ps <= ALPHA).mean(0)
            count = "weighted" if weighted else "plain"
            print(f"{name:40s} {count:8s} {r[0]:.3f}  {r[1]:.3f}  {r[2]:.3f}", flush=True)
