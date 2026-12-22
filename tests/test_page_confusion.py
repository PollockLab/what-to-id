"""The confused-pairs page: the data file round-trips the pairs and records, the pairs-only build,
the taxa list, and a manifest without the key."""

import gzip
import json

import numpy as np
import pandas as pd
import pytest

from what_to_id import page_confusion

OPEN = "https://inaturalist-open-data.s3.amazonaws.com/photos/"
STATIC = "https://static.inaturalist.org/photos/"


def pairs_frame():
    cols = "taxon_id taxon_name looks_like_taxon_id looks_like_name n_photos n_species_photos share"
    return pd.DataFrame(
        [
            (1, "Aus bus", 2, "Cus dus", 3, 10, 0.3),
            (7, "Eus fus", 2, "Cus dus", 9, 12, 0.75),
            (1, "Aus bus", None, "Gus hus", 5, 10, 0.5),
        ],
        columns=cols.split(),
    ).astype({"looks_like_taxon_id": "Int64"})


def records_frame():
    rows = [
        (101, 1, "Aus bus", "Plantae", 2, "Cus dus", -0.02, f"{OPEN}11/medium.jpg"),
        (102, 1, "Aus bus", "Plantae", None, "Gus hus", -0.30, f"{STATIC}12/medium.jpeg?1545"),
        (103, 1, "Aus bus", "Plantae", 2, "Cus dus", -0.10, f"{OPEN}13/medium.png"),
        (104, 1, "Aus bus", "Plantae", None, "Gus hus", -0.05, "https://example.org/x.jpg"),
        (201, 7, "Eus fus", "Fungi", 2, "Cus dus", -0.20, f"{OPEN}21/medium.jpg"),
        (202, 7, "Eus fus", "Fungi", 2, "Cus dus", -0.01, f"{STATIC}22/medium.jpg"),
    ]
    return pd.DataFrame(rows, columns=list(page_confusion.RECORD_COLUMNS)).astype(
        {"looks_like_taxon_id": "Int64"}
    )


def national_frames():
    """Canada tables: national pairs (admin1 null), a BC and an Ontario pair, records by region."""
    bc, on = "British Columbia", "Ontario"
    pairs = pairs_frame().drop(index=2).assign(admin1=None)
    extra = pd.DataFrame(
        [
            (1, "Aus bus", None, "Gus hus", 2, 4, 0.5, bc),
            (7, "Eus fus", 2, "Cus dus", 5, 6, 0.8, on),
        ],
        columns=pairs.columns,
    )
    pairs = pd.concat([pairs, extra], ignore_index=True).astype({"looks_like_taxon_id": "Int64"})
    records = records_frame().assign(admin1=[bc, bc, on, bc, on, "Quebec"])
    return pairs, records


def decode(blob):
    """The header and record columns of confusion-data.bin, as the page reads them."""
    raw = gzip.decompress(blob)
    h = int.from_bytes(raw[:4], "little")
    head = json.loads(raw[4 : 4 + h])
    n, o, cols = head["n"], (4 + h + 3) // 4 * 4, {}
    for name, dt in [("id", "<u4"), ("photo", "<u4"), ("taxon", "<u2"), ("looks", "<u2")] + [
        ("score", "u1"),
        ("meta", "u1"),
    ]:
        cols[name] = np.frombuffer(raw, dt, n, o)
        o += n * np.dtype(dt).itemsize
    if "regions" in head:
        cols["reg"] = np.frombuffer(raw, "u1", n, o)
        o += n
    assert o == len(raw)
    return head, cols


def photo_url(head, cols, i):
    m, e = int(cols["meta"][i]), len(head["exts"])
    if m == page_confusion.NO_PHOTO:
        return None
    return f"{head['hosts'][m // e]}{cols['photo'][i]}/medium.{head['exts'][m % e]}"


def write(tmp_path, records=True):
    pq, rq = tmp_path / "c.parquet", tmp_path / "r.parquet"
    pairs_frame().to_parquet(pq)
    args = ["--out", str(tmp_path / "site"), "--parquet", str(pq)]
    if records:
        records_frame().to_parquet(rq)
        args += ["--records-parquet", str(rq)]
    assert page_confusion.main(args) == 0
    return tmp_path / "site"


def test_full_build_round_trips_pairs_and_records(tmp_path):
    out = write(tmp_path)
    head, cols = decode((out / "confusion-data.bin").read_bytes())
    taxa = head["taxa"]
    named = [(taxa[t][1], taxa[lk][1], n, s) for t, lk, n, s in head["pairs"]]
    assert named == [
        ("Eus fus", "Cus dus", 9, 12),
        ("Aus bus", "Gus hus", 5, 10),
        ("Aus bus", "Cus dus", 3, 10),
    ]
    by_name = {x[1]: x for x in taxa}
    assert by_name["Gus hus"][0] is None and by_name["Cus dus"][0] == 2
    groups = [g for g, _ in head["groups"]]
    assert sorted(head["groups"]) == [["Fungi", 2], ["Plantae", 4]]
    assert groups[by_name["Eus fus"][2]] == "Fungi" and by_name["Cus dus"][2] is None

    assert cols["id"].tolist() == [102, 103, 104, 101, 201, 202]  # by species, worst first
    assert [taxa[t][1] for t in cols["taxon"]] == ["Aus bus"] * 4 + ["Eus fus"] * 2
    assert [taxa[t][1] for t in cols["looks"]][:2] == ["Gus hus", "Cus dus"]
    assert cols["score"][0] == 0 and cols["score"][-1] == 255
    assert np.all(np.diff(cols["score"][:4].astype(int)) > 0)
    lo, hi = head["score"]
    assert (lo, hi) == (-0.30, -0.01)
    assert [photo_url(head, cols, i) for i in range(6)] == [
        f"{STATIC}12/medium.jpeg",
        f"{OPEN}13/medium.png",
        None,
        f"{OPEN}11/medium.jpg",
        f"{OPEN}21/medium.jpg",
        f"{STATIC}22/medium.jpg",
    ]
    html = (out / "confusion.html").read_text()
    assert ">Confused pairs<" in html and "norecords" not in html
    assert "confusion-data.bin?v=" in html and "var IdentifyLinks" in html
    assert not [k for k in ("__CONFIG__", "__SITE_NAV__", "__CONFUSION_APP__") if k in html]
    assert json.loads((out / "confusion-taxa.json").read_text()) == [1, 7]


def test_identify_links_take_the_builds_place(monkeypatch):
    assert "&place_id=7085&quality_grade=needs_id" in page_confusion.render("d.bin")
    monkeypatch.setattr(page_confusion, "PLACE_ID", 6712)
    html = page_confusion.render("d.bin")
    assert "&place_id=6712&quality_grade=needs_id" in html and "7085" not in html
    assert "__PLACE__" not in html


def test_national_page_says_canada_and_sends_bcs_pages_to_bc(monkeypatch):
    monkeypatch.setenv("ROOT_IS_CANADA", "true")
    bc = page_confusion.render("d.bin")
    assert "· BC</span>" in bc and "(BC)" not in bc and '"bc/' not in bc
    assert 'id="since"' not in bc
    monkeypatch.setattr(page_confusion, "PLACE_ID", 6712)
    monkeypatch.setenv("NATIONAL_CONFUSION", "true")  # as map.yml's step that builds it
    html = page_confusion.render("d.bin")
    assert "· Canada</span>" in html and "· BC</span>" not in html
    assert 'href="bc/predation.html"' in html and ">Predation (BC)</a>" in html
    assert html.count(" (BC)</a>") == 1
    note = page_confusion.SINCE.format("bc/")  # the one link to BC's page of a national one
    assert note in html and 'href="bc/confusion.html">its own page' in note
    for page in ("identify.html", "confusion.html", "pollination.html", "terms.html"):
        assert f'href="{page}"' in html and f'"bc/{page}' not in html.replace(note, "")


def test_pairs_only_build_writes_the_pairs_and_the_note(tmp_path):
    out = write(tmp_path, records=False)
    head, cols = decode((out / "confusion-data.bin").read_bytes())
    assert head["n"] == 0 and head["groups"] == [] and len(head["pairs"]) == 3
    assert [head["taxa"][t][1] for t, *_ in head["pairs"]] == ["Eus fus", "Aus bus", "Aus bus"]
    assert "Per-record rows arrive with the next build" in (out / "confusion.html").read_text()
    assert json.loads((out / "confusion-taxa.json").read_text()) == [1, 7]


def test_manifest_without_the_key_writes_nothing(tmp_path, monkeypatch):
    def fetch(url, path):
        path.write_text(json.dumps({"version": 1}))

    monkeypatch.setattr(page_confusion, "_fetch", fetch)
    assert page_confusion.main(["--out", str(tmp_path), "--data-url", "https://x.test/"]) == 0
    assert list(tmp_path.iterdir()) == []


def test_manifest_with_both_keys_fetches_records_and_shows_built_date(tmp_path, monkeypatch):
    pq, rq = tmp_path / "src.parquet", tmp_path / "rec.parquet"
    pairs_frame().to_parquet(pq)
    records_frame().to_parquet(rq)
    entry = {"name": "confusion.parquet", "built_at": "2026-10-20T03:00:00Z", "count": 3}
    rec_entry = {"name": "confusion-records.parquet", "built_at": "x", "count": 6}

    def fetch(url, path):
        if url.endswith("manifest.json"):
            path.write_text(json.dumps({"confusion": entry, "confusion_records": rec_entry}))
        else:
            path.write_bytes((rq if url.endswith("records.parquet") else pq).read_bytes())

    monkeypatch.setattr(page_confusion, "_fetch", fetch)
    out = tmp_path / "site"
    assert page_confusion.main(["--out", str(out), "--data-url", "https://x.test/"]) == 0
    assert "<dt>Built</dt><dd>2026-10-20</dd>" in (out / "confusion.html").read_text()
    head, _ = decode((out / "confusion-data.bin").read_bytes())
    assert head["n"] == 6 and head["built_at"] == entry["built_at"]


def test_records_without_pairs_file_is_an_error(tmp_path, capsys):
    args = ["--out", str(tmp_path), "--records-parquet", str(tmp_path / "r.parquet")]
    assert page_confusion.main(args) == 1
    assert "--records-parquet needs --parquet" in capsys.readouterr().err


def test_national_build_carries_the_regions(tmp_path):
    pairs, records = national_frames()
    head, cols = decode(page_confusion.encode(pairs, records))
    assert head["regions"] == [["British Columbia", 7085], ["Ontario", 6883]]
    taxa = head["taxa"]
    named = [(taxa[t][1], taxa[lk][1], n, r) for t, lk, n, _, r in head["pairs"]]
    assert named == [
        ("Eus fus", "Cus dus", 9, -1),
        ("Eus fus", "Cus dus", 5, 1),
        ("Aus bus", "Cus dus", 3, -1),
        ("Aus bus", "Gus hus", 2, 0),
    ]
    assert cols["id"].tolist() == [102, 103, 104, 101, 201, 202]
    assert cols["reg"].tolist() == [0, 1, 0, 0, 1, page_confusion.NO_REGION]  # Quebec: no pair


def test_a_province_look_alike_without_an_id_takes_canadas():
    """A look-alike with no photo in the province has no id on that province's rows."""
    pairs, records = national_frames()
    row = pd.DataFrame(
        [(1, "Aus bus", None, "Cus dus", 1, 4, 0.25, "Ontario")], columns=pairs.columns
    )
    pairs = pd.concat([pairs, row], ignore_index=True).astype({"looks_like_taxon_id": "Int64"})
    head, _ = decode(page_confusion.encode(pairs, records))
    taxa = head["taxa"]
    assert [t[1] for t in taxa].count("Cus dus") == 1
    assert {taxa[lk][0] for _, lk, *_ in head["pairs"] if taxa[lk][1] == "Cus dus"} == {2}


def test_national_build_without_province_records_or_place_fails():
    pairs, records = national_frames()
    with pytest.raises(ValueError, match="records do not"):
        page_confusion.encode(pairs, records.drop(columns="admin1"))
    with pytest.raises(ValueError, match="no iNaturalist place for Atlantis"):
        page_confusion.encode(pairs.assign(admin1="Atlantis"), records)


def test_bc_build_has_no_regions():
    head, cols = decode(page_confusion.encode(pairs_frame(), records_frame()))
    assert "regions" not in head and "reg" not in cols
    assert {len(p) for p in head["pairs"]} == {4}
