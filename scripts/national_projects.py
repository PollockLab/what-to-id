#!/usr/bin/env python3
"""Which iNaturalist projects the national map lists: the rule behind map_projects.PROJECTS_CA.

national_projects_counts.json beside this file was saved on 2026-12-23. 600 records were drawn
from the national map pool in each of the 13 provinces and territories (seed 20261223) and looked
up on iNaturalist with their projects; the file holds every project seen in 10 or more of the 13,
with ``records``, iNaturalist's count of its records in Canada that need an ID and have a photo.

The rule, applied here to that file: seen in MIN_PROVINCES or more; no more records than
MAX_RECORDS; then the largest first for as long as listing them all, 200 ids a request, stays
within SEED_REQUESTS. MAX_RECORDS and SEED_REQUESTS were chosen by hand, not derived: the cutoff is
the size of BC's project, which leaves out the projects that are a date range or the whole country,
and the request budget is what one seed at a request every 4 s was allowed, about 5 hours. With
these numbers two projects fit and the third (110783) does not.

    python scripts/national_projects.py
"""

import json
from pathlib import Path

MIN_PROVINCES = 10
MAX_RECORDS = 542_277  # BC Biodiversity Program (86886), counted the same way on the same day
SEED_REQUESTS = 4_200
PER_PAGE = 200


def pick(rows: list[dict]) -> list[dict]:
    ok = [r for r in rows if r["provinces"] >= MIN_PROVINCES and r["records"] <= MAX_RECORDS]
    out, left = [], SEED_REQUESTS
    for r in sorted(ok, key=lambda r: -r["records"]):
        left -= r["records"] // PER_PAGE + 1
        if left < 0:
            break
        out.append(r)
    return out


def saved() -> list[dict]:
    return json.loads(Path(__file__).with_name("national_projects_counts.json").read_text())


if __name__ == "__main__":
    for r in pick(saved()):
        print(f"{r['id']:>7} {r['records']:>9,} {r['provinces']:>2}/13  {r['title']}")
