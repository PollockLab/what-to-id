"""scripts/seed_map_pool.py: the export fills in what the fresh pools lack."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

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


def _export_file(tmp_path, **extra):
    cols = {
        "id": [100, 150],
        "observed_on": ["2020-05-01", "2020-05-02"],
        "latitude": [50.0, 51.0],
        "longitude": [-100.0, -101.0],
        "iconic_taxon_name": ["Aves", "Aves"],
        "taxon_id": [1.0, 2.0],
        "scientific_name": ["a", "b"],
        "num_identification_agreements": [1, 0],
        "num_identification_disagreements": [0, 0],
        "common_name": ["A", "B"],
        "coordinates_obscured": [False, False],
        "public_positional_accuracy": [10.0, 10.0],
        "license": ["CC-BY", None],
        "place_admin1_name": ["Ontario"] * 2,
        "quality_grade": ["needs_id"] * 2,
        **extra,
    }
    path = tmp_path / "export.parquet"
    pq.write_table(pa.table(cols), path)
    return path


def test_old_export_has_no_photo_url_and_a_created_at_read_off_the_id(tmp_path):
    rows = seed_map_pool.export_rows(
        _export_file(tmp_path), place="British Columbia", since="2025-01-01"
    )
    assert not {"photo_url", "created_at", "user_id"} & set(rows)
    fresh = FRESH.assign(photo_url="u")
    out = seed_map_pool.seed(rows, [fresh], {}).set_index("id")
    assert out.loc[150, "created_at"] == "2025-01-02T00:00:00Z"
    assert pd.isna(out.loc[150, "photo_url"])


def test_v2_export_photo_url_created_at_and_user_id_are_kept(tmp_path):
    path = _export_file(
        tmp_path,
        image_url=["https://x/100.jpg", None],
        created_at=pa.array([pd.Timestamp("2019-01-02 03:04:05"), None], pa.timestamp("us")),
        user_id=[7, 8],
    )
    rows = seed_map_pool.export_rows(path, place="British Columbia", since="2025-01-01")
    rows = rows.assign(id=[300, 400])
    fresh = FRESH.assign(photo_url="u", user_id=[1, 2])
    out = seed_map_pool.seed(rows, [fresh], {}).set_index("id")
    assert out.loc[300, "user_id"] == 7
    assert out.loc[300, "photo_url"] == "https://x/100.jpg"
    assert out.loc[300, "created_at"] == "2019-01-02T03:04:05Z"
    assert out.loc[400, "created_at"] == "2025-01-03T00:00:00Z"  # null falls back to the id guess
    assert pd.isna(out.loc[400, "photo_url"])


def test_provinces_reach_the_map_plane_with_the_export_counts(tmp_path):
    import gzip

    from what_to_id.map_points import _decode_shard, decode_admin1, decode_points, encode_points

    names = ["Ontario", "Québec", "Ontario", "Nunavut", None, "California", "British Columbia"]
    n = len(names)
    path = _export_file(
        tmp_path,
        id=list(range(101, 101 + n)),
        observed_on=["2020-05-01"] * n,
        latitude=[44.0, 46.0, 45.0, 70.0, 50.0, 36.0, 49.0],
        longitude=[-79.0, -72.0, -76.0, -90.0, -60.0, -120.0, -123.0],
        iconic_taxon_name=["Aves"] * n,
        taxon_id=[1.0] * n,
        scientific_name=["a"] * n,
        num_identification_agreements=[0] * n,
        num_identification_disagreements=[0] * n,
        common_name=["A"] * n,
        coordinates_obscured=[False] * n,
        public_positional_accuracy=[10.0] * n,
        license=["CC-BY"] * n,
        place_admin1_name=names,
        quality_grade=["needs_id"] * n,
    )
    rows = seed_map_pool.export_rows(path, place="British Columbia", since="2025-01-01")
    assert rows["admin1"].isna().sum() == 1  # kept, not dropped
    assert rows["admin1"].value_counts().to_dict() == {"Ontario": 2, "Quebec": 1, "Nunavut": 1}
    # California is dropped from the national pool; put it back to check the plane still labels it
    far = rows.iloc[[0]].assign(id=106, admin1="California", lat=36.0, lon=-120.0)
    rows = pd.concat([rows, far], ignore_index=True)
    cols = {"observed_on": "2025-06-01", "iconic_taxon": "Aves", "taxon_name": "a"}
    bc = FRESH.assign(lat=49.2, lon=-123.1, **cols)
    # a record since 2025 with no province of its own, nearest the Quebec row, and BC's 200 again
    ca = FRESH.assign(id=[200, 900], lat=[49.2, 46.1], lon=[-123.1, -72.1], **cols)
    pool = seed_map_pool.seed(rows, [bc, ca], {}, "British Columbia")
    assert len(pool) == 9  # no record dropped, the one without a province included
    want = {
        "British Columbia": 2,
        "Ontario": 2,
        "Quebec": 2,
        "Nunavut": 1,
        "Outside Canada": 1,
        "Unknown": 1,
    }
    blobs, meta = encode_points(pool)
    assert meta["admin1"] == ["British Columbia", "Nunavut", "Ontario", "Quebec", *list(want)[4:]]
    got = decode_admin1(blobs, meta)
    assert pd.Series(got).value_counts().to_dict() == want
    # the plane is in shard order, which is not id order: each record still has its own province
    ids = [
        i
        for s in meta["shards"]
        for i in _decode_shard(gzip.decompress(blobs[s["file"]]), s["n"])["id"]
    ]
    by_id = dict(zip(ids, got, strict=True))
    assert by_id[900] == "Quebec" and by_id[100] == "British Columbia" and by_id[104] == "Nunavut"
    assert by_id[105] == "Unknown" and by_id[106] == "Outside Canada"
    assert len(decode_points(blobs, meta)) == 9
    # the map opens on the provinces' records: California and the unlabelled one stretch only bbox
    assert meta["view"] == [-123.1, 44.0, -72.0, 70.0]
    assert meta["bbox"] == [-123.1, 36.0, -60.0, 70.0]


def test_the_national_export_keeps_canada_and_unknown_and_drops_outside_canada(tmp_path):
    path = _export_file(tmp_path, place_admin1_name=[None, "California"])
    got = seed_map_pool.export_rows(path, place="British Columbia", since="2025-01-01")
    assert list(got["id"]) == [100]  # Unknown kept, Outside Canada dropped
    path = _export_file(
        tmp_path, place_admin1_name=[None, None], latitude=[12.5, 61.4], longitude=[-69.9, -87.7]
    )
    got = seed_map_pool.export_rows(path, place="British Columbia", since="2025-01-01")
    assert list(got["id"]) == [150]  # no province: Aruba dropped, Hudson Bay kept
    path = _export_file(tmp_path, place_admin1_name=["British Columbia", "Ontario"])
    got = seed_map_pool.export_rows(path, place="British Columbia", since="2025-01-01")
    assert list(got["id"]) == [150]  # the fresh place is still left to the fresh pools


def test_a_record_without_a_province_nearer_a_foreign_one_is_dropped():
    pool = pd.DataFrame(
        {
            "id": [1, 2, 3],
            "lon": [-56.0, -56.2, -57.5],
            "lat": [47.5, 46.8, 47.6],
            "admin1": ["Newfoundland and Labrador", None, None],
        }
    )
    saint_pierre = np.array([[-56.2, 46.78]])
    assert list(seed_map_pool.nearer_canada(pool, saint_pierre)) == [True, False, True]
    assert seed_map_pool.nearer_canada(pool, np.empty((0, 2))).all()


def test_the_opening_view_ignores_one_far_record_in_a_thousand():
    from what_to_id.map_points import encode_points

    n = 2002
    pool = pd.concat([FRESH.iloc[:1]] * n, ignore_index=True).assign(
        id=range(1, n + 1),
        lat=[83.0, 10.0] + [45.0] * (n - 2),
        lon=-80.0,
        admin1=["Ontario", "Outside Canada"] + ["Ontario"] * (n - 2),
        observed_on="2025-06-01",
        iconic_taxon="Aves",
        taxon_name="a",
    )
    _, meta = encode_points(pool)
    assert meta["view"] == [-80.0, 45.0, -80.0, 45.0] and meta["bbox"][3] == 83.0


def test_a_pool_without_provinces_writes_no_plane():
    from what_to_id.map_points import encode_points

    pool = FRESH.assign(lat=49.2, lon=-123.1, observed_on="2025-06-01", iconic_taxon="Aves")
    blobs, meta = encode_points(pool.assign(taxon_name="a"))
    assert "admin1" not in meta and "files" not in meta and "view" not in meta
    assert not [n for n in blobs if "admin1" in n]


def test_records_the_leavers_log_names_are_dropped_unless_back_in_its_pool(tmp_path, capsys):
    pool = pd.DataFrame({"id": [1, 2, 3, 4, 5, 6]})
    log = tmp_path / "resolved.parquet"
    # 1 left as Research Grade, 2 is back in BC's pool, 3 left for a cause unknown, 4 was
    # backfilled, 6 still needs ID
    reason = np.array([1, 1, 4, 5, 3], dtype="uint8")
    pd.DataFrame({"id": [1, 2, 3, 4, 6], "reason": reason}).to_parquet(log)
    got = seed_map_pool.drop_left(pool, log, pd.Series([2]))
    assert list(got["id"]) == [2, 3, 5, 6]
    assert "2 records dropped" in capsys.readouterr().out
    log.write_bytes(b"not parquet")
    for bad in (log, tmp_path / "none.parquet"):
        assert seed_map_pool.drop_left(pool, bad, pd.Series([2])) is pool
        assert "no records dropped" in capsys.readouterr().out


def test_two_leavers_logs_drop_what_either_names_under_the_same_rule(tmp_path):
    export = _export_file(tmp_path)  # adds 150
    place = {"lat": [49.0, 49.1], "lon": [-123.0, -123.1]}
    FRESH.assign(**place).to_parquet(tmp_path / "bc.parquet")
    FRESH.assign(id=[300, 400], **place).to_parquet(tmp_path / "ca.parquet")
    args = ["--export", str(export), "--out", str(tmp_path / "pool.parquet")]
    for name in ("bc", "ca"):
        args += ["--fresh", str(tmp_path / f"{name}.parquet")]
    # BC's log names 300; the national one 150, 100 (back in BC's pool), 200 (cause unknown) and
    # 400 (still needs an ID)
    logs = {"resolved": ([300], [1]), "resolved-ca": ([150, 100, 200, 400], [1, 1, 4, 3])}
    for name, (ids, reason) in logs.items():
        log = pd.DataFrame({"id": ids, "reason": np.array(reason, dtype="uint8")})
        log.to_parquet(tmp_path / f"{name}.parquet")
        args += ["--left", str(tmp_path / f"{name}.parquet")]
    assert seed_map_pool.main(args) == 0
    assert list(pd.read_parquet(tmp_path / "pool.parquet")["id"]) == [100, 200, 400]
