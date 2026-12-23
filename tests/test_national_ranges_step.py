"""map.yml's national range step: the range tables rebuilt on the refreshed levels."""

import json
import shutil

import pandas as pd
import pytest

from .test_identify_delta import national_job

LEVELS, RANGES = "Score the new national photos for Identify", "Rebuild the national range tables"
KEYS = {"range_notes": "range-notes", "ranges": "level-ranges", "range_cells": "level-range-cells"}


@pytest.mark.skipif(not shutil.which("jq"), reason="the step reads the manifest with jq")
def test_the_national_range_step_gives_a_newly_scored_record_its_range(tmp_path):
    """The step as written, after the refresh step, against a folder per release: skipped without
    the cells table, then the three tables under new names, the manifest naming them and the two
    newest of each kept; tables that shrank stay unpublished."""
    h3 = pytest.importorskip("h3")
    job, ca, work, _, step = national_job(tmp_path)
    names = [s.get("name") for s in job["steps"]]
    at = names.index(RANGES)
    assert names.index(LEVELS) < at < names.index("Add the national Identify page")
    assert job["steps"][at]["continue-on-error"] is True
    # record 101 becomes a Close call between 'G a' (taxon 4) and 'G b' (taxon 5)
    live = pd.read_parquet(ca / "identify.parquet")
    live.loc[live["id"] == 101, ["level", "looks_like"]] = [2, "G b"]
    live.to_parquet(ca / "identify.parquet", index=False)
    pool = work / "state-ca/pool.parquet"
    pd.read_parquet(pool).assign(lat=49.25, lon=-123.1).to_parquet(pool)
    here, away = h3.latlng_to_cell(49.25, -123.1, 4), h3.latlng_to_cell(45.5, -73.6, 4)
    pd.DataFrame({"id": [101], "range_note": ["a note"]}).to_parquet(ca / "range-notes.parquet")
    pd.DataFrame({"name": ["G a", "G b"]}).to_parquet(ca / "level-ranges.parquet")
    pd.DataFrame({"lat": [0.0]}).to_parquet(ca / "level-range-cells.parquet")
    manifest = json.loads((ca / "manifest.json").read_text())
    manifest["identify"] |= {k: f"{v}.parquet" for k, v in KEYS.items()}
    (ca / "manifest.json").write_text(json.dumps(manifest))
    assert step(LEVELS).returncode == 0
    before = (ca / "manifest.json").read_text()

    done = step(RANGES)  # no cells table on the release
    assert done.returncode == 0 and b"::warning::no orm-ca-cells.parquet" in done.stdout
    assert (ca / "manifest.json").read_text() == before

    for old in ("level-ranges-20260101-000000.parquet", "level-ranges-20260102-000000.parquet"):
        (ca / old).write_text("an earlier table")
    cells = pd.DataFrame({"taxon_id": [4, 5], "cells": [[here], [away]]})
    cells.to_parquet(ca / "orm-ca-cells.parquet")
    done = step(RANGES)
    assert done.returncode == 0, done.stderr.decode()
    entry = json.loads((ca / "manifest.json").read_text())["identify"]
    assert entry["name"] == json.loads(before)["identify"]["name"]
    for k, v in KEYS.items():
        first = [f"{v}-20260102-000000.parquet"] if k == "ranges" else [f"{v}.parquet"]
        assert sorted(p.name for p in ca.glob(f"{v}*.parquet")) == sorted([entry[k], *first])
    notes = pd.read_parquet(ca / entry["range_notes"]).set_index("id")
    assert sorted(notes.index) == sorted(pd.read_parquet(ca / entry["name"])["id"])
    assert notes.loc[5000, "out_km"] == 0  # scored by the refresh step, inside its taxon's range
    assert notes["range_note"].dropna().to_dict() == {
        101: "Range: fits the label, not the look-alike"
    }
    before = (ca / "manifest.json").read_text()

    cells.assign(cells=[[away], [away]]).to_parquet(ca / "orm-ca-cells.parquet")
    done = step(RANGES)
    assert (
        done.returncode != 0 and b"not published: notes, ranges and cells [1, 2, 0]" in done.stderr
    )
    assert (ca / "manifest.json").read_text() == before
    assert len(list(ca.glob("range-notes*.parquet"))) == 2
