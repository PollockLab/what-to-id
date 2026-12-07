"""Agreement between Food web annotators on the photos two of them answered.

    python -m what_to_id.eating_agreement food-web-annotations-part-*.csv

Each file is one annotator's export from the Food web page; the file name stands for the annotator.
Per answer column it prints the photos with two or more answers, the share on which every answer
is the same, and Krippendorff's alpha for nominal data. An empty cell counts as no answer, so a
photo one annotator skipped is not a disagreement. Alpha is ``nan`` when every answer is the same
value, because chance agreement is then undefined.

`--key foodweb-study-key.csv` (made on a laptop by `foodweb_obs --ids FILE --key PATH`, never by
the site build) also scores each annotator against the observers: on the photos where a feeding
field names the prey, the share answered eating, and among those the share whose prey has the
field's genus. The second is a lower bound, because a field that names a family or a class
matches no genus.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

COLUMNS = ["answer", "is_predator", "is_prey", "is_eating", "label", "predator", "prey"]


def read_exports(paths: list[Path]) -> pd.DataFrame:
    """One row per annotator and photo; an annotator's later row for a photo replaces earlier."""
    frames = [
        pd.read_csv(p, dtype=str, keep_default_na=False).assign(annotator=p.stem) for p in paths
    ]
    if not frames:
        return pd.DataFrame(columns=["annotator", "observation_id", *COLUMNS])
    df = pd.concat(frames, ignore_index=True)
    return df.drop_duplicates(["annotator", "observation_id"], keep="last").reset_index(drop=True)


def alpha(units: list[list[str]]) -> float:
    """Krippendorff's alpha, nominal, over units that each hold two or more answers."""
    seen, pairs, differ = Counter(), 0.0, 0.0
    for u in units:
        m, c = len(u), Counter(u)
        seen.update(c)
        pairs += m
        differ += (m * m - sum(v * v for v in c.values())) / (m - 1)
    expected = pairs * pairs - sum(v * v for v in seen.values())
    return 1 - differ * (pairs - 1) / expected if expected else float("nan")


def agreement(df: pd.DataFrame, columns: list[str] | None = None) -> pd.DataFrame:
    """Per column: photos answered twice or more, share with one answer throughout, and alpha."""
    rows = []
    for col in columns or [c for c in COLUMNS if c in df.columns]:
        answered = df[df[col].str.strip() != ""]
        units = [u for u in answered.groupby("observation_id")[col].apply(list) if len(u) > 1]
        same = sum(len(set(u)) == 1 for u in units)
        rows.append(
            {
                "column": col,
                "photos": len(units),
                "same": same / len(units) if units else float("nan"),
                "alpha": alpha(units) if units else float("nan"),
            }
        )
    return pd.DataFrame(rows, columns=["column", "photos", "same", "alpha"])


def against_key(df: pd.DataFrame, key: pd.DataFrame) -> pd.DataFrame:
    """Per annotator: key photos answered, share answered eating, share of those with the genus.

    by_observer counts the eating answers on photos whose field the observer added, and
    same_genus_observer is the genus share on those: the other fields are a few curators'
    readings of the same photo."""
    key = key[~key["globi"].str.endswith(" by")]  # a "by" field names the predator, not the prey
    prey = dict(zip(key["obs_id"].str.strip(), key["taxon"].str.split().str[0], strict=True))
    own = set()  # a key written before the column marks no photo as the observer's
    if "by_observer" in key:
        own = set(key.loc[key["by_observer"] == "1", "obs_id"].str.strip())
    df = df[df["observation_id"].isin(prey) & (df["answer"].str.strip() != "")]
    rows = []
    for who, g in df.groupby("annotator"):
        yes = g[g["answer"] == "yes"]
        hits = [
            (i in own, p.split()[:1] == [prey[i]])
            for i, p in zip(yes["observation_id"], yes["prey"], strict=True)
        ]
        mine = [h for o, h in hits if o]
        rows.append(
            {
                "annotator": who,
                "photos": len(g),
                "eating": len(yes) / len(g),
                "same_genus": sum(h for _, h in hits) / len(hits) if hits else float("nan"),
                "by_observer": len(mine),
                "same_genus_observer": sum(mine) / len(mine) if mine else float("nan"),
            }
        )
    cols = ["annotator", "photos", "eating", "same_genus", "by_observer", "same_genus_observer"]
    return pd.DataFrame(rows, columns=cols)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("exports", nargs="+", type=Path, help="one CSV export per annotator")
    ap.add_argument("--key", type=Path, help="foodweb-study-key.csv: score against the fields")
    args = ap.parse_args(argv)
    names = [p.stem for p in args.exports]
    if len(set(names)) < len(names):
        ap.error("two exports share a file name, so their annotators cannot be told apart")
    df = read_exports(args.exports)
    print(agreement(df).to_string(index=False, float_format="%.3f"))
    if args.key:
        key = pd.read_csv(args.key, dtype=str, keep_default_na=False)
        print(against_key(df, key).to_string(index=False, float_format="%.3f"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
