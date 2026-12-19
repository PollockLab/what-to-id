"""The taxon tree behind the map's clade filters, and the taxa table the map page reads.

The tree is a JSON cache, {"taxa": {id: [parent id or null, latin, common, rank]}}, holding every
taxon the pool's records carry and all their ancestors. ``update_tree`` asks iNaturalist only for
taxa the cache lacks, PER_REQUEST at a time, and then for their ancestors it has not seen, so the
first fill of a 35,000-taxon pool takes a few hundred requests and a daily run a handful. A taxon
iNaturalist has since swapped keeps its place: ``is_active=any`` returns inactive taxa too.

The taxa table (pool-taxa.bin) is one row per taxon a record carries, most records first:
[latin, common, iNaturalist taxon id, rank]. With a tree, each row gains a fifth element, the
row of its parent (-1 for none), and a sixth, how many records carry exactly that taxon (0 for an
ancestor no record carries), and rows for ancestors no record carries follow the record rows, by
id. A record then matches a taxon when that taxon is its own or any ancestor, so a search for
Bryophyta keeps every moss. Rows without a tree keep four elements: readers take a fifth as the
tree's parent column.
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from collections.abc import Iterable
from pathlib import Path

import numpy as np
import pandas as pd

from what_to_id.inat import INAT, PLACE_ID, SLEEP, TIMEOUT, make_session

TAXA_API = INAT.rsplit("/", 1)[0] + "/taxa"
PER_REQUEST = 200
NO_TAXON = 0xFFFF
NO_TAXON_WIDE = 0xFFFFFFFF  # the none of a uint32 taxon column, for 65,535 taxa or more
NO_RANK = 0xFF
# Shortcuts the map offers beside the taxon search, each a set of taxa picked at once:
# [label, iNaturalist taxon ids, tooltip]. They show only when the tree is complete.
# Lichens are no clade on iNaturalist, so that shortcut is approximate: the lichen-forming classes
# and order iNaturalist staff exclude to leave lichens out of Identify ("Excluding Taxa from
# Identify", https://www.inaturalist.org/posts/7210: Lecanoromycetes 54743, Verrucariales 117869,
# Lichinomycetes 152030, Arthoniomycetes 152028), plus the basidiolichen genera Lichenomphalia
# 118252 and Multiclavula 175541 named on the forum
# (https://forum.inaturalist.org/t/separate-lichen-and-fungi-into-two-categories/5212/10). It
# misses smaller lichen lineages and holds a few non-lichenized Lecanoromycetes.
# challenge_taxa.json copies the ids of where-to-blitz webapp/challenge_taxa.json at the commit and
# sha256 it names, less its genus entries ("Berberis spp.", "Monochamus spp." and others): with
# descendants they would add Oregon grape and other common BC species. Update both together.
PRESETS = [
    ["Bryophytes", [56327, 311249, 64615], "Hornworts, mosses and liverworts"],
    [
        "Lichens",
        [54743, 117869, 152030, 152028, 118252, 175541],
        "The main lichen-forming fungi; approximate, as lichens are no single clade",
    ],
    [
        "Conservation Challenge",
        json.loads((Path(__file__).with_name("challenge_taxa.json")).read_text())["taxon_ids"],
        "The species, subspecies and varieties of the Conservation Challenge list",
    ],
]
# at_risk_bc_taxa.json holds the taxa of BC needs-ID records flagged threatened that are listed in
# Canada (tier 1) or ranked S1-S2 (2) or S3 (3) in BC, with their BC Research Grade count, for the
# map's "Sort by At risk first" order (map_value.js); its "source" and "rule" say how.
# scripts/at_risk_bc_taxa.py writes it; the weekly reference workflow refreshes it.
# With WHAT_TO_ID_PLACE_ID=6712 (the national map) both come from the *_ca_taxa.json files instead,
# the same lists for all Canada (NatureServe N-ranks for tiers 2 and 3).
_LISTS = "bc" if PLACE_ID == 7085 else "ca"
AT_RISK = json.loads((Path(__file__).with_name(f"at_risk_{_LISTS}_taxa.json")).read_text())["taxa"]
# invasive_bc_taxa.json holds the taxa iNaturalist counts as introduced in BC (place 7085), for
# Identify's Invasive toggle; scripts/invasive_bc_taxa.py writes it, refreshed weekly too.
INVASIVE = json.loads(Path(__file__).with_name(f"invasive_{_LISTS}_taxa.json").read_text())["taxa"]
# The iNaturalist taxon behind each iconic group the map shows as a chip, so Identify can add the
# chosen groups to the picked taxa in one taxon_id. Animalia (animals in no other group) and
# Unknown have no single taxon.
GROUP_TAXA = {
    "Actinopterygii": 47178,
    "Amphibia": 20978,
    "Arachnida": 47119,
    "Aves": 3,
    "Chromista": 48222,
    "Fungi": 47170,
    "Insecta": 47158,
    "Mammalia": 40151,
    "Mollusca": 47115,
    "Plantae": 47126,
    "Protozoa": 47686,
    "Reptilia": 26036,
}
# Plantae split by phylum into the map's groups (iNaturalist ids); plants in none, as Picozoa or
# records left at Plantae, stay in Plantae. Only the pages split: the pool keeps iconic_taxon.
PLANT_GROUPS = {
    "Tracheophyta": [211194],
    "Bryophytes": [311249, 64615, 56327],  # Bryophyta, Marchantiophyta, Anthocerotophyta
    "Algae": [311313, 50863, 311312, 57774],  # Charophyta, Chlorophyta, Glaucophyta, Rhodophyta
}
# Bryophytes and Algae have no single taxon, so their entry lists their phyla.
GROUP_TAXA |= {g: ids[0] if len(ids) == 1 else ids for g, ids in PLANT_GROUPS.items()}

log = logging.getLogger("what_to_id")


def load_tree(path: Path | str | None) -> dict[int, list]:
    """The cached tree, keyed by taxon id; empty when there is no cache yet."""
    if path is None or not Path(path).exists():
        return {}
    raw = json.loads(Path(path).read_text())
    return {int(k): v for k, v in raw["taxa"].items()}


def save_tree(tree: dict[int, list], path: Path | str) -> None:
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    body = {"taxa": {str(k): tree[k] for k in sorted(tree)}}
    tmp.write_text(json.dumps(body, ensure_ascii=False, separators=(",", ":")))
    tmp.replace(path)


def fetch_taxa(ids: Iterable[int], *, session=None) -> dict[int, list]:
    """[parent, latin, common, rank] for each of at most PER_REQUEST ids iNaturalist knows."""
    ids = sorted({int(i) for i in ids})
    if len(ids) > PER_REQUEST:
        raise ValueError(f"at most {PER_REQUEST} ids a request, got {len(ids)}")
    session = session or make_session()
    params = {"id": ",".join(map(str, ids)), "per_page": PER_REQUEST, "is_active": "any"}
    r = session.get(TAXA_API, params=params, timeout=TIMEOUT)
    r.raise_for_status()
    out: dict[int, list] = {}
    for t in r.json()["results"]:
        chain = [int(a) for a in t.get("ancestor_ids") or [] if int(a) != int(t["id"])]
        out[int(t["id"])] = [
            chain[-1] if chain else None,
            t.get("name") or "",
            t.get("preferred_common_name") or "",
            t.get("rank") or "",
        ]
    return out


def load_fr(path: Path | str | None) -> dict[int, str]:
    """The cached French common names, keyed by taxon id ("" for a taxon with none)."""
    if path is None or not Path(path).exists():
        return {}
    return {int(k): v for k, v in json.loads(Path(path).read_text())["fr"].items()}


def save_fr(fr: dict[int, str], path: Path | str) -> None:
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    body = {"fr": {str(k): fr[k] for k in sorted(fr)}}
    tmp.write_text(json.dumps(body, ensure_ascii=False, separators=(",", ":")))
    tmp.replace(path)


def fetch_fr(ids: Iterable[int], *, session=None) -> dict[int, str]:
    """The French common name of each of at most PER_REQUEST ids ("" when iNaturalist has none;
    it may fall back to the English name, which the page's own fallback makes harmless)."""
    ids = sorted({int(i) for i in ids})
    if len(ids) > PER_REQUEST:
        raise ValueError(f"at most {PER_REQUEST} ids a request, got {len(ids)}")
    session = session or make_session()
    params = {"id": ",".join(map(str, ids)), "per_page": PER_REQUEST, "locale": "fr"}
    r = session.get(TAXA_API, params=params, timeout=TIMEOUT)
    r.raise_for_status()
    got = {int(t["id"]): t.get("preferred_common_name") or "" for t in r.json()["results"]}
    return {i: got.get(i, "") for i in ids}


def update_fr(fr: dict[int, str], ids: Iterable[int], *, session=None, sleep=SLEEP) -> int:
    """Add the French names of the taxa in ``ids`` the cache lacks; returns how many it asked.

    shortcut: a name once cached (or "" for none) is never refreshed, drop the cache to refetch.
    """
    session = session or make_session()
    need = sorted({int(i) for i in ids} - set(fr))
    for start in range(0, len(need), PER_REQUEST):
        if sleep and start:
            time.sleep(sleep)
        fr.update(fetch_fr(need[start : start + PER_REQUEST], session=session))
    return len(need)


def missing_ancestors(tree: dict[int, list]) -> set[int]:
    """Parents named in the tree that it does not hold yet."""
    return {v[0] for v in tree.values() if v[0] is not None and v[0] not in tree}


def update_tree(tree: dict[int, list], ids: Iterable[int], *, session=None, sleep=SLEEP) -> int:
    """Add the taxa in ``ids`` the tree lacks, and their ancestors. Returns how many it added.

    The tree grows request by request, so what a failed run fetched stays in it, and the next
    run asks only for the rest.
    """
    session = session or make_session()
    before = len(tree)
    need = sorted({int(i) for i in ids} - set(tree))
    asked: set[int] = set()
    while need:
        for start in range(0, len(need), PER_REQUEST):
            if sleep and asked:
                time.sleep(sleep)
            batch = need[start : start + PER_REQUEST]
            asked.update(batch)
            tree.update(fetch_taxa(batch, session=session))
        need = sorted(missing_ancestors(tree) - asked)
    return len(tree) - before


def split_plants(df: pd.DataFrame, tree: dict[int, list] | None) -> pd.DataFrame:
    """df with each Plantae record's iconic_taxon its PLANT_GROUPS group, found up the tree."""
    if not tree or "taxon_id" not in df or "iconic_taxon" not in df:
        return df
    plant = df["iconic_taxon"].eq("Plantae") & df["taxon_id"].notna()
    if not plant.any():
        return df
    phylum = {p: g for g, ids in PLANT_GROUPS.items() for p in ids}

    def group(t: int) -> str:
        while t is not None and t not in phylum and t in tree:
            t = tree[t][0]
        return phylum.get(t, "Plantae")

    ids = df.loc[plant, "taxon_id"].astype(int)
    df = df.copy()
    df.loc[plant, "iconic_taxon"] = ids.map({t: group(t) for t in ids.unique()})
    return df


def taxa_table(df: pd.DataFrame, tree: dict[int, list] | None = None):
    """The taxa table, each record's row in it, the ranks the rows index, and whether every
    record taxon has its whole line of ancestors in the tree (False without a tree). The rows are
    uint16 with NO_TAXON for none, or uint32 with NO_TAXON_WIDE from 65,535 taxa on."""
    if "taxon_id" not in df or "taxon_name" not in df:
        return [], np.full(len(df), NO_TAXON, np.uint16), [], False
    common = df["common_name"] if "common_name" in df else pd.Series("", index=df.index)
    rank = df["rank"] if "rank" in df else pd.Series(None, index=df.index, dtype=object)
    t = pd.DataFrame(
        {"tid": df["taxon_id"], "latin": df["taxon_name"], "common": common, "rank": rank}
    ).dropna(subset=["tid"])
    table = t.drop_duplicates("tid").set_index("tid")
    table["n"] = t["tid"].value_counts()
    table = table.reset_index().sort_values(["n", "tid"], ascending=[False, True])
    wide = len(table) >= NO_TAXON
    pos = pd.Series(np.arange(len(table)), index=table["tid"].to_numpy())
    none, dt = (NO_TAXON_WIDE, np.uint32) if wide else (NO_TAXON, np.uint16)
    idx = df["taxon_id"].map(pos).fillna(none).to_numpy().astype(dt)

    def text(v) -> str:
        return str(v) if pd.notna(v) else ""

    rows = [
        [text(a), text(c), int(k), text(r)]
        for a, c, k, r in zip(
            table["latin"], table["common"], table["tid"], table["rank"], strict=True
        )
    ]
    complete = False
    if tree is not None:
        rows, complete = _with_ancestors(rows, tree)
        own = table["n"].tolist()
        for i, r in enumerate(rows):
            r.append(int(own[i]) if i < len(own) else 0)
    ranks = sorted({r[3] for r in rows if r[3]})
    at = {r: i for i, r in enumerate(ranks)}
    for r in rows:
        r[3] = at.get(r[3], NO_RANK)
    return rows, idx, ranks, complete


def _with_ancestors(rows: list[list], tree: dict[int, list]) -> tuple[list[list], bool]:
    """Append ancestor rows and give every row its parent's row (-1 for none)."""
    row = {r[2]: i for i, r in enumerate(rows)}
    extra: set[int] = set()
    complete = True
    for r in rows:
        p = r[2]
        # walk up until a taxon already placed, the root, or a gap in the tree
        while p is not None:
            if p not in tree:
                complete = False
                break
            p = tree[p][0]
            if p in row or p in extra:
                break
            if p is not None and p in tree:
                extra.add(p)
    for k in sorted(extra):
        row[k] = len(rows)
        _, latin, common, rank = tree[k]
        rows.append([latin, common, k, rank])
    for r in rows:
        p = tree[r[2]][0] if r[2] in tree else None
        r.append(row.get(p, -1) if p is not None else -1)
    return rows, complete


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fill the taxon tree cache for a pool's taxa.")
    ap.add_argument(
        "--pool",
        required=True,
        type=Path,
        action="append",
        help="parquet with taxon_id; repeatable",
    )
    ap.add_argument("--tree", required=True, type=Path, help="JSON cache, created if missing")
    ap.add_argument("--sleep", type=float, default=SLEEP, help="seconds between requests")
    ap.add_argument("--fr", type=Path, help="JSON cache of French common names, created if missing")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    ids = pd.concat([pd.read_parquet(p, columns=["taxon_id"])["taxon_id"] for p in a.pool])
    ids = ids.dropna().astype(int)
    tree = load_tree(a.tree)
    try:
        added = update_tree(tree, ids.unique(), sleep=a.sleep)
    finally:
        save_tree(tree, a.tree)
    lacking = len(set(ids) - set(tree)) + len(missing_ancestors(tree))
    log.info("tree holds %d taxa, %d new; %d still missing", len(tree), added, lacking)
    if a.fr:
        fr = load_fr(a.fr)
        try:
            asked = update_fr(fr, set(tree) | set(ids))
        finally:
            save_fr(fr, a.fr)
        log.info("French names: %d taxa, %d asked", len(fr), asked)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def fr_names(rows: list[list], fr: dict[int, str]) -> dict[str, str]:
    """{taxon id: French name} for the taxa rows whose French name is there and not the English."""
    return {
        str(r[2]): fr[r[2]]
        for r in rows
        if fr.get(r[2]) and fr[r[2]].casefold() != str(r[1]).casefold()
    }
