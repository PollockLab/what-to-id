"""Precomputed text vectors for taxon-name queries, so the page answers them without the text model.

    python -m what_to_id.atlas_taxa build --pool pool.parquet --index DIR [--snapshot DIR]
    python -m what_to_id.atlas_taxa renames --names renames.tsv --index DIR [--snapshot DIR]
    python -m what_to_id.atlas_taxa aliases --names french.tsv --index DIR

Embeds ``a photo of <scientific name>`` for every distinct scientific name in the pool with the
torch fp32 text tower and writes two versioned files into the index directory:
``taxa-<sha12>.tsv.gz`` (one ``scientific<TAB>common`` line per row) and ``taxa-<sha12>.f16``
(rows x dims float16, same row order, so a browser can HTTP-Range one 2 KB vector). The manifest
gains an optional ``taxa`` entry; the layout version stays 1. Common names share the row of their
scientific name (a second row would double the file for a text the model knows less well); a
common name used by several scientific names is ambiguous and is left to the text model.

``renames`` adds the species whose name changed (``current<TAB>older`` lines). The text model was
trained on labels that often carry the older name, so the current name alone finds few of their
photos. Each gets one vector, the mean of both names' vectors, in ``renames-<sha12>`` files under a
manifest entry of its own: the ``taxa`` files also feed the level scores, which must not change.
Run it again after ``build``, which leaves an existing ``renames`` entry as it is.

``aliases`` adds names in another language (``taxon<TAB>name`` lines), which the text model does not
know: they point to the taxon, so its own vector answers and nothing is embedded.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import logging
import re
import time
import unicodedata
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import numpy as np

from .atlas_index_io import read_manifest, write_array, write_manifest

log = logging.getLogger("what_to_id")

PROMPT = "a photo of {}"
DEFAULT_SNAPSHOT = Path.home() / ".cache" / "what-to-id" / "bioclip-2.5"
BATCH = 64
Embed = Callable[[list[str]], np.ndarray]


def taxa_table(pool: str | Path) -> list[tuple[str, str]]:
    """Distinct (scientific, common) pairs from the pool, sorted by lower-cased scientific name."""
    import pandas as pd

    df = pd.read_parquet(pool, columns=["taxon_name", "common_name"])
    df = df.dropna(subset=["taxon_name"])
    df["taxon_name"] = df["taxon_name"].str.split().str.join(" ")
    df = df[df["taxon_name"] != ""]
    df["common_name"] = df["common_name"].fillna("").str.split().str.join(" ")
    # one row per lower-cased scientific name, keeping its first non-empty common name
    df = df.assign(_key=df["taxon_name"].str.lower(), _empty=df["common_name"] == "")
    df = df.sort_values(["_key", "_empty", "common_name"]).drop_duplicates("_key")
    return list(zip(df["taxon_name"], df["common_name"], strict=True))


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _names_blob(table: list[tuple[str, ...]]) -> bytes:
    text = "".join("\t".join(row) + "\n" for row in table)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:  # mtime 0: same table, same bytes
        gz.write(text.encode())
    return buf.getvalue()


def _embed_units(embed: Embed, prompts: list[str], dims: int) -> np.ndarray:
    vectors = np.asarray(embed(prompts), dtype=np.float32)
    if vectors.shape != (len(prompts), dims):
        raise ValueError(f"embedder gave {vectors.shape}, expected {(len(prompts), dims)}")
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if not np.all(norms > 0) or not np.all(np.isfinite(norms)):
        raise ValueError("embedder returned zero-length or non-finite rows")
    return vectors / norms


def _write_table(base: Path, kind: str, table: list[tuple[str, ...]], vectors: np.ndarray) -> dict:
    """Write ``<kind>-<sha12>`` names and vectors into ``base``; return their file names."""
    tmp = base / f"{kind}.f16.tmp"
    write_array(tmp, vectors, "<f2")
    vec_name = f"{kind}-{_digest(tmp)}.f16"
    tmp.replace(base / vec_name)
    blob = _names_blob(table)
    names_name = f"{kind}-{hashlib.sha256(blob).hexdigest()[:12]}.tsv.gz"
    (base / names_name).write_bytes(blob)
    return {"names": names_name, "vectors": vec_name}


def _register(base: Path, manifest: dict, kind: str, entry: dict) -> None:
    for old in (manifest.get(kind) or {}).values():  # files the new manifest no longer names
        if isinstance(old, str) and old not in entry.values() and (base / old).is_file():
            (base / old).unlink()
    manifest[kind] = entry
    write_manifest(base, manifest)


def torch_embed(snapshot: Path) -> Embed:
    """Unit-norm fp32 text embeddings from the pinned snapshot, on MPS when available else CPU."""
    import torch

    from .atlas_text_encoder import load_model, text_tower

    model, tokenizer = load_model(snapshot)
    tower = text_tower(model)
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    tower.to(device)

    def embed(prompts: list[str]) -> np.ndarray:
        out = []
        with torch.inference_mode():
            for lo in range(0, len(prompts), BATCH):
                tokens = tokenizer(prompts[lo : lo + BATCH]).to(device)
                out.append(tower(tokens).float().cpu().numpy())
        return np.vstack(out)

    return embed


def build(pool: str | Path, index: str | Path, embed: Embed) -> dict:
    """Write the taxa files into ``index`` and register them in its manifest; return the entry."""
    manifest = read_manifest(index)
    table = taxa_table(pool)
    if not table:
        raise ValueError(f"{pool} has no taxon_name values")
    prompts = [PROMPT.format(sci) for sci, _ in table]
    dims = manifest["dims"]
    t0 = time.time()
    vectors = _embed_units(embed, prompts, dims)
    base = Path(index)
    entry = {
        **_write_table(base, "taxa", table, vectors),
        "count": len(table),
        "dims": dims,
        "prompt": PROMPT,
    }
    _register(base, manifest, "taxa", entry)
    log.info("embedded %d taxa in %.0fs", len(table), time.time() - t0)
    return entry


def renames(names: str | Path, index: str | Path, embed: Embed) -> dict:
    """Write the renames files for the ``current<TAB>older`` lines of ``names``; return the entry.

    A current name the index does not list is skipped, and so is an older name that is itself a
    listed taxon: that one is another species in use, not a rename.
    """
    base, manifest = Path(index), read_manifest(index)
    taxa, dims = manifest["taxa"], manifest["dims"]
    lines = gzip.decompress((base / taxa["names"]).read_bytes()).decode().splitlines()
    listed = [tuple(line.split("\t")) for line in lines]
    row = {sci.lower(): i for i, (sci, _) in enumerate(listed)}
    uses = Counter(name for pair in listed for name in {n.lower() for n in pair})
    pairs = [line.split("\t") for line in Path(names).read_text().splitlines()]
    for n, pair in enumerate(pairs, 1):
        if len(pair) != 2 or not all(pair) or any(name != name.strip() for name in pair):
            raise ValueError(f"{names}:{n} is not a current<TAB>older line")
    pairs = [(row[a.lower()], b) for a, b in pairs if a.lower() in row and b.lower() not in row]
    if not pairs:
        raise ValueError(f"{names} renames no taxon of {index}")
    if len({i for i, _ in pairs}) < len(pairs):
        raise ValueError(f"{names} lists a current name twice")
    all_taxa = np.memmap(base / taxa["vectors"], "<f2", "r", shape=(len(listed), dims))
    current = all_taxa[[i for i, _ in pairs]].astype(np.float32)
    current /= np.linalg.norm(current, axis=1, keepdims=True)
    vectors = current + _embed_units(embed, [PROMPT.format(older) for _, older in pairs], dims)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    # The page asks this table first, also by plural and singular: leave out a common name when it,
    # or one of those forms, is another taxon's name.
    table = []
    for i, older in pairs:
        sci, common = listed[i]
        c = common.lower()
        taken = uses[c] > 1 or uses[c + "s"] or (c.endswith("s") and uses[c[:-1]])
        table.append((sci, older, "" if taken else common))
    entry = {**_write_table(base, "renames", table, vectors), "count": len(table), "dims": dims}
    _register(base, manifest, "renames", entry)
    return entry


def fold(name: str) -> str:
    """``name`` as the page folds a typed one: no case, accents, hyphens or apostrophes."""
    text = unicodedata.normalize("NFD", name.lower().replace("œ", "oe").replace("æ", "ae"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", text))


def aliases(names: str | Path, index: str | Path) -> dict:
    """Write the table of further names, French or English, from ``taxon<TAB>name`` lines, first
    name first.

    It holds no vectors: the page asks it last and searches with the taxon's own vector. A name of
    several taxa goes to the only one that lists it first, else to none; so does a listed taxon's
    own name, which stays with that taxon. A name on several listed rows, a species and its own
    subspecies say, gets no answer from the page's first table: here it may go to one of them.
    """
    base, manifest = Path(index), read_manifest(index)
    lines = gzip.decompress((base / manifest["taxa"]["names"]).read_bytes()).decode().splitlines()
    listed = {line.split("\t")[0].lower(): line.split("\t")[0] for line in lines}
    taken: dict[str, set[str]] = {}
    for line in lines:
        for name in line.split("\t"):
            taken.setdefault(fold(name).removesuffix("s"), set()).add(line.split("\t")[0])
    own: dict[str, list[str]] = {}
    for n, line in enumerate(Path(names).read_text().splitlines(), 1):
        pair = line.split("\t")
        if len(pair) != 2 or not all(pair):
            raise ValueError(f"{names}:{n} is not a taxon<TAB>name line")
        taxon, name = listed.get(pair[0].lower()), fold(pair[1])
        if taxon and name and name not in own.setdefault(taxon, []):
            own[taxon].append(name)
    # The page also tries a name's plural and singular, so two that differ by a last s are one name.
    first: dict[str, set[str]] = {}
    every: dict[str, set[str]] = {}
    for taxon, theirs in own.items():
        for i, name in enumerate(theirs):
            every.setdefault(name.removesuffix("s"), set()).add(taxon)
            if i == 0:
                first.setdefault(name.removesuffix("s"), set()).add(taxon)
    table = []
    for taxon, theirs in sorted(own.items()):
        keys = [(name, name.removesuffix("s")) for name in theirs]
        kept = [
            name
            for name, key in keys
            if (first.get(key) or every[key]) == {taxon} and taxon in taken.get(key, {taxon})
        ]
        if kept:
            table.append((taxon, *kept))
    if not table:
        raise ValueError(f"{names} names no taxon of {index}")
    blob = _names_blob(table)
    name = f"aliases-{hashlib.sha256(blob).hexdigest()[:12]}.tsv.gz"
    (base / name).write_bytes(blob)
    entry = {"names": name, "count": len(table)}
    _register(base, manifest, "aliases", entry)
    return entry


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m what_to_id.atlas_taxa", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="embed every pool taxon into the index directory")
    b.add_argument("--pool", type=Path, required=True, help="pool parquet with taxon_name")
    b.add_argument("--index", type=Path, required=True, help="index directory with manifest.json")
    b.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT, help="BioCLIP 2.5 snapshot")
    r = sub.add_parser("renames", help="add the species whose name changed to the index directory")
    r.add_argument("--names", type=Path, required=True, help="current<TAB>older lines")
    r.add_argument("--index", type=Path, required=True, help="index directory with its taxa files")
    r.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT, help="BioCLIP 2.5 snapshot")
    o = sub.add_parser("aliases", help="add further names, other languages too, no model needed")
    o.add_argument(
        "--names", type=Path, required=True, help="taxon<TAB>name lines, first name first"
    )
    o.add_argument("--index", type=Path, required=True, help="index directory with its taxa names")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.cmd == "aliases":
        entry = aliases(args.names, args.index)
    elif args.cmd == "renames":
        entry = renames(args.names, args.index, torch_embed(args.snapshot))
    else:
        entry = build(args.pool, args.index, torch_embed(args.snapshot))
    print(entry)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
