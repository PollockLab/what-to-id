"""Shared synthetic fixtures: a 3-cell webapp dir and a pool generator."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from what_to_id import embeddings_page, page_map

# The browser tests answer unpkg with stand-ins, which the real hashes would block: an empty hash
# checks nothing. test_script_hashes.py puts them back.
SRI = {
    (m.__name__.split(".")[-1], k): vars(m)[k]
    for m in (page_map, embeddings_page)
    for k in vars(m)
    if k.endswith("_SRI")
}
for _module, _name in SRI:
    setattr({"page_map": page_map, "embeddings_page": embeddings_page}[_module], _name, "")

# [lat, lon, discover, conservation, env, staleness, urgency, travel_min, n_train]
CELLS = [
    [49.0, -123.0, 0.5, 0.0, 0.1, 0.5, 0.0, 10.0, 3],
    [49.0, -122.5, 0.9, 0.2, 0.3, 0.9, 0.1, 20.0, 5],
    [49.5, -123.0, 0.0, 0.0, 0.0, 0.0, 0.0, 30.0, 0],
]
GROUPS = ["Aves", "Insecta", "Plantae"]


def write_webapp(tmp: Path, groups=("Aves", "All_biodiversity"), cells=CELLS) -> Path:
    d = tmp / "ca"
    d.mkdir(parents=True, exist_ok=True)
    for g in groups:
        (d / f"webapp_data_{g}.json").write_text(json.dumps({g: cells}))
    return d


@pytest.fixture
def webapp_dir(tmp_path: Path) -> Path:
    return write_webapp(tmp_path)


def make_pool(n: int = 200, seed: int = 1, groups=GROUPS, n_users: int = 20) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    t0 = pd.Timestamp("2026-08-01", tz="UTC")
    created = t0 + pd.to_timedelta(rng.integers(0, 30 * 86400, n), unit="s")
    lat = 49.0 + rng.uniform(-0.05, 0.05, n)
    lon = np.where(rng.random(n) < 0.5, -123.0, -122.5) + rng.uniform(-0.05, 0.05, n)
    return pd.DataFrame(
        {
            "id": np.arange(1000, 1000 + n, dtype="int64"),
            "created_at": [t.isoformat() for t in created],
            "observed_on": [t.date().isoformat() for t in created],
            "lat": lat,
            "lon": lon,
            "iconic_taxon": rng.choice(groups, n),
            "taxon_id": pd.array(rng.integers(1, 500, n), dtype="Int64"),
            "taxon_name": ["Taxon"] * n,
            "rank": ["genus"] * n,
            "user_id": pd.array(rng.integers(1, n_users + 1, n), dtype="Int64"),
            "ident_count": np.zeros(n, dtype="int64"),
            "agree": np.zeros(n, dtype="int64"),
            "photo_url": [f"https://example.org/{i}.jpg" for i in range(n)],
        }
    )


@pytest.fixture
def pool() -> pd.DataFrame:
    return make_pool()


def _no_inat_results(route):
    route.fulfill(json={"results": []}, headers={"access-control-allow-origin": "*"})


@pytest.fixture(scope="session")
def _browser_pool():
    """Session-scoped Playwright + Chromium pool keyed by `(args, stub_inat)`.

    Playwright's sync API allows only one active event loop per thread, so every browser fixture
    shares this single `sync_playwright()` instance and reuses launched Chromium processes.
    """
    import os

    pw_box: list[object] = []
    cache: dict[tuple[tuple[str, ...], bool], object] = {}

    def get(args: tuple[str, ...] = (), stub_inat: bool = False):
        key = (tuple(args), stub_inat)
        if key in cache:
            return cache[key]
        required = os.environ.get("WHAT_TO_ID_REQUIRE_BROWSER") == "1"
        if not pw_box:
            api = __import__("playwright.sync_api").sync_api if required else None
            if not required:
                api = pytest.importorskip("playwright.sync_api")
            pw_box.append(api.sync_playwright().start())
        try:
            instance = (
                pw_box[0].chromium.launch(args=list(args)) if args else pw_box[0].chromium.launch()
            )
        except Exception as error:
            if required:
                pytest.fail(f"Required Chromium unavailable: {error}")
            pytest.skip(f"Chromium unavailable: {error}")
        if stub_inat:
            new_page = instance.new_page

            def stubbed(**options):
                page = new_page(**options)
                page.route("https://api.inaturalist.org/**", _no_inat_results)
                return page

            instance.new_page = stubbed
        cache[key] = instance
        return instance

    yield get
    try:
        for instance in cache.values():
            instance.close()
    finally:
        if pw_box:
            pw_box[0].stop()


@pytest.fixture(scope="module")
def browser(_browser_pool):
    instance = _browser_pool()
    yield instance
    for ctx in list(instance.contexts):
        ctx.close()
