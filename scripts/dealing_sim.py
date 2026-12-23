"""False alarms and power of the study's tests under how the page deals batches. Simulated.

A batch comes from one list, so a person's records reach the lists in lumps. Dealing rules:
  group : the turn order restarts in every taxon group and daily build (the page before this file)
  carry : the list dealt least so far, over groups and builds (identify_study.js nextBatch)
Tests, one-sided "tested list ahead" at 0.025, Holm's first step over two comparisons, on the
plain count of species-level IDs:
  record : every identified record on the two lists is a fair coin (the registered primary test,
           with every pool record served)
  person : each person's summed difference changes sign (analysis.sign_flip_p)

Usage: python scripts/dealing_sim.py [runs per row] [seed]. Prints one Markdown row per case.
Effort (records reviewed), visits, groups and skill are planning values with no source; the table
shows how the dealing and the tests behave, not what the blitz will give. Not modelled: records
met by two people, IDs made outside the page, and lists that differ in anything but the lift.
"""

import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from scipy.stats import binom

LISTS, LEVEL, FLIPS, LIFT = 4, 0.025, 999, 0.2
BASE = {"people": 25, "median": 100, "visits": 3, "groups": 3}
CASES = {
    "base": {},
    "10 people": {"people": 10},
    "50 people": {"people": 50},
    "median 30 records": {"median": 30},
    "median 50 records": {"median": 50},
    "median 300 records": {"median": 300},
    "one visit": {"visits": 1},
    "ten visits": {"visits": 10},
    "one taxon group": {"groups": 1},
}
DEALS = (("group", 120), ("carry", 120), ("group", 30), ("carry", 30), ("carry", 15))


def person(rng, rule, size, median, visits, groups):
    """(list, records) of every batch one person works; one visit is one daily build."""
    effort = max(1, round(rng.lognormal(np.log(median), 1.5)))
    days = min(effort, rng.geometric(1 / visits))
    turn = np.argsort(rng.permutation(LISTS))  # each list's place in the turn order
    dealt, in_group = np.zeros(LISTS, int), np.zeros((groups, LISTS), int)
    knows = rng.integers(1, groups + 1)
    out = []
    for day in 1 + rng.multinomial(effort - days, rng.dirichlet(np.ones(days))):
        n = min(int(rng.integers(1, knows + 1)), day)
        if rule == "group":
            in_group[:] = 0
        for g, left in zip(
            rng.permutation(knows)[:n], 1 + rng.multinomial(day - n, np.ones(n) / n), strict=True
        ):
            while left > 0:
                keys = (turn, in_group[g]) if rule == "group" else (turn, in_group[g], dealt)
                pick = int(np.lexsort(keys)[0])
                in_group[g, pick] += 1
                dealt[pick] += 1
                out.append((pick, min(left, size)))
                left -= size
    return np.array(out).T


def sign_flip(d, rng):
    d = d[d != 0]
    signs = rng.integers(0, 2, (FLIPS, d.size)) * 2 - 1
    return (1 + (signs @ d >= d.sum()).sum()) / (FLIPS + 1)


def row(job):
    """Share of runs where each test finds the tested list ahead, and lists met per person."""
    rule, size, lift, runs, seed, case = job
    case = {**BASE, **case}
    people = case.pop("people")
    rng = np.random.default_rng(seed)
    hits, met = np.zeros(2), 0
    for _ in range(runs):
        ids = np.zeros((people, 2))  # newest first, tested list
        for i in range(people):
            lists, n = person(rng, rule, size, **case)
            met += np.unique(lists).size
            skill = rng.beta(2, 3)
            ids[i, 0] = rng.binomial(n[lists == 0].sum(), skill)
            ids[i, 1] = rng.binomial(n[lists == 1].sum(), min(1, skill * (1 + lift)))
        control, tested = ids.sum(0)
        hits[0] += binom.sf(tested - 1, control + tested, 0.5) < LEVEL
        hits[1] += sign_flip(ids[:, 1] - ids[:, 0], rng) < LEVEL
    return *(hits / runs), met / (runs * people)


def main(runs=2000, seed=0):
    keys = [(name, rule, size) for name in CASES for rule, size in DEALS]
    jobs = [(r, s, lift, runs, seed, CASES[n]) for n, r, s in keys for lift in (0.0, LIFT)]
    with ProcessPoolExecutor() as pool:
        got = list(pool.map(row, jobs))
    print("| case | dealing | batch | lists met | false alarm, record | person | power, person |")
    print("|---|---|---|---|---|---|---|")
    for i, (name, rule, size) in enumerate(keys):
        (rec, per, met), (_, power, _) = got[2 * i], got[2 * i + 1]
        print(f"| {name} | {rule} | {size} | {met:.1f} | {rec:.3f} | {per:.3f} | {power:.2f} |")


if __name__ == "__main__":
    main(*(int(a) for a in sys.argv[1:]))
