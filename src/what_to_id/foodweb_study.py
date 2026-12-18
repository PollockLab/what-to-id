"""The Food web study's photo list, from a frozen labelling manifest, as one small static file.

    python -m what_to_id.foodweb_study --out SITE_DIR/foodweb-study.json [--csv MANIFEST.csv]

The manifest (src/what_to_id/foodweb_bc15_manifest.csv) is the frozen set the discovery-loop
paper is graded on: fifteen BC predators, one row per photo to label and, for search photos, per
(photo, pair). Built in burakekim/searchin-ecology-paper (pools_fifteen_v7 and its draw sets).
Three slices:

- draw: the top ten photos the search returned for each predator's first ten drawn prey;
- census: every photo of the predator's pool above the screening cut;
- sample: a random sample of the photos below the cut, each with its inverse inclusion weight.

The page shows each photo once, blind (no slice, pair or weight on the card), so a photo in two
slices or for two pairs gets one answer that counts for all its rows. The file keeps per photo
{"o": observation id, "u": the photo's URL, "i": its position in the observation, "r": predator
order of completion, "x": in the search index (1/0), "c" and "od": the predator's class and
order, "s": [[slice, weight, draw, rank, prey], ...]}
under "photos", keyed by photo id, plus the manifest version. Observation details (taxon, date,
place) come from foodweb-obs.json, fetched by id with `foodweb_obs --ids` on the same CSV.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

MANIFEST = Path(__file__).with_name("foodweb_bc15_manifest.csv")


def build(rows, name: str = MANIFEST.name) -> dict:
    photos: dict[str, dict] = {}
    version = ""
    for row in rows:
        if not photos:  # the header, once
            for col in ("predator_class", "predator_order"):
                if col not in row:
                    raise ValueError(f"{name}: no {col} column, rebuild the manifest with it")
        pid = str(int(row["photo_id"]))
        p = photos.setdefault(
            pid,
            {
                # 5 draw rows name the observation by UUID only: kept as text, the page skips them
                "o": int(row["obs_id"]) if row["obs_id"].isdigit() else row["obs_id"],
                "u": row["photo_url"],
                "i": int(row["photo_position"] or 0),
                "r": int(row["predator_rank_d64"]),
                "x": int(str(row["in_index"]).lower() == "true"),
                # the predator's class and order, from the manifest: no taxon table needed
                "c": row["predator_class"],
                "od": row["predator_order"],
                "s": [],
            },
        )
        p["r"] = min(p["r"], int(row["predator_rank_d64"]))
        s = [row["slice"], round(float(row["weight"] or 1), 4)]
        if row["slice"] == "draw":
            s += [int(row["draw_index"]), int(row["rank_in_draw"]), row["prey_canmw"]]
        p["s"].append(s)
        version = version or row["manifest_version"]
    return {"version": version, "photos": photos}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--csv", default=str(MANIFEST))
    a = ap.parse_args(argv)
    with open(a.csv, newline="") as f:
        try:
            out = build(csv.DictReader(f), a.csv)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 1
    if not out["photos"]:
        print("no manifest rows read", file=sys.stderr)
        return 1
    Path(a.out).write_text(json.dumps(out, separators=(",", ":")))
    print(len(out["photos"]), "photos ->", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
