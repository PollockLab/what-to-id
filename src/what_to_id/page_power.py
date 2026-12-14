"""Section 8 numbers and figures: simulated power of the confirmatory family.

The values are copied from the grid ``python -m what_to_id.power_weighted`` writes, 1,000 runs
per point, with seed 0 (the figures) and a check run with seed 1 (the ranges in the text). The
test is one-sided at 0.05 / 2, Holm over the two confirmatory comparisons. The pool is the
10,000-record preview with the map scores cached on 2026-09-29: the current where-to-blitz grid
scores the same records higher (mean 0.318 against 0.169), so a rerun needs those cached scores.
``WEIGHTED``: the "power" field of the rows with outcome "weighted" and exposure "blitz", per
id_factor. ``PLAIN``: the "power" field of the rows with outcome "plain", per lift.
``SCORE_MET``: the mean over one exposure's seed 0 rows of score_met_control and
score_met_data_poor. ``PREVIEW_NULL``: the "power" field of the preview rows at id_factor 1.0,
over both seeds: smallest, largest, mean; ``PREVIEW_NULL_BY_N``: its mean over the two seeds at 10
and at 50 participants. ``PREVIEW_AHEAD``: the largest "power" of any preview row, over both
seeds.
``PREVIEW_SPAN_DAYS``: newest minus oldest created_at per group in the scored preview pool.
``NOCAP``: the one row of ``NOCAP_RUN``, the blitz model with no cap on batches.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal

from what_to_id.page_svg import W, circle, line, svg, text

IDS = (10, 15, 20, 25, 30, 40, 50)
WEIGHTED = {
    0: {
        0.6: (0.244, 0.432, 0.581, 0.642, 0.708, 0.816, 0.889),
        0.8: (0.736, 0.905, 0.978, 0.984, 0.995, 0.998, 0.999),
        1.0: (0.946, 0.993, 1.0, 1.0, 1.0, 1.0, 1.0),
    },
    1: {
        0.6: (0.258, 0.449, 0.519, 0.659, 0.752, 0.807, 0.89),
        0.8: (0.748, 0.921, 0.973, 0.984, 0.996, 0.999, 1.0),
        1.0: (0.941, 0.993, 1.0, 1.0, 1.0, 1.0, 1.0),
    },
}
PLAIN = {
    0: {
        0.1: (0.146, 0.301, 0.416, 0.516, 0.625, 0.791, 0.862),
        0.2: (0.42, 0.671, 0.859, 0.931, 0.977, 0.996, 1.0),
        0.3: (0.673, 0.896, 0.977, 0.996, 1.0, 1.0, 1.0),
    },
    1: {
        0.1: (0.145, 0.292, 0.399, 0.507, 0.607, 0.77, 0.846),
        0.2: (0.427, 0.699, 0.87, 0.915, 0.979, 0.997, 0.999),
        0.3: (0.659, 0.906, 0.97, 0.993, 0.998, 1.0, 1.0),
    },
}
# control, data-poor; five decimals so the page's three-decimal rounding is not a double rounding
SCORE_MET = {"blitz": (0.15846, 0.36064), "preview": (0.16009, 0.16036)}
PREVIEW_NULL = (0.016, 0.052, 0.028)  # smallest, largest, mean
PREVIEW_NULL_BY_N = (0.0165, 0.046)  # at 10 and at 50 participants, mean of the two seeds
PREVIEW_AHEAD = 0.052
PREVIEW_PER_GROUP = 1000
PREVIEW_SPAN_DAYS = {"Plantae": 0.71, "Actinopterygii": 81.8}
NULL_RUNS = 14_000  # preview rows at id_factor 1.0: 7 participant counts, 2 seeds, 1,000 runs
_RUN = "uv run python -m what_to_id.power_weighted --pool preview_scores_with_created_at.parquet"
# The output names are those of the files the values above were copied from.
RERUN_ARGS = tuple(
    f"--reps 1000 --seed {s} --out {out}"
    for s, out in ((0, "weighted_grid.json"), (1, "weighted_grid_seed1.json"))
)
RERUN = tuple(f"{_RUN} {args}" for args in RERUN_ARGS)
# runs, participants, score met on the control and on the data-poor list, share ahead
NOCAP = (300, 20, 0.15909, 0.15779, 0.007)
NOCAP_ARGS = (
    '--identifiers 20 --factors 1.0 --exposures blitz --lifts "" --max-batches 0 '
    "--reps 300 --seed 0 --out weighted_nocap.json"
)
NOCAP_RUN = f"{_RUN} {NOCAP_ARGS}"


def p2(x: float) -> str:
    """Two decimals, halves rounded up: every value is an exact count out of 1,000 runs."""
    return str(Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def power_at(grid: Mapping[int, Mapping[float, Sequence[float]]], key: float, n: int) -> str:
    """Seed 0 and seed 1 power at n participants: one value, or a range when they round apart."""
    i = IDS.index(n)
    a, b = sorted((grid[0][key][i], grid[1][key][i]))
    return p2(a) if p2(a) == p2(b) else f"{p2(a)} to {p2(b)}"


def power_panel(series: Mapping[str, Sequence[float]], what: str) -> str:
    """Power against participants, one line per series, a legend and a dashed 0.8 line."""
    if not series:
        raise ValueError("power_panel needs at least one series")
    x0, x1, y0, y1 = 44, 388, 26, 206
    top_n = max(IDS)

    def px(n: float) -> float:
        return x0 + (x1 - x0) * n / top_n

    def py(p: float) -> float:
        return y1 - (y1 - y0) * p

    parts = []
    for p in (0, 0.2, 0.4, 0.6, 0.8, 1.0):
        parts.append(line(x0, py(p), x1, py(p), "grid"))
        parts.append(text(x0 - 5, py(p) + 4, f"{p:.1f}", "m", anchor="end"))
    for n in IDS:
        parts.append(text(px(n), y1 + 15, str(n), "m", anchor="middle"))
    parts.append(line(x0, py(0.8), x1, py(0.8), "lvl"))
    parts.append(line(x0, y1, x1, y1, "ax") + line(x0, y0, x0, y1, "ax"))
    parts.append(text((x0 + x1) / 2, y1 + 31, "participants", "m", anchor="middle"))
    parts.append(
        f'<text x="12" y="{(y0 + y1) / 2:g}" class="m" font-size="11" text-anchor="middle" '
        f'transform="rotate(-90 12 {(y0 + y1) / 2:g})">power</text>'
    )
    # The legend sits in the lower right: past 30 participants every line is above 0.4.
    lx, ly = px(30), py(0.3)
    for i, (name, row) in enumerate(series.items()):
        if len(row) != len(IDS):
            raise ValueError(f"series {name!r} has {len(row)} values for {len(IDS)} points")
        cls = f"pw{i + 1}"
        pts = list(zip(IDS, row, strict=True))
        path = " ".join(f"{px(n):.1f},{py(p):.1f}" for n, p in pts)
        parts.append(f'<polyline points="{path}" class="{cls}"/>')
        parts.extend(circle(px(n), py(p), 3, f"{cls}d") for n, p in pts)
        y = ly + i * 18
        parts.append(line(lx, y - 4, lx + 22, y - 4, cls) + circle(lx + 11, y - 4, 3, f"{cls}d"))
        parts.append(text(lx + 28, y, name, cls + "t"))
    label = f"Simulated power against participants, {what}: " + "; ".join(
        f"{name}, {n} participants, {p2(p)}"
        for name, row in series.items()
        for n, p in zip(IDS, row, strict=True)
    )
    return svg(y1 + 36, label, "".join(parts), w=W, max_px=640)
