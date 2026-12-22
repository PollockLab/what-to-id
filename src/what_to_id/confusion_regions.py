"""The confused pairs tables of a pool with provinces: the national tables and each province's."""

from __future__ import annotations

import pandas as pd

from what_to_id.confusion import fir_records, fir_table


def regional_tables(scores: pd.DataFrame, built_at: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(pairs, records) from `fir_scores`, split by province when the scores carry `admin1`.

    Split, the pairs table gains `admin1`: null on the national rows, a province on the rows that
    `fir_table` gives for that province's scores alone. The records are the national worst per
    pair and each province's worst per province pair, one row per record, each with its province.
    """
    pairs = fir_table(scores, built_at)
    records = fir_records(scores, pairs)
    if "admin1" not in scores:
        return pairs, records
    parts, recs = [pairs.assign(admin1=None)], [records]
    for name, s in scores.groupby("admin1"):
        p = fir_table(s, built_at)
        parts.append(p.assign(admin1=name))
        recs.append(fir_records(s, p))
    records = pd.concat(recs, ignore_index=True).drop_duplicates("id")
    records = records.sort_values(["taxon_id", "margin", "id"]).reset_index(drop=True)
    return pd.concat(parts, ignore_index=True), records
