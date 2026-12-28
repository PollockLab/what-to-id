"""1 km species distribution models (habitat suitability 0-99 % and optional 4-model agreement)
matched to the map's taxa so the range popover and map overlay can query them by slug.

Supports two manifest formats:
1. The openbiodiversity.ca species catalog (`sdm-species.json`, a JSON list of
   `{"slug", "sci", ...}` entries covering North American plants and vertebrates in
   `SDM_1km_fractional`), which ships both suitability and 4-model agreement COGs.
2. The legacy ECCC vertebrate manifest (a JSON dict mapping slug to
   `{"Species": [latin], "IUCN.Synonoms": ["Name a~Name b" or None], "files": [...]}`).
"""

from __future__ import annotations

import json
from pathlib import Path

import requests

from what_to_id.inat import TIMEOUT

BASE = (
    "https://object-arbutus.alliancecan.ca/swift/v1/4903c6264e0c4191a74a54c93b6fe1d9"
    "/def-pollock-eckert/vertebrates_NA/ECCC_2026"
)
COG = "{slug}_sdm-ensemble-clipped_1km_na_1980-2010_sett1.tif"

FRACTIONAL_BASE = (
    "https://object-arbutus.alliancecan.ca/swift/v1/248dbfc7910f4bda8e2b6b034b580f1f"
    "/eckert-pollock-sdms/SDM_1km_fractional/viewer"
)
FRACTIONAL_COG = "{slug}/{slug}_sdm-ensemble-clipped_1km_1981-2010_v1.tif"
FRACTIONAL_UNC = "{slug}/{slug}_sdm-ensemble-uncertainty-clipped_1km_1981-2010_v1.tif?v=2026-12-09"


def load(src: str | Path) -> dict | list:
    """The manifest from a URL or a local file."""
    if str(src).startswith(("http://", "https://")):
        r = requests.get(str(src), timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()
    return json.loads(Path(src).read_text())


def _key(name: str) -> str:
    return name.strip().lower()


def match(manifest: dict | list, names: list[str | None]) -> dict[int, str]:
    """Taxa-table index -> slug, by latin name against each slug's species and synonyms.

    A name two slugs claim goes to the one whose species it is, or to none."""
    own: dict[str, str] = {}
    seen: dict[str, set[str]] = {}
    if isinstance(manifest, list):
        for item in manifest:
            slug = (item.get("slug") or "").strip()
            sp = _key(item.get("sci") or "")
            if not slug or not sp:
                continue
            own[sp] = slug
            seen.setdefault(sp, set()).add(slug)
            for s in item.get("synonyms") or ():
                if s and s.strip():
                    seen.setdefault(_key(s), set()).add(slug)
    else:
        for slug, v in manifest.items():
            sp = _key(v["Species"][0])
            own[sp] = slug
            syn = (v.get("IUCN.Synonoms") or [None])[0] or ""
            for s in [sp, *syn.split("~")]:
                if s.strip():
                    seen.setdefault(_key(s), set()).add(slug)
    out = {}
    for i, name in enumerate(names):
        k = _key(name or "")
        slugs = seen.get(k, ())
        if len(slugs) == 1:
            out[i] = next(iter(slugs))
        elif k in own:
            out[i] = own[k]
    return out


def sdm_meta(src: str | Path, names: list[str | None]) -> dict:
    """META.sdm: the COG URL(s) with a {slug} placeholder, and each matched taxon's slug.

    List catalogs (`sdm-species.json`) point at `FRACTIONAL_BASE` with both suitability (`cog`)
    and 4-model agreement (`unc`). Dict manifests point at the manifest's folder (or `BASE`
    for a local copy)."""
    manifest = load(src)
    taxa = match(manifest, names)
    if isinstance(manifest, list):
        return {
            "cog": f"{FRACTIONAL_BASE}/{FRACTIONAL_COG}",
            "unc": f"{FRACTIONAL_BASE}/{FRACTIONAL_UNC}",
            "taxa": {str(i): slug for i, slug in taxa.items()},
        }
    s = str(src)
    base = s.rsplit("/", 1)[0] if s.startswith(("http://", "https://")) else BASE
    return {"cog": f"{base}/{COG}", "taxa": {str(i): slug for i, slug in taxa.items()}}
