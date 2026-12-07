"""The Food web data: feeding observations and food-word hits slimmed from iNaturalist and the
stand-in metaweb with its implausibility rule. iNaturalist is not called."""

import json

import pytest

from what_to_id import foodweb_obs, metaweb

from .foodweb_page import META


def obs(id_, field=None, **kw):
    return {
        "id": id_,
        "taxon": {"name": "Larus glaucescens", "id": 7, "preferred_common_name": "Gull"},
        "photos": [{"url": "https://x/photos/1/square.jpg"}],
        "quality_grade": "needs_id",
        "comments_count": 2,
        "ofvs": [field] if field else [],
        **kw,
    }


def test_slim_keeps_the_named_prey_or_the_text_and_drops_what_cannot_show():
    named = foodweb_obs.slim(
        obs(1, {"field_id": 13, "taxon": {"name": "Clupea", "id": 9}}), "eating"
    )
    assert named["f"] == ["Clupea", 9] and named["ph"].endswith("/medium.jpg") and named["c"] == 2
    assert named["ll"] is None  # no location, no marker
    placed = foodweb_obs.slim(obs(6, location="49.25,-123.123456"), "eating")
    assert placed["ll"] == [49.25, -123.1235]
    text = foodweb_obs.slim(obs(2, {"field_id": 879, "value": " a hawk " + "x" * 200}), "by")
    assert text["x"].startswith("a hawk") and len(text["x"]) == foodweb_obs.TEXT and "f" not in text
    assert "f" not in foodweb_obs.slim(
        obs(3, {"field_id": 13}), "eating"
    )  # the wrong field is ignored
    assert foodweb_obs.slim(obs(4, field=None, photos=[]), "eating") is None
    assert foodweb_obs.slim({**obs(5), "taxon": None}, "eating") is None


def test_slim_reads_any_field_globi_maps_and_drops_what_is_not_an_animal():
    prey = {"name": "Columba livia", "id": 3017, "ancestor_ids": [48460, 1, 2]}
    r = foodweb_obs.slim(
        obs(
            7,
            {"field_id": 3134, "name": "Interaction->Preyed on", "taxon": prey},
            ofvs=[
                {"field_id": 13, "name": "Eating", "value": "a pigeon"},
                {"field_id": 3134, "name": "Interaction->Preyed on", "taxon": prey},
            ],
        ),
        "eating",
    )
    assert r["f"] == ["Columba livia", 3017] and r["fn"] == "Interaction->Preyed on"  # taxon wins
    plant = {"name": "Rubus", "id": 5, "ancestor_ids": [48460, 47126]}
    assert foodweb_obs.slim(obs(8, {"field_id": 1685, "taxon": plant}), "eating") is None
    assert foodweb_obs.slim(obs(9, {"field_id": 8587, "taxon": prey}), "eating")["np"] == 1
    assert "f" not in foodweb_obs.slim(obs(9, {"field_id": 8587, "taxon": prey}), "eating")
    assert foodweb_obs.slim(obs(9, {"field_id": 8587, "taxon": prey}), "by")["f"][1] == 3017


def test_counts_split_named_text_only_and_empty():
    rows = [
        {"f": ["a", 1], "c": 1, "q": "research"},
        {"x": "fish", "c": 0, "q": "needs_id"},
        {"c": 0, "q": "needs_id"},
    ]
    assert foodweb_obs.counts(rows) == {
        "obs": 3,
        "named": 1,
        "text_only": 1,
        "empty": 1,
        "with_comments": 1,
        "needs_id": 2,
        "fields": {},
    }
    assert foodweb_obs.counts([])["obs"] == 0


def test_metaweb_carries_common_names_and_the_ancestors_of_its_names():
    taxa = [["Life", "", 1, "root", -1, 0], ["Muridae", "Mice", 2, "family", 0, 0]]
    taxa += [["Mus musculus", "House Mouse", 3, "species", 1, 0]]
    m = metaweb.build({"eats": {"Strix": [["Mus musculus", 1]]}}, taxa=taxa)
    assert m["common"] == {"Mus musculus": "House Mouse"}
    assert m["parent"] == {"Mus musculus": "Muridae", "Muridae": "Life"}
    assert metaweb.build({"eats": {}})["common"] == {}


def test_metaweb_probability_halves_the_doubt_and_drops_a_slug_eating_a_bird():
    web = {"eats": {"Slug": [["Robin", 1], ["Moss", 1]], "Owl": [["Robin", 3]]}}
    taxa = [["Mollusca", "", 1, "class", -1, 0], ["Slug", "", 2, "species", 0, 0]]
    taxa += [["Aves", "", 3, "class", -1, 0], ["Robin", "", 4, "species", 2, 0]]
    group = metaweb.groups(taxa, {"Mollusca": 1, "Aves": 3})
    assert group == {"Mollusca": "Mollusca", "Slug": "Mollusca", "Aves": "Aves", "Robin": "Aves"}
    assert metaweb.groups(taxa, {"Animals": [1, 3]})["Robin"] == "Animals"  # a group of several
    pairs = metaweb.build(web, group)["pairs"]
    assert pairs == [["Owl", "Robin", 0.875], ["Slug", "Moss", 0.5]]
    assert len(metaweb.build(web)["pairs"]) == 3  # without groups nothing is dropped
    assert metaweb.build({"eats": {}})["pairs"] == []


def test_metaweb_carries_ranks_and_group_labels_for_the_picker():
    taxa = [["Aves", "", 3, 0, -1, 0], ["Strix", "", 4, 1, 0, 0]]
    m = metaweb.build(
        {"eats": {"Strix": [["Strix", 1]]}},
        taxa=taxa,
        ranks=["class", "genus"],
        labels={"Aves": "Birds"},
    )
    assert m["groups"] == {"Aves": "Birds"} and m["rank"] == {"Strix": "genus", "Aves": "class"}
    assert metaweb.build({"eats": {}})["groups"] == {}


def test_slim_text_keeps_a_photographed_predator_species_with_its_words():
    taxon = {"name": "Strix varia", "id": 1, "rank": "species"}
    hit = {
        **obs(10, description="  Eating a vole " + "x" * 400, tags=["predation"]),
        "taxon": taxon,
    }
    r = foodweb_obs.slim_text(hit, {"Strix"})
    assert (
        r["k"] == "text"
        and r["d"].startswith("Eating a vole")
        and len(r["d"]) == foodweb_obs.TEXT * 3
    )
    assert r["g"] == ["predation"] and foodweb_obs.slim_text(hit, {"Buteo"}) is None
    genus = {**hit, "taxon": {**hit["taxon"], "rank": "genus"}}
    assert (
        foodweb_obs.slim_text(genus, {"Strix"}) is None
        and foodweb_obs.slim_text({**hit, "photos": []}, {"Strix"}) is None
    )
    assert foodweb_obs.predators(META) == {"Strix", "Buteo"}


def test_slim_text_keeps_a_species_of_a_predator_family_by_ancestor_ids():
    taxon = {"name": "Aeshna palmata", "id": 5, "rank": "species", "ancestor_ids": [1, 77, 5]}
    hit = {**obs(11, description="eating a damselfly"), "taxon": taxon}
    assert foodweb_obs.slim_text(hit, {"Anax"}) is None
    assert foodweb_obs.slim_text(hit, {"Anax"}, {77})["id"] == 11
    assert foodweb_obs.slim_text(hit, {"Anax"}, {78}) is None
    assert (
        foodweb_obs.slim_text({**hit, "taxon": {**taxon, "ancestor_ids": None}}, set(), {77})
        is None
    )
    meta = {"rank": {"Anax": "genus", "Aeshnidae": "family"}, "parent": {"Anax": "Aeshnidae"}}
    assert foodweb_obs.families({**meta, "pairs": [["Anax", "x", 1], ["Strix", "y", 1]]}) == {
        "Aeshnidae"
    }


def test_slim_keeps_the_photo_count_and_no_text():
    two = [{"url": "https://x/photos/1/square.jpg"}] * 2
    r = foodweb_obs.slim(obs(7, photos=two, comments=[{"body": "nice shot"}]), "eating")
    assert r["np"] == 2 and "nt" not in r and "nice shot" not in json.dumps(r)


def test_slim_names_a_subspecies_by_its_species():
    pigeon = {"name": "Columba livia domestica", "id": 3, "rank": "subspecies"}
    field = {"field_id": 13, "taxon": pigeon}
    r = foodweb_obs.slim(
        obs(8, field, taxon={**pigeon, "preferred_common_name": "Feral Pigeon"}), "eating"
    )
    assert r["t"][0] == "Columba livia" and r["f"] == ["Columba livia", 3]


def test_fetches_stop_before_inaturalists_10000_result_limit(monkeypatch, capsys):
    import requests

    seen = []

    class R:
        def __init__(self, page):
            self.page = page

        def raise_for_status(self):
            assert self.page * foodweb_obs.PER_PAGE <= foodweb_obs.LIMIT

        def json(self):
            return {"results": [{"id": 1}] * foodweb_obs.PER_PAGE}

    def get(url, params, **kw):
        seen.append(params["page"])
        return R(params["page"])

    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(foodweb_obs, "slim", lambda o, k: None)
    foodweb_obs.fetch("eating", pause=0)
    assert max(seen) == foodweb_obs.LIMIT // foodweb_obs.PER_PAGE
    seen.clear()
    foodweb_obs.fetch_text({"Strix"}, pause=0)
    assert max(seen) == foodweb_obs.LIMIT // foodweb_obs.PER_PAGE
    assert "cut at iNaturalist's 10000 result limit" in capsys.readouterr().err


def test_model_flagged_ids_are_fetched_in_batches_and_kept_as_model_records(
    monkeypatch, tmp_path, capsys
):
    import requests

    ids = list(range(1, 402)) + [5]  # a repeat in the CSV is read once
    csv_path = tmp_path / "ids.csv"
    csv_path.write_text("obs_id,p\n" + "".join(f"{i},0.9\n" for i in ids))
    assert foodweb_obs.read_ids(str(csv_path)) == list(range(1, 402))
    batches = []

    class R:
        def __init__(self, got):
            self.got = got

        def raise_for_status(self):
            pass

        def json(self):
            return {"results": [obs(int(i)) for i in self.got] + [{**obs(0), "photos": []}]}

    def get(url, params, **kw):
        batches.append(params["id"].split(","))
        return R(batches[-1])

    monkeypatch.setattr(requests, "get", get)
    out = foodweb_obs.fetch_ids(foodweb_obs.read_ids(str(csv_path)), pause=0)
    assert [len(b) for b in batches] == [200, 200, 1] and len(out) == 401
    assert out[0]["k"] == "model" and "f" not in out[0] and out[0]["ph"].endswith("/medium.jpg")
    assert foodweb_obs.fetch_ids([], pause=0) == []


def test_text_search_keeps_caught_and_prey_for_the_page_to_filter():
    words = {w for on, w in foodweb_obs.SEARCHES if on == "description"}
    assert {"eating", "feeding", "caught", "prey"} <= words


def test_study_key_is_the_field_named_animal_for_the_study_photos():
    obs = [
        {"id": 1, "t": ["Falco peregrinus", 4647, ""], "k": "eating", "f": ["Columba livia", 3017]}
        | {"fn": "Interaction->Preyed on", "own": 0},
        {"id": 2, "t": ["Larus", 7, ""], "k": "eating", "x": "a fish"},
    ]
    assert foodweb_obs.study_key(obs, [2, 1, 3]) == [
        {
            "obs_id": 1,
            "observed": "Falco peregrinus",
            "field": "Interaction->Preyed on",
            "globi": "preys on",
            "taxon": "Columba livia",
            "taxon_id": 3017,
            "by_observer": 0,
        }
    ]
    assert foodweb_obs.study_key([], [1]) == []


def test_slim_reads_a_flower_visit_from_any_of_the_visit_fields():
    plant = {"name": "Trifolium repens", "id": 5, "ancestor_ids": [48460, 47126]}
    for fid in (3126, 498):
        r = foodweb_obs.slim(obs(12, {"field_id": fid, "taxon": plant}), "visit")
        assert r["f"] == ["Trifolium repens", 5] and r["k"] == "visit"
    assert "f" not in foodweb_obs.slim(obs(12, {"field_id": 7807, "taxon": plant}), "visit")


def test_metaweb_source_says_how_many_records_are_inaturalist_observations():
    web = {"eats": {"Owl": [["Robin", 3]]}, "n": 3, "inat": 2}
    assert metaweb.build(web)["source"].endswith(
        "; 2 of its 3 records are iNaturalist observations"
    )
    assert metaweb.build({"eats": {}})["source"] == "GloBI, British Columbia (stand-in)"


def _obs(ofvs):
    return {"id": 1, "taxon": {"name": "Bubo virginianus", "id": 2, "ancestor_ids": [1]},
            "photos": [{"url": "x/square.jpg"}], "ofvs": ofvs}  # fmt: skip


def test_slim_reads_the_animal_field_when_another_of_its_kind_names_a_plant():
    plant = {
        "field_id": 4935,
        "name": "p",
        "taxon": {"name": "Salix", "id": 5, "ancestor_ids": [47126]},
    }
    prey = {
        "field_id": 13,
        "name": "Eating",
        "taxon": {"name": "Lepus", "id": 6, "ancestor_ids": [1]},
    }
    assert foodweb_obs.slim(_obs([plant, prey]), "eating")["f"] == ["Lepus", 6]
    assert foodweb_obs.slim(_obs([plant]), "eating") is None


def test_fetch_all_keeps_the_record_that_names_the_prey(monkeypatch):
    recs = {
        "by": {"id": 1, "k": "by", "f": ["Owl", 2]},
        "eating": {"id": 1, "k": "eating", "f": ["Hare", 3]},
    }
    monkeypatch.setattr(foodweb_obs, "fetch", lambda kind, pause, name: [recs[kind]])
    for order in (["by", "eating"], ["eating", "by"]):
        got = foodweb_obs.fetch_all(0, [{"kind": k, "name": k} for k in order])
        assert [r["k"] for r in got] == ["eating"]


def test_slim_marks_whether_the_observer_added_the_feeding_field():
    prey = {"field_id": 13, "name": "Eating", "user_id": 7,
            "taxon": {"name": "Lepus", "id": 6, "ancestor_ids": [1]}}  # fmt: skip
    assert foodweb_obs.slim({**_obs([prey]), "user": {"id": 7}}, "eating")["own"] == 1
    assert foodweb_obs.slim({**_obs([prey]), "user": {"id": 8}}, "eating")["own"] == 0


def test_a_rate_limit_reply_is_waited_out_and_asked_again(monkeypatch):
    import requests

    class R:
        def __init__(self, code):
            self.status_code = code

        def raise_for_status(self):
            assert self.status_code == 200

    replies, waits = [R(429), R(200)], []
    monkeypatch.setattr(requests, "get", lambda *a, **k: replies.pop(0))
    monkeypatch.setattr(foodweb_obs.time, "sleep", waits.append)
    assert foodweb_obs._get({}).status_code == 200 and waits == [10]


def run_study(monkeypatch, tmp_path, *extra):
    monkeypatch.setattr(
        foodweb_obs,
        "fetch_all",
        lambda fields=None: [
            {"id": 1, "t": ["Falco peregrinus", 4647, ""], "k": "eating", "c": 0, "q": "research"}
            | {"f": ["Columba livia", 3017], "fn": "Interaction->Preyed on", "own": 1}
        ],
    )
    model = {"id": 1, "t": ["Falco peregrinus", 4647, ""], "k": "model", "c": 0, "q": "research"}
    monkeypatch.setattr(foodweb_obs, "fetch_ids", lambda ids: [model])
    ids = tmp_path / "ids.csv"
    ids.write_text("obs_id\n1\n")
    site = tmp_path / "site"
    site.mkdir()
    return site, foodweb_obs.main(["--out", str(site / "o.json"), "--ids", str(ids), *extra])


def test_ids_without_key_writes_no_key_beside_out(monkeypatch, tmp_path):
    site, rc = run_study(monkeypatch, tmp_path)
    assert rc == 0 and [p.name for p in site.iterdir()] == ["o.json"]
    assert "Columba" not in (site / "o.json").read_text()  # the page is not sent the prey


def test_key_is_written_at_the_given_path(monkeypatch, tmp_path):
    key = tmp_path / "k.csv"
    site, rc = run_study(monkeypatch, tmp_path, "--key", str(key))
    assert rc == 0 and [p.name for p in site.iterdir()] == ["o.json"]
    assert (
        "1,Falco peregrinus,Interaction->Preyed on,preys on,Columba livia,3017,1" in key.read_text()
    )


def test_key_without_ids_is_an_error(tmp_path, capsys):
    with pytest.raises(SystemExit):
        foodweb_obs.main(["--out", str(tmp_path / "o.json"), "--key", str(tmp_path / "k.csv")])
    assert "--key needs --ids" in capsys.readouterr().err
