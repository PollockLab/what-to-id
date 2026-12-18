"""Write src/what_to_id/invasive_bc_taxa.json: the taxa iNaturalist counts as introduced in BC.

Usage: uv run python scripts/invasive_bc_taxa.py [--out FILE] [--force]
With WHAT_TO_ID_PLACE_ID=6712 it writes invasive_ca_taxa.json for all Canada.
"""

import os

import reference_common as rc

PLACE = int(os.environ.get("WHAT_TO_ID_PLACE_ID", "7085"))
NAME = "invasive_bc_taxa.json" if PLACE == 7085 else "invasive_ca_taxa.json"
QUERY = f"place_id={PLACE}&introduced=true&captive=false"


def main():
    a = rc.parse_args(rc.DATA / NAME)
    ids = {r["taxon"]["id"] for r in rc.species_counts(QUERY)}
    doc = {
        "source": f"iNaturalist /v1/observations/species_counts?{QUERY}",
        # captive=false: zoo and garden records mark a taxon introduced; needs-ID records are wild
        "rule": f"taxa with wild observations in place {PLACE} iNaturalist counts as introduced",
        "taxa": sorted(ids),
    }
    rc.write(a.out, doc, a.force)


if __name__ == "__main__":
    main()
