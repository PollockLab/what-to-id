"""scripts/seed_map_pool.py: the export fills in what the fresh pools lack."""

import importlib.util
from pathlib import Path

import pandas as pd

_spec = importlib.util.spec_from_file_location(
    "seed_map_pool", Path(__file__).parents[1] / "scripts" / "seed_map_pool.py"
)
seed_map_pool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(seed_map_pool)

FRESH = pd.DataFrame(
    {
        "id": [100, 200],
        "created_at": ["2025-01-01T00:00:00Z", "2025-01-03T00:00:00Z"],
        "taxon_id": [1, 1],
        "ident_count": [0, 1],
        "rank": ["species", "species"],
    }
)


def test_created_at_is_read_between_the_fresh_records():
    got = seed_map_pool.created_from_ids(pd.Series([50, 150, 300]).to_numpy(), FRESH)
    assert list(got) == ["2025-01-01T00:00:00Z", "2025-01-02T00:00:00Z", "2025-01-03T00:00:00Z"]


def test_seed_keeps_fresh_rows_and_adds_each_export_row_once():
    export = pd.DataFrame(
        {"id": [100, 150], "taxon_id": [1, 2], "ident_count": [9, 3], "rank": ["x", "y"]}
    )
    out = seed_map_pool.seed(export, [FRESH], {"2": [None, None, None, "species"]})
    assert list(out["id"]) == [100, 150, 200]
    assert out.set_index("id").loc[100, "ident_count"] == 0
    assert out.set_index("id").loc[150, "rank"] == "species"
