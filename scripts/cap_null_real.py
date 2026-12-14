"""Size of the served-records test and the pool-wide test on real background IDs. Semi-synthetic.

Real: the records of one daily pool file (age, map score, taxon group) and their ID events up to
a later daily pool file (new IDs on records that stayed, plus one per record that left the pool).
Made up: the lists, drawn at random over 4 lists in each run, with the cap per list and group.
The lists are drawn after the IDs were made, so no list had any effect: a true null. Lists
compared: newest first (A) and map score first (C). Groups under 240,000 records are skipped.

Usage: PYTHONPATH=src python scripts/cap_null_real.py EARLIER.parquet LATER.parquet [runs] [seed]
Prints the share of runs with p <= 0.05, one-sided each way, then how far the two rules of
pool_adjust_sim.py cut the noise of the pool-wide plain count on these records.
"""

import sys

import numpy as np
import pandas as pd

from what_to_id.cells import score_records

CAP, REPS, ALPHA, HEAD = 2400, 299, 0.05, 30_000
BINS = 20


def events(earlier, later):
    cols = ["id", "created_at", "lat", "lon", "iconic_taxon", "ident_count"]
    m = pd.read_parquet(earlier, columns=cols).merge(
        pd.read_parquet(later, columns=["id", "ident_count"]),
        on="id",
        how="left",
        suffixes=("", "_later"),
    )
    gained = (m.ident_count_later - m.ident_count).clip(lower=0)
    m["ev"] = np.where(m.ident_count_later.isna(), 1.0, gained)
    m["score"] = score_records(m).fillna(0.0).to_numpy()
    m["t"] = pd.to_datetime(m.created_at, utc=True).astype("int64")
    return m


def group_rates(g, runs, rng):
    """Rows plain, weighted; columns served C ahead, served A ahead, pool C ahead, pool A ahead."""
    ev, score = g.ev.to_numpy(), g.score.to_numpy()
    by_age = np.argsort(-g.t.to_numpy(), kind="stable")[:HEAD]
    by_score = np.argsort(-score, kind="stable")[:HEAD]
    hot = np.flatnonzero(ev > 0)  # a record with no event adds 0 under every redraw
    rej, on_a = np.zeros((2, 4)), []
    for _ in range(runs):
        lab = rng.integers(0, 4, len(g))  # 0 = A, 1 = C, 2 and 3 = the other lists
        sa = by_age[lab[by_age] == 0][:CAP]
        sc = by_score[lab[by_score] == 1][:CAP]
        srv = np.concatenate([sa, sc])
        s_sign = np.r_[-np.ones(len(sa)), np.ones(len(sc))]
        pool = hot[lab[hot] < 2]
        p_sign = np.where(lab[pool] == 1, 1.0, -1.0)
        on_a.append(ev[sa].sum() / max(ev[srv].sum(), 1))
        for k, wt in enumerate((ev, ev * score)):
            for j, (idx, sign) in enumerate(((srv, s_sign), (pool, p_sign))):
                w = wt[idx]
                obs = (w * sign).sum()
                t = np.where(rng.random((REPS, len(idx))) < 0.5, 1.0, -1.0) @ w
                rej[k, 2 * j] += (1 + (t >= obs - 1e-9).sum()) / (REPS + 1) <= ALPHA
                rej[k, 2 * j + 1] += (1 + (t <= obs + 1e-9).sum()) / (REPS + 1) <= ALPHA
    return rej / runs, float(np.mean(on_a))


def noise_ratios(g):
    """Null sd of the pool-wide plain count under each rule, over the sd with every record.

    Each record's sign is a fair coin under the redraw, so the null variance is the sum of squares.
    reach: top 5 * CAP of either order (4 lists, so a list's first CAP sit in about the top
    4 * CAP).
    adjust: the count minus its mean in a BINS by BINS grid of age rank and score rank.
    """
    n, y = len(g), g.ev.to_numpy()
    arank = np.argsort(np.argsort(-g.t.to_numpy(), kind="stable"))
    srank = np.argsort(np.argsort(-g.score.to_numpy(), kind="stable"))
    reach = (arank < 5 * CAP) | (srank < 5 * CAP)
    cell = (arank * BINS // n) * BINS + srank * BINS // n
    size = np.maximum(np.bincount(cell, minlength=BINS * BINS), 1)
    adj = y - (np.bincount(cell, y, BINS * BINS) / size)[cell]
    base = (y**2).sum()
    return reach.sum(), np.sqrt((y[reach] ** 2).sum() / base), np.sqrt((adj**2).sum() / base)


if __name__ == "__main__":
    runs = int(sys.argv[3]) if len(sys.argv) > 3 else 300
    seed = int(sys.argv[4]) if len(sys.argv) > 4 else 0
    m = events(sys.argv[1], sys.argv[2])
    print(f"records {len(m)} events {int(m.ev.sum())} cap={CAP} runs={runs} seed={seed}")
    for group, g in m.groupby("iconic_taxon"):
        if len(g) < 8 * HEAD:
            continue
        r, on_a = group_rates(g, runs, np.random.default_rng(seed))
        print(f"{group} n={len(g)} events={int(g.ev.sum())} served events on A {on_a:.2f}")
        for k, name in enumerate(("plain", "weighted")):
            print(
                f"  {name:8s} served: C ahead {r[k, 0]:.3f}, A ahead {r[k, 1]:.3f}"
                f"   pool: C ahead {r[k, 2]:.3f}, A ahead {r[k, 3]:.3f}",
                flush=True,
            )
        n_reach, sd_reach, sd_adjust = noise_ratios(g)
        print(
            f"  noise sd over every record: reach ({n_reach} records) {sd_reach:.2f},"
            f" adjust {sd_adjust:.2f}"
        )
