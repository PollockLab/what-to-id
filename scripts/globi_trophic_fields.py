"""The iNaturalist observation fields GloBI reads as feeding, as the table foodweb_obs fetches.

    python scripts/globi_trophic_fields.py GLOBI_INATURALIST_CHECKOUT/interaction_types_mapping.csv

Source: github.com/globalbioticinteractions/inaturalist, interaction_types_mapping.csv (field URL
to RO term). GloBI's labels are stale for renamed fields ("Interaction: Preyed upon" is
"Interaction->Preyed on" on iNaturalist) and the API searches by name, so each field's current
name and use count are read by id from inaturalist.org/observation_fields/ID.json (read-only, 1
request per second). Writes src/what_to_id/globi_trophic_fields.csv: id, name, kind (eating: the
field names the prey, by: the predator), ro (GloBI's term), uses (worldwide values at the run).
"""

import csv
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

KIND = {
    "eats": "eating",
    "preys on": "eating",
    "kills": "eating",
    "eaten by": "by",
    "preyed on by": "by",
    "is killed by": "by",
}
OUT = Path(__file__).parent.parent / "src/what_to_id/globi_trophic_fields.csv"


def main(mapping: str) -> None:
    rows = []
    for r in csv.DictReader(Path(mapping).read_text().splitlines()):
        ro = r["mapped_to_interaction_type_label"].strip()
        if ro not in KIND:
            continue
        fid = int(r["provided_interaction_type_id"].rsplit("/", 1)[1])
        req = urllib.request.Request(
            f"https://www.inaturalist.org/observation_fields/{fid}.json",
            headers={"User-Agent": "what-to-id"},
        )
        try:
            f = json.load(urllib.request.urlopen(req, timeout=60))
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            print("field", fid, "no longer exists on iNaturalist, skipped", file=sys.stderr)
            continue
        finally:
            time.sleep(1)
        rows.append([fid, f["name"], KIND[ro], ro, f["values_count"]])
    assert rows, "no trophic rows in the mapping"
    with open(OUT, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "name", "kind", "ro", "uses"])
        w.writerows(sorted(rows, key=lambda x: -x[4]))
    print(len(rows), "fields ->", OUT)


if __name__ == "__main__":
    main(sys.argv[1])
