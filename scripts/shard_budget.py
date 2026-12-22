#!/usr/bin/env python3
"""Compare one daily-ca shard job with its budgets and write a step summary table.

    shard_budget.py --start EPOCH --time-log FILE --summary FILE

The wall time is from --start to now, the peak memory is the largest `peak N KB` on a
`daily.sh build` line of the /usr/bin/time log, the disk is what is used on --disk-path. The bars
come from BUDGET_WALL_MIN, BUDGET_PEAK_GB and BUDGET_DISK_GB. A bar crossed or a measurement
missing prints a ::warning:: line; the exit status is always 0, so a budget never fails the job.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import time
from pathlib import Path

GB = 1024**3
PEAK = re.compile(r"daily\.sh build took .*peak (\d+) KB")


def peak_gb(text: str) -> float | None:
    kb = [int(m) for m in PEAK.findall(text)]
    return max(kb) * 1024 / GB if kb else None


def rows(wall_min, peak, disk, bars):
    """(name, value, bar, unit) per budget; a value is None when it was not measured."""
    return [
        ("Wall time", wall_min, bars[0], "min"),
        ("Peak memory (build)", peak, bars[1], "GB"),
        ("Disk used", disk, bars[2], "GB"),
    ]


def report(measured):
    table = ["| Budget | Used | Bar | |", "|---|---|---|---|"]
    warnings = []
    for name, value, bar, unit in measured:
        if value is None:
            table.append(f"| {name} | not measured | {bar:g} {unit} | ? |")
            warnings.append(f"::warning::{name} was not measured, so its budget is unchecked")
        elif value > bar:
            table.append(f"| {name} | {value:.1f} {unit} | {bar:g} {unit} | over |")
            warnings.append(f"::warning::{name} {value:.1f} {unit} is over the {bar:g} {unit} bar")
        else:
            table.append(f"| {name} | {value:.1f} {unit} | {bar:g} {unit} | ok |")
    return "\n".join(table) + "\n", warnings


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--start", help="job start, epoch seconds")
    ap.add_argument("--time-log", type=Path)
    ap.add_argument("--summary", type=Path, required=True)
    ap.add_argument("--disk-path", default="/")
    args = ap.parse_args(argv)
    bars = [
        float(os.environ.get(k, "inf"))
        for k in ("BUDGET_WALL_MIN", "BUDGET_PEAK_GB", "BUDGET_DISK_GB")
    ]
    wall = (time.time() - float(args.start)) / 60 if args.start else None
    log = (
        args.time_log.read_text(errors="replace")
        if args.time_log and args.time_log.exists()
        else ""
    )
    disk = shutil.disk_usage(args.disk_path).used / GB
    table, warnings = report(rows(wall, peak_gb(log), disk, bars))
    with args.summary.open("a") as f:
        f.write("### Shard budgets\n\n" + table)
    print(*warnings, sep="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
