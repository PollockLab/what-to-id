"""BC observations of an animal with an iNaturalist observation field GloBI reads as feeding, as
the small static file the Food web page reads.

    python -m what_to_id.foodweb_obs --out SITE_DIR/foodweb-obs.json

Read-only: public GETs of /v1/observations in BC (place 7085), one search per field of
globi_trophic_fields.csv (GloBI's iNaturalist mapping, see scripts/globi_trophic_fields.py), no
login. iNaturalist has no Eating annotation (controlled_terms lists none), only these fields. A
field of kind eating holds a taxon (the prey) or text; one of kind by holds the predator. A
record whose own taxon or field taxon is not an animal is left out (the page is about predators
and prey). Each record keeps its own taxon, what the field names (f: [name, id] for a taxon, x:
text, fn: the field's name), the comment count (their text is not kept), quality grade, date,
place and photo: {"obs": [{id, t: [name, id, common], k: "eating"|"by", f, x, fn, c, q, on, at,
ph, np}], "n": {...}, "globi": {field name: GloBI's term}}. np is the photo count.

`--kind pollination` reads only field 3126, Interaction->Visited flower of (a taxon: the plant the
observed animal visits), as k "visit" records in pollination-obs.json, for pollination.html.

`--ids FILE` adds the observations of a vision model's run (CSV with an obs_id column, fetched by
id, any place) as k "model" records: the observed taxon is the predator, no field, so the card
asks for the prey like an empty Eating field. `--key PATH` (needs --ids; never written otherwise,
so a site folder holding --out does not publish it) writes the answer key: for each of those
observations whose observer named the other animal in a feeding field, the field, GloBI's term
and the taxon, which the model and the annotators are scored against.

`--metaweb FILE` also writes foodweb-text.json beside it: BC observations of a metaweb predator
species (or of a predator's genus or family) whose description (words eating, eats, ate,
feeding, prey, caught) or tags (predation, eating, feeding) talk about food, with the
description and tags kept (k "text"). The evidence search ranks them against the candidate
prey. Comments are not searchable through the API. A description that links another iNaturalist
observation (the observer's own record of the prey) keeps that observation's taxon as lk:
[name, id, common].
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

from what_to_id.site_files import publish

API = "https://api.inaturalist.org/v1/observations"
BC_PLACE_ID = 7085
FIELDS = {
    "eating": ("Eating", 13),
    "by": ("Eaten by", 879),
    "visit": (
        "Interaction->Visited flower of",
        3126,
    ),  # a taxon: the plant the observed animal visits
}
# the feeding fields GloBI reads, most used first: id, name, kind (eating|by), ro (GloBI's term)
TROPHIC = list(csv.DictReader((Path(__file__).parent / "globi_trophic_fields.csv").open()))
KINDS = {int(f["id"]): f["kind"] for f in TROPHIC}
# the fields GloBI reads as "visits flowers of" that BC observers use (2026-12-07: 1,621, 669,
# 103 and 36 observations). "Name of Associated Plant" is left out: GloBI reads it as "visits",
# any association, not a flower visit.
VISITS = [
    dict(kind="visit", name=n)
    for n in (FIELDS["visit"][0], "Nectar Plant", "Nectar  Plant", "pollinates")
]
VISIT_IDS = {FIELDS["visit"][1], 498, 11442, 33}
ANIMALIA = 1
KEY_COLUMNS = ["obs_id", "observed", "field", "globi", "taxon", "taxon_id", "by_observer"]
POLLINATION_FILE = "pollination-obs.json"
PER_PAGE = 200
TEXT = 80  # characters of a field's text kept
LIMIT = 10000  # iNaturalist refuses page * per_page beyond this


def _species(t: dict) -> str:
    """A subspecies, variety or form named as its species (Feral Pigeon is Rock Pigeon)."""
    n = t["name"]
    return " ".join(n.split()[:2]) if t.get("rank") in ("subspecies", "variety", "form") else n


def animal(t: dict) -> bool:
    """False only for a taxon known to sit outside Animalia."""
    return ANIMALIA in (t.get("ancestor_ids") or [ANIMALIA])


def slim(o: dict, kind: str) -> dict | None:
    """One observation as the file's record, or None when it has no taxon or photo, or (for a
    feeding field) when it or the taxon its field names is not an animal."""
    t, feeding = o.get("taxon"), kind in ("eating", "by")
    ph = (o.get("photos") or [{}])[0].get("url")
    if not t or not ph or (feeding and not animal(t)):
        return None
    if feeding:  # any field of this kind; one that names an animal wins, then a taxon, then text
        mine = [f for f in o.get("ofvs") or [] if KINDS.get(f.get("field_id")) == kind]
        mine.sort(key=lambda f: (not f.get("taxon"), not animal(f.get("taxon") or {})))
    else:
        mine = [f for f in o.get("ofvs") or [] if f.get("field_id") in VISIT_IDS]
        mine.sort(key=lambda f: not f.get("taxon"))
    ll = [round(float(v), 4) for v in o["location"].split(",")] if o.get("location") else None
    r = {
        "id": o["id"],
        "t": [_species(t), t["id"], t.get("preferred_common_name") or ""],
        "k": kind,
        "c": o.get("comments_count") or 0,
        "q": o.get("quality_grade"),
        "on": o.get("observed_on") or "",
        "at": o.get("place_guess") or "",
        "ll": ll,
        "ph": ph.replace("/square.", "/medium."),
        "np": len(o["photos"]),
    }
    for f in mine[:1]:
        if f.get("taxon"):
            if feeding and not animal(f["taxon"]):
                return None
            r["f"] = [_species(f["taxon"]), f["taxon"]["id"]]
            if feeding:  # anyone may add a field to an observation: 1 when the observer did
                r["own"] = int(f.get("user_id") == (o.get("user") or {}).get("id"))
        elif str(f.get("value") or "").strip():
            r["x"] = str(f["value"]).strip()[:TEXT]
        if feeding and f.get("name"):
            r["fn"] = f["name"]
    return r


def _get(params: dict):
    """One iNaturalist observations request; a rate-limit reply (429) is waited out three times."""
    import requests

    for wait in (10, 30, 60, None):
        r = requests.get(API, params=params, timeout=60, headers={"User-Agent": "what-to-id"})
        if wait is None or getattr(r, "status_code", 200) != 429:
            break
        time.sleep(wait)
    r.raise_for_status()
    return r


def fetch(kind: str, pause: float = 1.0, name: str = "") -> list[dict]:
    """The BC observations with one field: FIELDS[kind]'s, or the feeding field called `name`."""
    out, page = [], 1
    while True:
        p = {
            "place_id": BC_PLACE_ID,
            f"field:{name or FIELDS[kind][0]}": "",
            "per_page": PER_PAGE,
            "page": page,
        }
        r = _get(p)
        res = r.json()["results"]
        out += [x for x in (slim(o, kind) for o in res) if x]
        if len(res) < PER_PAGE:
            return out
        if (page + 1) * PER_PAGE > LIMIT:
            print(f"{kind}: cut at iNaturalist's {LIMIT} result limit", file=sys.stderr)
            return out
        page += 1
        time.sleep(pause)


def fetch_all(pause: float = 1.0, fields: list[dict] = TROPHIC) -> list[dict]:
    """Every feeding field's BC records, one per observation; a record that names a taxon wins,
    and among those one that names the prey wins over one that names the predator."""
    out: dict[int, dict] = {}
    for n, f in enumerate(fields):
        if n:
            time.sleep(pause)  # one query per field, most a single page
        for r in fetch(f["kind"], pause, f["name"]):
            old = out.get(r["id"])
            if not old or ("f" in r and ("f" not in old or (old["k"], r["k"]) == ("by", "eating"))):
                out[r["id"]] = r
    return list(out.values())


def study_key(obs: list[dict], ids: list[int]) -> list[dict]:
    """The taxon a feeding field names on each study observation that has one. by_observer is 0
    when another iNaturalist user added the field, which is someone reading the same photo."""
    ro = {f["name"]: f["ro"] for f in TROPHIC}
    by = {o["id"]: o for o in obs if "f" in o}
    return [
        {
            "obs_id": i,
            "observed": by[i]["t"][0],
            "field": by[i].get("fn", ""),
            "globi": ro.get(by[i].get("fn"), ""),
            "taxon": by[i]["f"][0],
            "taxon_id": by[i]["f"][1],
            "by_observer": by[i].get("own", ""),
        }
        for i in ids
        if i in by
    ]


def fetch_ids(ids: list[int], pause: float = 1.0) -> list[dict]:
    """Records (k "model", no field) for observations a vision model flagged, by id in batches."""
    out = []
    for i in range(0, len(ids), PER_PAGE):
        p = {"id": ",".join(map(str, ids[i : i + PER_PAGE])), "per_page": PER_PAGE}
        r = _get(p)
        out += [x for x in (slim(o, "model") for o in r.json()["results"]) if x]
        time.sleep(pause)
    return out


def read_ids(path: str) -> list[int]:
    """The obs_id column of a CSV, in order, without repeats."""
    with open(path, newline="") as f:
        # an id that is not a number (a UUID in the study manifest) cannot be fetched by id: skipped
        rows = csv.DictReader(f)
        return list(dict.fromkeys(int(r["obs_id"]) for r in rows if r["obs_id"].strip().isdigit()))


# "caught" and "prey" name the victim as often (caught in a web, Song Sparrow prey): the page keeps
# their hits only when a prey is named after the verb, or linked (lk)
SEARCHES = [("description", w) for w in ("eating", "eats", "ate", "feeding", "prey", "caught")] + [
    ("tags", w) for w in ("predation", "eating", "feeding")
]
TEXT_FILE = "foodweb-text.json"
LINK = re.compile(r"inaturalist\.(?:org|ca)/observations/(\d+)")


def predators(metaweb: dict) -> set[str]:
    return {p[0] for p in metaweb["pairs"]}


def families(metaweb: dict) -> set[str]:
    """Family names of the metaweb's predators, up its parent map (hops capped against cycles)."""
    out = set()
    for p in predators(metaweb):
        for _ in range(40):
            if metaweb["rank"].get(p) == "family":
                out.add(p)
                break
            p = metaweb["parent"].get(p)
            if not p:
                break
    return out


def family_ids(names: set[str], pause: float = 1.0) -> set[int]:
    """iNaturalist taxon ids of family names, which an observation's taxon.ancestor_ids holds."""
    import requests

    out = set()
    for n in sorted(names):
        p = {"q": n, "rank": "family", "per_page": 5}
        r = requests.get(
            "https://api.inaturalist.org/v1/taxa",
            params=p,
            timeout=60,
            headers={"User-Agent": "what-to-id"},
        )
        r.raise_for_status()
        out |= {t["id"] for t in r.json()["results"] if t["name"] == n}
        time.sleep(pause)
    return out


def slim_text(o: dict, preds: set[str], fams: set[int] = frozenset()) -> dict | None:
    """A text-search hit as a record, or None unless it is a photographed species of a predator,
    of a predator's genus, or of a predator's family (fams: taxon ids, card asks "something")"""
    t = o.get("taxon") or {}
    name = t.get("name") or ""
    if t.get("rank") != "species" or not (
        name in preds
        or name.split(" ")[0] in preds
        or fams.intersection(t.get("ancestor_ids") or ())
    ):
        return None
    r = slim(o, "eating")
    if not r:
        return None
    d = (o.get("description") or "").strip()
    r.update(k="text", d=d[: TEXT * 3], g=(o.get("tags") or [])[:8])
    m = LINK.search(d)
    if m and int(m.group(1)) != o["id"]:
        r["lk"] = int(m.group(1))
    return r


def linked(recs: list[dict], pause: float = 1.0) -> None:
    """Replace each record's linked observation id (lk) by that observation's taxon, or drop it."""
    import requests

    ids = list({r["lk"] for r in recs if "lk" in r})
    taxa = {}
    for i in range(0, len(ids), PER_PAGE):
        p = {"id": ",".join(map(str, ids[i : i + PER_PAGE])), "per_page": PER_PAGE}
        r = requests.get(API, params=p, timeout=60, headers={"User-Agent": "what-to-id"})
        r.raise_for_status()
        for o in r.json()["results"]:
            # a plant or fungus is what the animal visits or sits on, not its prey
            if (t := o.get("taxon")) and t.get("iconic_taxon_name") not in ("Plantae", "Fungi"):
                taxa[o["id"]] = [_species(t), t["id"], t.get("preferred_common_name") or ""]
        time.sleep(pause)
    for r in recs:
        t = taxa.get(r.pop("lk", None))
        if t and t[0] != r["t"][0]:
            r["lk"] = t


def fetch_text(preds: set[str], pause: float = 1.0, fams: set[int] = frozenset()) -> list[dict]:
    import requests

    out: dict[int, dict] = {}
    for search_on, word in SEARCHES:
        page = 1
        while True:
            p = {
                "place_id": BC_PLACE_ID,
                "q": word,
                "search_on": search_on,
                "per_page": PER_PAGE,
                "page": page,
                "order_by": "created_at",
            }
            r = requests.get(API, params=p, timeout=60, headers={"User-Agent": "what-to-id"})
            r.raise_for_status()
            res = r.json()["results"]
            for o in res:
                rec = slim_text(o, preds, fams)
                if rec:
                    out.setdefault(rec["id"], rec)
            if len(res) < PER_PAGE:
                break
            if (page + 1) * PER_PAGE > LIMIT:
                print(f"{word}: cut at iNaturalist's {LIMIT} result limit", file=sys.stderr)
                break
            page += 1
            time.sleep(pause)
    linked(list(out.values()), pause)
    return list(out.values())


def counts(obs: list[dict]) -> dict:
    return {
        "obs": len(obs),
        "named": sum("f" in o for o in obs),
        "text_only": sum("f" not in o and "x" in o for o in obs),
        "empty": sum("f" not in o and "x" not in o for o in obs),
        "with_comments": sum(o["c"] > 0 for o in obs),
        "needs_id": sum(o["q"] == "needs_id" for o in obs),
        "fields": dict(Counter(o["fn"] for o in obs if o.get("fn")).most_common()),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--kind", choices=("predation", "pollination"), default="predation")
    ap.add_argument("--metaweb", help="metaweb.json: also write foodweb-text.json beside --out")
    ap.add_argument("--ids", help="CSV with an obs_id column: add those observations as k model")
    ap.add_argument(
        "--key", help="with --ids: write the study answer key CSV here, not beside --out"
    )
    a = ap.parse_args(argv)
    if a.key and not a.ids:
        ap.error("--key needs --ids")
    if a.kind == "pollination":  # the flower-visit fields; no text search, no map copy
        obs = fetch_all(fields=VISITS)
        if not obs:
            print("no flower-visit observations read", file=sys.stderr)
            return 1
        doc = {
            "fetched": date.today().isoformat(),
            "field": "Visited flower of, Nectar Plant or pollinates",
        }
        doc |= {"n": counts(obs), "obs": obs}
        Path(a.out).write_text(json.dumps(doc, separators=(",", ":")))
        print(doc["n"], "->", a.out)
        return 0
    obs = fetch_all()
    n = counts(obs)  # the field records, before the study's model records join them
    if a.ids:
        ids = read_ids(a.ids)
        if a.key:
            with open(a.key, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=KEY_COLUMNS)
                w.writeheader()
                w.writerows(study_key(obs, ids))
        # a study card is blind and asks about the observed animal as the predator: its field
        # records (they name the prey, or what ate it) give way to the model's record
        study = set(ids)
        obs = [o for o in obs if o["id"] not in study]
        seen = {o["id"] for o in obs}
        obs += [o for o in fetch_ids(ids) if o["id"] not in seen]
    if not obs:
        print("no feeding observations read", file=sys.stderr)
        return 1
    with open(a.out, "w") as f:
        json.dump(
            {
                "fetched": date.today().isoformat(),
                "n": n,
                "globi": {f["name"]: f["ro"] for f in TROPHIC},
                "obs": obs,
            },
            f,
            separators=(",", ":"),
        )
    site = Path(a.out).parent
    if (
        site / "map.html"
    ).exists():  # the map reads it as META.files.foodobs, for its feeding photos
        publish(site, "foodobs", Path(a.out).name, Path(a.out).read_bytes())
    if a.metaweb:
        mw = json.loads(Path(a.metaweb).read_text())
        text = fetch_text(predators(mw), fams=family_ids(families(mw)))
        (site / TEXT_FILE).write_text(
            json.dumps(
                {"fetched": date.today().isoformat(), "n": len(text), "obs": text},
                separators=(",", ":"),
            )
        )
        print(len(text), "text hits ->", site / TEXT_FILE)
    print(n, "->", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
