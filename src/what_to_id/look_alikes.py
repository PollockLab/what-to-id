"""iNaturalist's look-alikes of each taxon, in Canada, as a file the Identify page reads.

    python -m what_to_id.look_alikes collect --taxa IDS.json --table look-alikes.jsonl
    python -m what_to_id.look_alikes publish --table look-alikes.jsonl --out SITE_DIR

``collect`` asks ``similar_species`` once per taxon of the JSON list, one call every `GAP` seconds,
and appends a line ``[taxon id, [[look-alike id, count], ...]]``, highest count first. The count is
the observations in Canada that people gave both names; older lines hold the ids alone. It skips
the taxa the table holds, so a rerun goes on where the last stopped (start a new table when `PLACE`
changes). A taxon iNaturalist refuses (4xx) gets an empty list, as the page shows it; one it could
not answer is left for the next run. ``publish`` writes the table as gzipped JSON
``{taxon id: [[id, count], ...]}``, META.files.similar. The page asks iNaturalist for a taxon the
file lacks.
"""

import argparse
import gzip
import json
import time
from pathlib import Path

import requests

from what_to_id.inat import TIMEOUT, USER_AGENT
from what_to_id.site_files import publish

URL = "https://api.inaturalist.org/v1/identifications/similar_species"
NAME = "pool-similar.bin"
GAP = 4.0  # seconds between calls
KEEP = 4  # look-alikes a taxon, ROWS in identify_compare.js
PLACE = 6712  # Canada, on the BC page too, as identify_compare.js asks
GIVE_UP = 10  # failed calls in a row


def read_table(path: Path) -> dict[int, list]:
    """The table's taxa; a last line cut short by a stop is left out."""
    table = {}
    lines = path.read_text().split("\n") if path.exists() else []
    for line in lines[:-1]:
        taxon, similar = json.loads(line)
        table[taxon] = similar
    return table


def collect(taxa: list[int], path: Path, session: requests.Session, sleep=time.sleep) -> int:
    """Append each taxon the table lacks; returns how many iNaturalist could not answer."""
    held = read_table(path)
    if path.exists():  # a line cut short would swallow the next one
        path.write_text("".join(json.dumps(row) + "\n" for row in held.items()))
    failed = row = 0
    with path.open("a") as out:
        for taxon in dict.fromkeys(taxa):
            if taxon in held:
                continue
            sleep(GAP * (1 + 15 * row))
            try:
                r = session.get(URL, params={"taxon_id": taxon, "place_id": PLACE}, timeout=TIMEOUT)
                if r.status_code == 429 or r.status_code >= 500:
                    r.raise_for_status()
                results = r.json().get("results", []) if r.ok else []
                pairs = [[x["taxon"]["id"], x["count"]] for x in results if x.get("taxon")][:KEEP]
            except requests.RequestException:
                failed, row = failed + 1, row + 1
                if row == GIVE_UP:
                    raise
                continue
            row = 0
            out.write(json.dumps([taxon, pairs]) + "\n")
            out.flush()
    return failed


def pack(table: dict[int, list]) -> bytes:
    return gzip.compress(json.dumps(table, separators=(",", ":")).encode(), mtime=0)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("what", choices=("collect", "publish"))
    p.add_argument("--table", type=Path, required=True)
    p.add_argument("--taxa", type=Path)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.what == "collect":
        if not a.taxa:
            p.error("collect needs --taxa")
        with requests.Session() as session:
            session.headers["User-Agent"] = USER_AGENT
            failed = collect(json.loads(a.taxa.read_text()), a.table, session)
        print(f"{len(read_table(a.table))} taxa held, {failed} not answered")
        return
    if not a.out:
        p.error("publish needs --out")
    table = read_table(a.table)
    if not table:
        raise SystemExit(f"{a.table} holds no taxa")
    print(publish(a.out, "similar", NAME, pack(table)))


if __name__ == "__main__":
    main()
