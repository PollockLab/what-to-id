"""pool-levels.bin and pool-levels-looks.bin: identify.parquet packed per pool record."""

import base64
import gzip
import json

import numpy as np
import pandas as pd
import pytest

from what_to_id import (
    map_points,
    page_identify,
    pool_levels,
    pool_listed,
    site_files,
    survey_gap,
    taxonomy,
    tree_page,
)
from what_to_id.identify import IDENTIFY_COLUMNS
from what_to_id.map_points import decode_points, encode_points
from what_to_id.page_map import render_map

from .embeddings_fixture import TREE, pool_frame

N = 300
LOOKS = ["Bombus a", "Bombus b", "Apis c"]


def write_site(tmp_path, old=0):
    ids = np.random.default_rng(4).choice(2**31, N, replace=False) + 1
    frame = pool_frame(ids)
    if old:
        frame.loc[old:, "observed_on"] = frame["observed_on"].str.replace("2026", "2025")
    blobs, meta = encode_points(frame, TREE)
    site = tmp_path / "site"
    site.mkdir()
    for name, blob in blobs.items():
        (site / name).write_bytes(blob)
    (site / "map.html").write_text(render_map(meta, freeze=None))
    return site, decode_points(blobs, meta)


def scored_frame(points):
    """Every third pool record missing, one with a new label, levels cycling over 0 to 5."""
    rng = np.random.default_rng(6)
    df = pd.DataFrame(
        {
            "id": points["id"].to_numpy(np.int64),
            "taxon_id": points["taxon_id"].to_numpy(np.int64),
            "level": np.arange(N) // 3 % 6,
            "score": rng.normal(size=N).astype(np.float32),
            "score2": np.float32(0),
            "looks_like": pd.Series([LOOKS[i % 3] for i in range(N)], dtype="category"),
        }
    )
    df = df.drop(index=range(0, N, 3)).reset_index(drop=True)
    df.loc[1, "taxon_id"] += 1  # labelled differently now: its level no longer applies
    return df[list(IDENTIFY_COLUMNS)].astype({"level": "int8"})


def test_the_pack_round_trips_identify_parquet_in_shard_order(tmp_path):
    site, points = write_site(tmp_path)
    df = scored_frame(points)
    df.to_parquet(tmp_path / "identify.parquet")
    assert (
        pool_levels.main(["--out", str(site), "--parquet", str(tmp_path / "identify.parquet")]) == 0
    )
    level, q = pool_levels.unpack(site_files.path(site, "levels").read_bytes())
    looks = pool_levels.unpack_looks(site_files.path(site, "looks").read_bytes(), level)
    assert len(level) == len(q) == len(looks) == N
    row = df.set_index("id")
    for i, pid in enumerate(points["id"]):
        if pid not in row.index or (row.at[pid, "taxon_id"] != points["taxon_id"][i]):
            assert level[i] == 0 and q[i] == 0 and looks[i] is None  # missing or relabelled
            continue
        want = int(row.at[pid, "level"])
        assert level[i] == want
        assert looks[i] == (row.at[pid, "looks_like"] if want in (2, 3, 5) else None)
    assert (level == 0).sum() >= N // 3 + 1 and set(level) == {0, 1, 2, 3, 4, 5}
    assert site_files.path(site, "why") is None  # no runner_up column, no why file


def test_the_why_file_holds_level_3_runner_ups_per_suggestion_and_their_margin():
    level = np.array([3, 3, 2, 3, 0, 3, 3], np.int8)
    looks = np.array(["B", "B", "A", "B", None, "A", "B"], dtype=object)
    runner = np.array(["C", None, "D", "D", "C", "C", "D"], dtype=object)
    margin = np.array([0.0284, 0.01, 0.2, 2.0, 0.1, np.nan, 0.004])
    blob = pool_levels.pack_why(level, looks, runner, margin)
    shown = pool_levels.unpack_looks(pool_levels.pack_looks(level, looks), level)
    got = pool_levels.unpack_why(blob, shown)
    assert [g and g[0] for g in got] == ["C", None, None, "D", None, "C", "D"]
    assert [g and g[1] for g in got] == pytest.approx([0.03, None, None, 1.27, None, None, 0.005])
    raw = gzip.decompress(blob)
    head = json.loads(raw[4 : 4 + int.from_bytes(raw[:4], "little")])
    assert head["runners"] == [[0], [1, 0]]  # per suggestion A, B; B's commoner D first


def test_the_score_steps_rank_within_a_level_and_weird_shows_the_lowest_first():
    level = np.array([1, 1, 1, 1, 4, 4, 4, 4, 0], np.int8)
    score = np.array([0.1, 0.4, 0.3, 0.2, 0.1, 0.4, 0.3, 0.2, np.nan], np.float32)
    got, q = pool_levels.unpack(pool_levels.pack(level, score))
    assert got.tolist() == level.tolist()
    assert q[:4].tolist() == [0, 12, 8, 4] and q[4:8].tolist() == [12, 0, 4, 8] and q[8] == 0


def test_the_rank_file_orders_level_3_by_score_highest_first_and_leaves_the_rest_0():
    level = np.array([3, 3, 3, 1, 0, 3], np.int8)
    score = np.array([0.2, 0.9, 0.5, 0.7, np.nan, np.nan], np.float32)
    blob = pool_levels.pack_rank(level, score)
    assert len(gzip.decompress(blob)) == 4 * 4  # level 3's four records only
    assert pool_levels.unpack_rank(blob, level).tolist() == [2, 0, 1, 0, 0, 3]
    assert len(gzip.decompress(pool_levels.pack_rank(level[:0], score[:0]))) == 0


def test_the_pct_file_holds_the_percentile_ceiling_of_the_rank_for_level_3_only():
    def pct(level, score):
        return np.frombuffer(gzip.decompress(pool_levels.pack_pct(level, score)), np.uint8).tolist()

    level = np.full(100, 3, np.int8)
    got = pct(level, np.arange(100, 0, -1, dtype=np.float32))  # record i has rank i
    assert got[4] == 5 and got[5] == 6 and got[0] == 1 and got[99] == 100
    assert pct(np.array([3, 1], np.int8), np.array([0.5, 0.9], np.float32)) == [100]  # m = 1
    assert pct(np.array([1, 4], np.int8), np.array([0.5, 0.9], np.float32)) == []  # no level 3
    level = np.array([3, 3, 3, 1, 0, 3], np.int8)
    score = np.array([0.2, 0.9, 0.5, 0.7, np.nan, np.nan], np.float32)
    r = pool_levels.unpack_rank(pool_levels.pack_rank(level, score), level)[level == 3]
    want = [-(-100 * (x + 1) // 4) for x in r]  # ceil(100 (r + 1) / m)
    assert pct(level, score) == want


def test_the_rank_and_looks_files_hold_only_their_records_at_the_edges():
    for level in (
        np.array([1, 4, 0], np.int8),
        np.full(300, 3, np.int8),
    ):  # no level 3, all level 3
        score = np.random.default_rng(1).normal(size=len(level)).astype(np.float32)
        got = pool_levels.unpack_rank(pool_levels.pack_rank(level, score), level)
        assert got.tolist() == np.where(level == 3, pool_levels.ranks(level, score), 0).tolist()
        looks = np.array([f"S{i % 7}" for i in range(len(level))], dtype=object)
        want = [f"S{i % 7}" if lv == 3 else None for i, lv in enumerate(level)]
        assert pool_levels.unpack_looks(pool_levels.pack_looks(level, looks), level) == want


def test_a_build_without_a_table_says_so(tmp_path):
    site, _ = write_site(tmp_path)
    with pytest.raises(ValueError, match="--data-url or --parquet"):
        pool_levels.build(site)


def test_packing_nothing_and_a_record_without_levels():
    level, q = pool_levels.unpack(pool_levels.pack(np.zeros(0, np.int8), np.zeros(0, np.float32)))
    assert len(level) == len(q) == 0
    blob = pool_levels.pack_looks(np.zeros(3, np.int8), np.full(3, "x", dtype=object))
    assert pool_levels.unpack_looks(blob, np.zeros(3, np.int8)) == [None] * 3


def test_three_million_records_fit_the_levels_budget():
    n = 3_100_000
    rng = np.random.default_rng(0)
    level = rng.choice([0, 1, 2, 3, 4], n, p=[0.3, 0.25, 0.1, 0.3, 0.05]).astype(np.int8)
    blob = pool_levels.pack(level, rng.normal(size=n).astype(np.float32))
    print(f"pool-levels.bin {len(blob) / 1e6:.2f} MB gzipped for {n} records")
    assert len(blob) <= 3_000_000
    assert len(gzip.decompress(blob)) == n
    # the look-alike names of levels 2 and 3, 8000 of them in a long tail: apart, as measured
    looks = np.array([f"S{k}" for k in range(8000)], dtype=object)
    weight = 1 / np.arange(1, 8001)
    lk = pool_levels.pack_looks(level, looks[rng.choice(8000, n, p=weight / weight.sum())])
    print(f"pool-levels-looks.bin {len(lk) / 1e6:.2f} MB gzipped")


def km_text(k):
    """The page's rounding (levels_app.js kmText): coarser farther out, half up as Math.round."""
    s = 100 if k >= 1000 else 50 if k >= 500 else 10
    return int(np.floor(k / s + 0.5) * s)


def test_the_km_byte_keeps_inside_near_far_and_the_rounding_the_page_shows():
    km = np.arange(0, 15_900, dtype=np.float64)
    back = pool_levels.okm_km(pool_levels.okm_code(km))
    assert (back[:50] == km[:50]).all()  # 0 inside, 1..49 just outside, as is
    assert ((back >= 50) == (km >= 50)).all()
    assert [km_text(b) for b in back[50:]] == [km_text(k) for k in km[50:]]
    code = pool_levels.okm_code(np.array([np.nan, 0, 49, 50, 499, 999, 1e6]))
    assert code.tolist() == [255, 0, 49, 50, 95, 105, 254]
    assert np.isnan(pool_levels.okm_km(code[:1])).all()


def range_tables():
    """Two square cells; Bombus a in cell 0, Apis c in both, Cus off the grid."""
    ranges = pd.DataFrame({"name": ["Bombus a", "Apis c", "Cus"], "cells": [[0], [0, 1], []]})
    grid = pd.DataFrame(
        {
            "lat": [np.float32([48, 48, 49.5, 49.5])] * 2,
            "lon": [np.float32([x, x + 1, x + 1, x]) for x in (-124, -123)],
        }
    )
    return ranges, grid


def test_the_range_file_round_trips_and_empty_and_unknown_stay_so():
    ranges, grid = range_tables()
    km = np.array([0, 12, 300, np.nan])
    note = np.array([None, "Range: fits the look-alike, not the label", None, None], dtype=object)
    head, back, notes = pool_levels.unpack_range(pool_levels.pack_range(km, note, ranges, grid), 4)
    assert back[:3].tolist() == [0, 12, 300] and np.isnan(back[3])
    assert notes == [None, note[1], None, None] and head["notes"] == [note[1]]
    assert head["names"] == ["Bombus a", "Apis c", "Cus"]
    assert head["grid"][1] == [-123000, 48000, -122000, 48000, -122000, 49500, -123000, 49500]
    bits = [base64.b64decode(r) for r in head["rng"]]
    assert bits == [b"\x01", b"\x03", b""]  # off the grid: known, with no cells
    head, back, notes = pool_levels.unpack_range(
        pool_levels.pack_range(np.zeros(0), np.zeros(0, object), ranges[:0], grid[:0]), 0
    )
    assert head == {"grid": [], "names": [], "rng": [], "notes": []} and len(back) == 0
    bad = ranges.assign(cells=[[0], [2], []])
    with pytest.raises(ValueError, match="outside the 2-cell grid"):
        pool_levels.pack_range(km, note, bad, grid)


def write_ranges(d, points):
    """level_ranges output for the site's records: km by position, a note on every fifth."""
    d.mkdir()
    ranges, grid = range_tables()
    ranges.to_parquet(d / "level-ranges.parquet")
    grid.to_parquet(d / "level-range-cells.parquet")
    n = len(points)
    pd.DataFrame(
        {
            "id": points["id"].to_numpy(np.int64),
            "range_note": [pool_levels_note(i) for i in range(n)],
            "lat": np.float32(49),
            "lon": np.float32(-123),
            "out_km": pd.array([None if i % 7 == 0 else i * 10 for i in range(n)], dtype="Int32"),
        }
    ).to_parquet(d / "range-notes.parquet")


def pool_levels_note(i):
    return "Range: outside both ranges" if i % 5 == 0 else None


def test_the_build_lines_the_ranges_up_with_the_site_and_skips_them_when_absent(tmp_path, capsys):
    site, points = write_site(tmp_path)
    df = scored_frame(points)
    df.to_parquet(tmp_path / "identify.parquet")
    args = ["--out", str(site), "--parquet", str(tmp_path / "identify.parquet")]
    assert pool_levels.main(args) == 0
    assert site_files.path(site, "range") is None
    assert "range" not in flags(site)
    assert "no pool-levels-range.bin, so no range maps: no --ranges" in capsys.readouterr().err
    assert pool_levels.main([*args, "--ranges", str(tmp_path / "nowhere")]) == 0
    assert "could not read the range tables" in capsys.readouterr().err
    write_ranges(tmp_path / "ranges", points)
    assert pool_levels.main([*args, "--ranges", str(tmp_path / "ranges")]) == 0
    assert "pool-levels-range." in capsys.readouterr().out
    assert flags(site).count("range") == 1
    assert pool_levels.main([*args, "--ranges", str(tmp_path / "ranges")]) == 0
    assert flags(site).count("range") == 1  # a rebuild names it once
    head, km, notes = pool_levels.unpack_range(site_files.path(site, "range").read_bytes(), N)
    row = df.set_index("id")
    for i, pid in enumerate(points["id"]):
        if pid not in row.index or row.at[pid, "taxon_id"] != points["taxon_id"][i]:
            assert np.isnan(km[i]) and notes[i] is None  # missing or relabelled
            continue
        assert np.isnan(km[i]) if i % 7 == 0 else km[i] == km_text(i * 10)
        assert notes[i] == pool_levels_note(i)
    assert head["notes"] == ["Range: outside both ranges"]
    m = int((pool_levels.unpack(site_files.path(site, "levels").read_bytes())[0] == 3).sum())
    assert len(gzip.decompress(site_files.path(site, "fit").read_bytes())) == (m + 7) // 8
    assert pool_levels.main(args) == 0  # a later build without ranges drops the stale file
    assert site_files.path(site, "range") is None and site_files.path(site, "fit") is None
    assert "range" not in flags(site)


def flags(site):
    return flags_meta(site)["flags"]


def flags_meta(site):
    return site_files.read_meta((site / site_files.MAP_NAME).read_text())


def test_the_fit_file_holds_one_bit_per_level_3_record_for_its_suggestions_range():
    ranges, grid = range_tables()  # cells 0 (lon -124..-123) and 1 (-123..-122), lat 48..49.5
    ranges = pd.concat([ranges, pd.DataFrame({"name": ["Bombus a"], "cells": [[1]]})])  # last wins
    level = np.array([3, 3, 3, 3, 3, 3, 3, 3, 3, 1], np.int8)
    names = [
        "Apis c",
        "Apis c",
        "Bombus a",
        "Cus",
        "Zed",
        None,
        "Apis c",
        "Apis c",
        "Apis c",
        "Apis c",
    ]
    looks = np.array(names, dtype=object)
    lon = np.float32([-123.5, -122.5, -122.5, -123.5, -123.5, -123.5, -121, -123.5, -123.0, -123.5])
    lat = np.float32([49, 49, 49, 49, 49, 49, 49, 47, 48.5, 49])
    got = pool_levels.pack_fit(level, looks, lon, lat, ranges, grid)
    bits = np.unpackbits(np.frombuffer(gzip.decompress(got), np.uint8), bitorder="little")
    # in cell 0 or 1 (Apis c holds both), Bombus a only 1, no cells (Cus), no range (Zed), no
    # suggestion, off the grid east and south, on the shared edge (the first cell takes it)
    assert len(gzip.decompress(got)) == 2 and bits.tolist() == [1, 1, 1, 0, 0, 0, 0, 0, 1] + [0] * 7
    assert (
        gzip.decompress(pool_levels.pack_fit(level[:0], looks[:0], lon[:0], lat[:0], ranges, grid))
        == b""
    )


def test_the_grid_cell_is_the_first_whose_ring_holds_the_point():
    tri = [0, 0, 4000, 0, 0, 4000]
    sq = [0, 0, 4000, 0, 4000, 4000, 0, 4000]
    cells = pool_levels.grid_cells(
        np.array([1000, 3000, -1, 1000.0]), np.array([1000, 3000, 1, 1000.0]), [tri, sq]
    )
    assert cells.tolist() == [0, 1, -1, 0]


def test_the_manifest_names_the_range_tables_or_the_levels_go_out_alone(tmp_path, monkeypatch):
    site, points = write_site(tmp_path)
    src = tmp_path / "atlas"
    write_ranges(src, points)
    scored_frame(points).to_parquet(src / "identify.parquet")
    entry = {"name": "identify.parquet", **{k: v for k, v in pool_levels.RANGE_FILES.items()}}
    manifest = {"identify": entry}
    monkeypatch.setattr(
        pool_levels,
        "_fetch",
        lambda url, path: path.write_bytes(
            json.dumps(manifest).encode()
            if url.endswith("manifest.json")
            else (src / url.rsplit("/", 1)[1]).read_bytes()
        ),
    )
    pool_levels.build(site, data_url="https://x/")
    assert pool_levels.unpack_range(site_files.path(site, "range").read_bytes(), N)[0]["names"]
    del entry["range_cells"]
    pool_levels.build(site, data_url="https://x/")
    assert site_files.path(site, "range") is None
    assert site_files.path(site, "levels")
    assert json.loads((site / pool_levels.DATES_NAME).read_text()) == {
        "photos": None,
        "scored": None,
        "updated": None,
    }
    entry.update(built_at="2026-10-27T05:11:17Z", emb="/scratch/bulk-2026-10-15/completed/E.npy")
    pool_levels.build(site, data_url="https://x/")
    dates = json.loads((site / pool_levels.DATES_NAME).read_text())
    assert dates == {"photos": "2026-10-15", "scored": "2026-10-27", "updated": None}
    page_identify.build(site)
    about = (site / page_identify.PAGE_NAME).read_text()
    assert "Photos downloaded on 15 October 2026, scored on 27 October 2026." in about
    assert "not in the 15 October 2026 photo download" in about
    pool_levels.build(site, parquet=src / "identify.parquet")  # a local table has no dates
    assert not (site / pool_levels.DATES_NAME).exists()


def test_the_scoring_dates_fall_back_to_the_model_source_and_skip_what_is_not_a_date():
    model = {"model": {"source": "bulk-2026-10-15/completed"}}
    assert pool_levels.scoring_dates(model) == {
        "photos": "2026-10-15",
        "scored": None,
        "updated": None,
    }
    bad = {"identify": {"built_at": "soon", "emb": "E.npy"}}
    assert pool_levels.scoring_dates(bad) == {"photos": None, "scored": None, "updated": None}
    daily = {"identify": {"built_at": "2026-11-12T22:31:58Z", "delta_at": "2026-11-15T23:51:28Z"}}
    assert pool_levels.scoring_dates(daily)["updated"] == "2026-11-15"
    daily_dates = pool_levels.scoring_dates(daily)
    daily_about = page_identify.render(dates={**daily_dates, "updated": "2026-11-15"})
    assert "has no score yet" in daily_about and "photo download (most" not in daily_about
    html = page_identify.render(dates=None).replace(
        page_identify.fill_region((page_identify.ASSETS / "identify_fr.js").read_text(), True), ""
    )
    assert "Photos downloaded" not in html and "last photo download" in html
    assert "__" not in html.split("<details", 1)[1].split("</details>", 1)[0]


def test_canada_says_an_unscored_record_is_not_scored_yet_or_is_new(monkeypatch):
    monkeypatch.setattr(page_identify, "PLACE_ID", 6712)
    html = page_identify.render(dates={"photos": None, "scored": "2026-12-23", "updated": None})
    about = html.replace(
        page_identify.fill_region((page_identify.ASSETS / "identify_fr.js").read_text(), False), ""
    )
    assert "its photo has not been scored, or it is new" in about
    assert "photo download (most" not in about


def test_the_might_be_wrong_levels_show_their_lowest_score_first_and_the_others_their_highest():
    level = np.array([2, 2, 4, 4, 5, 5, 1, 1], np.uint8)
    score = np.array([-0.001, -0.019, 0.1, 0.3, -0.03, -0.2, 0.3, 0.1])
    q = pool_levels.quantize(level, score)
    # close calls: the lowest margin first (levels_outcome.json, close_calls_lowest_margin_first)
    assert q[1] > q[0]
    assert q[2] > q[3] and q[5] > q[4]  # odd shots and might be mislabelled: lowest first
    assert q[6] > q[7]  # clear matches: highest own first


def test_french_names_ship_only_where_they_differ_and_only_with_a_cache(tmp_path):
    rows = [
        ["Apis a", "Honey Bee", 11],
        ["Apis b", "Bumble", 12],
        ["Apis c", "", 13],
        ["Apis d", "x", 14],
    ]
    fr = {11: "Abeille domestique", 12: "bumble", 13: "Abeille c", 14: ""}
    assert taxonomy.fr_names(rows, fr) == {"11": "Abeille domestique", "13": "Abeille c"}
    assert taxonomy.fr_names(rows, {}) == {}
    site, points = write_site(tmp_path)
    scored_frame(points).to_parquet(tmp_path / "identify.parquet")
    args = ["--out", str(site), "--parquet", str(tmp_path / "identify.parquet")]
    assert pool_levels.main(args) == 0
    assert site_files.path(site, "taxa_fr") is None  # no cache: the page stays English
    first = json.loads(gzip.decompress(site_files.path(site, "first").read_bytes()))
    assert "fr" not in first
    ids = [t[2] for t in first["taxa"]]
    pool_taxa = json.loads(gzip.decompress((site / flags_meta(site)["taxa"]).read_bytes()))
    taxa_fr = {t[2]: f"fr {t[0]}" for t in pool_taxa}
    taxa_fr[ids[0]] = pool_taxa[[t[2] for t in pool_taxa].index(ids[0])][1]  # same as the English
    cache = tmp_path / "taxonomy-fr.json"
    taxonomy.save_fr(taxa_fr, cache)
    assert pool_levels.main([*args, "--fr", str(cache)]) == 0
    got = json.loads(gzip.decompress(site_files.path(site, "taxa_fr").read_bytes()))
    assert str(ids[0]) not in got and got[str(ids[1])] == taxa_fr[ids[1]]  # not where it matches
    first = json.loads(gzip.decompress(site_files.path(site, "first").read_bytes()))
    assert set(first["fr"]) <= set(got) and first["fr"][str(ids[1])] == taxa_fr[ids[1]]
    assert pool_levels.main(args) == 0  # a later build without the cache drops the stale file
    assert site_files.path(site, "taxa_fr") is None


def test_the_varied_file_round_trips_and_is_skipped_without_the_column(tmp_path):
    varied = np.array([0, 4999, -1, 3, 70000])
    raw = gzip.decompress(pool_levels.pack_varied(varied))
    got = (
        np.frombuffer(raw[: len(varied)], np.uint8)
        | np.frombuffer(raw[len(varied) :], np.uint8).astype(np.uint16) << 8
    )
    assert got.tolist() == [0, 4999, 65535, 3, 65535]
    assert len(gzip.decompress(pool_levels.pack_varied(np.zeros(0, np.int32)))) == 0
    site, points = write_site(tmp_path)
    df = scored_frame(points)
    df.to_parquet(tmp_path / "identify.parquet")
    assert (
        pool_levels.main(["--out", str(site), "--parquet", str(tmp_path / "identify.parquet")]) == 0
    )
    assert site_files.path(site, "varied") is None
    df.assign(varied=np.arange(len(df), dtype=np.int32)).to_parquet(tmp_path / "identify.parquet")
    assert (
        pool_levels.main(["--out", str(site), "--parquet", str(tmp_path / "identify.parquet")]) == 0
    )
    raw = gzip.decompress(site_files.path(site, "varied").read_bytes())
    lo, hi = np.frombuffer(raw[:N], np.uint8), np.frombuffer(raw[N:], np.uint8)
    got = lo.astype(np.int64) | hi.astype(np.int64) << 8
    row = df.reset_index(drop=True).set_index("id")
    want = [
        int(np.flatnonzero(df["id"] == pid)[0])
        if pid in row.index and row.at[pid, "taxon_id"] == t
        else 65535
        for pid, t in zip(points["id"], points["taxon_id"], strict=True)
    ]
    assert got.tolist() == want


def test_the_rare_file_is_one_byte_a_record_and_skipped_without_the_column(tmp_path):
    assert gzip.decompress(pool_levels.pack_rare(np.array([0, 254, 255]))) == bytes([0, 254, 255])
    site, points = write_site(tmp_path)
    df = scored_frame(points)
    df.to_parquet(tmp_path / "identify.parquet")
    args = ["--out", str(site), "--parquet", str(tmp_path / "identify.parquet")]
    assert pool_levels.main(args) == 0
    assert site_files.path(site, "rare") is None
    df.assign(rare=np.uint8(7)).to_parquet(tmp_path / "identify.parquet")
    assert pool_levels.main(args) == 0
    raw = gzip.decompress(site_files.path(site, "rare").read_bytes())
    assert len(raw) == N and set(raw) <= {7, 255}


def test_the_listed_file_holds_the_levelled_rows_and_every_records_counts(tmp_path, monkeypatch):
    monkeypatch.setattr(map_points, "SHARD_MAX", 70)
    site, points = write_site(tmp_path, old=100)
    meta = tree_page.map_meta(site, keys=("shards",))
    assert len(meta["shards"]) > 2
    level = np.arange(N) % 4
    days = np.where(np.arange(N) % 7 == 0, survey_gap.NO_DAYS, np.arange(N) * 3)
    info = {"lit": 32.5, "layer": {"Aves": "Aves"}}
    files = pool_listed.pack_listed(site, meta, level, (days, info))
    raw, places = (gzip.decompress(b) for b in files)
    size = int.from_bytes(raw[:4], "little")
    head = json.loads(raw[4 : 4 + size])
    m = head["n"]
    cut = 4 + size + 4 * m  # a shard's columns once the places are back between the ids and dates
    gap = 4 + size + (map_points.BYTES_PER_RECORD - 4) * m
    rows = map_points._decode_shard(raw[4 + size : cut] + places + raw[cut:gap], m, 2)
    end = gap + m
    want = np.where(days == survey_gap.NO_DAYS, 255, np.minimum(days, 33))[level > 0]
    assert head["gap"] == info | {"cap": 33} and list(raw[gap:end]) == want.tolist()
    shards = [gzip.decompress((site / s["file"]).read_bytes()) for s in meta["shards"]]
    pool = [
        map_points._decode_shard(b, s["n"], 2) for b, s in zip(shards, meta["shards"], strict=True)
    ]
    for name in rows:
        assert rows[name].tolist() == np.concatenate([d[name] for d in pool])[level > 0].tolist()
    assert sum(head["groups"]) == N
    planes = np.frombuffer(raw[end:], np.uint8).reshape(4, head["taxa"])
    counts = (planes.astype(np.int64) << (8 * np.arange(4))[:, None]).sum(0)
    assert sorted(counts[counts > 0]) == sorted(points["taxon_id"].value_counts())
    plain = gzip.decompress(pool_listed.pack_listed(site, meta, level)[0])
    assert len(raw) - len(plain) == m + size - int.from_bytes(plain[:4], "little")
    with pytest.raises(ValueError, match="do not fit a byte"):
        pool_listed.pack_listed(site, meta, level, (days, info | {"lit": 255}))
    assert pool_listed.pack_listed(site, meta, np.zeros(N)) == (None, None)
    with pytest.raises(ValueError, match="the shards hold"):
        pool_listed.pack_listed(site, meta, level[:-1])
