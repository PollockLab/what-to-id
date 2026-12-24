"""The site's layout (scripts/site_flip.sh): the BC build under bc/, the Canada page at the root,
every address that was live before the move still answering, and the deploy after the move
finding the last deploy's files wherever they are."""

import functools
import http.server
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "site_flip.sh"
# every page that answered 200 on https://id.openbiodiversity.ca on 2026-12-18, before the move
OLD = (
    *("index.html", "identify.html", "explore.html", "map.html", "tree.html", "embeddings.html"),
    *("search.html", "confusion.html", "food-web.html", "pollination.html", "leaderboard.html"),
    *("terms.html", "split.html", "levels.html", "eating.html", "study.html"),
    *("canada/index.html", "canada/identify.html"),
)
KEEPS = "location.replace('{}'+location.search+location.hash)"
META = 'var META={"shards":[{"file":"pool-1.aaa.bin"}],"taxa":"pool-taxa.bbb.bin"};var BASEMAPS='
DATA = ("pool-1.aaa.bin", "pool-taxa.bbb.bin", "pollination.json")


def flip(*args, check=True):
    env = {**os.environ, "PYTHON": sys.executable}
    return subprocess.run([SCRIPT, *map(str, args)], env=env, check=check).returncode


def bc_build(site: Path, tag: str = "old") -> Path:
    """A BC build as map.yml leaves it before the move: its pages and data files in one folder."""
    site.mkdir()
    for name in OLD:
        if "/" not in name:
            (site / name).write_text(f"<title>BC {name}</title>")
    (site / "map.html").write_text(META)
    for name in DATA:
        (site / name).write_text(f"{tag} {name}")
    return site


def national(site: Path) -> None:
    (site / "identify.html").write_text("<title>Canada</title>")
    (site / "index.html").write_text("<title>Canada</title>")


def land(site: Path, name: str) -> str:
    """The page an old address ends on, following redirect pages that keep the query and hash."""
    page = site / name
    for _ in range(3):
        assert page.is_file(), f"{name}: no {page.relative_to(site)}"
        to = re.search(r"location\.replace\('([^']+)'", page.read_text(errors="replace"))
        if not to or "bc/identify.html" in to[1] and "lvl=" in page.read_text():
            return page.relative_to(site).as_posix()  # a page (Canada's own old-link script aside)
        assert KEEPS.format(to[1]) in page.read_text(), f"{name} drops the query or the hash"
        page = (page.parent / to[1]).resolve()
        page = page / "index.html" if to[1].endswith("/") else page
    raise AssertionError(f"{name} redirects without end")


@pytest.mark.parametrize("canada", [True, False])
def test_every_old_address_answers_with_a_page_or_a_redirect_that_keeps_query_and_hash(
    tmp_path, canada
):
    site = bc_build(tmp_path / "_site")
    flip("move", site)
    assert sorted(p.name for p in site.iterdir()) == ["bc"] and (site / "bc" / DATA[0]).exists()
    if canada:
        national(site)
    flip("redirects", site)
    site = site.resolve()
    ends = {name: land(site, name) for name in OLD}
    home = "" if canada else "bc/"  # without the Canada page the root leads to BC, never a 404
    assert ends.pop("index.html") == home + "index.html"
    assert ends.pop("identify.html") == ends.pop("canada/identify.html") == home + "identify.html"
    assert ends.pop("canada/index.html") == home + "index.html"
    assert ends == {name: f"bc/{name}" for name in ends}  # no national version yet
    assert (site / "identify.html").read_text().startswith("<title>Canada") == canada
    assert not [p.name for p in site.iterdir() if p.suffix != ".html" and p.is_file()]
    assert flip("move", site, check=False) != 0  # a second move would nest bc/bc


def test_a_list_name_at_the_root_fails_the_build(tmp_path):
    site = bc_build(tmp_path / "_site")
    flip("move", site)
    (site / "identify.html").write_text("gap_first")
    assert flip("redirects", site, check=False) != 0


def test_the_search_pages_under_bc_may_say_similarity(tmp_path):
    site = bc_build(tmp_path / "_site")
    flip("move", site)
    (site / "bc" / "search.html").write_text("photo similarity")  # added after map.yml's own check
    flip("redirects", site)


def test_the_national_pollination_files_may_hold_a_place_that_says_surprise(tmp_path):
    site = bc_build(tmp_path / "_site")
    flip("move", site)
    (site / "pollination-obs.json").write_text('{"obs":[{"at":"Surprise Valley, SK"}]}')
    flip("redirects", site)  # pollination_leak_check.sh read it in canada-map


def test_a_failed_bc_fetch_leaves_no_canada_pollination_file(tmp_path, live):
    """map.yml's Add the Pollination data step as written; `live` finds only Canada's files."""
    yaml = pytest.importorskip("yaml")
    jobs = yaml.safe_load(SCRIPT.parents[1].joinpath(".github/workflows/map.yml").read_text())[
        "jobs"
    ]
    (step,) = (s for s in jobs["refresh"]["steps"] if s.get("name") == "Add the Pollination data")
    root, url = live
    root.mkdir()
    names = ("pollination.json", "pollination-metaweb.json", "pollination-obs.json")
    for name in names:
        (root / name).write_text('{"obs":[{"pv":"Quebec"}],"source":"GloBI, Canada"}')
    work = tmp_path / "work"
    (work / "_site").mkdir(parents=True)
    (work / "scripts").symlink_to(SCRIPT.parent)
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for name, body in (("gh", f"echo {url}"), ("python", "exit 1")):  # the BC fetch fails
        (stubs / name).write_text(f"#!/bin/sh\n{body}\n")
        (stubs / name).chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{stubs}:{os.environ['PATH']}",
        "FETCH": "false",
        "GITHUB_REPOSITORY": "o/r",
    }
    done = subprocess.run(
        ["bash", "-c", step["run"]], cwd=work, env=env, capture_output=True, text=True
    )
    assert done.returncode != 0 and "Canada's, not BC's" in done.stdout
    assert not [n for n in names if (work / "_site" / n).exists()]


def test_the_national_map_takes_its_pages_and_canada_keeps_answering_for_them(tmp_path):
    site = bc_build(tmp_path / "_site")
    flip("move", site)
    national(site)
    for name in ("map.html", "tree.html"):
        (site / name).write_text(f"<title>Canada {name}</title>")
    flip("redirects", site)
    for name in ("map.html", "tree.html"):
        assert land(site.resolve(), f"canada/{name}") == name  # not on to BC's
    assert land(site.resolve(), "tree.html") == "tree.html"
    assert land(site.resolve(), "explore.html") == "bc/explore.html"


def test_without_the_national_map_canada_has_no_map_or_tree_page(tmp_path):
    site = bc_build(tmp_path / "_site")
    flip("move", site)
    flip("redirects", site)
    assert sorted(p.name for p in (site / "canada").iterdir()) == ["identify.html", "index.html"]


@pytest.fixture
def live(tmp_path):
    """The last deploy, served: a folder the test fills, and its URL."""
    root = tmp_path / "live"
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield root, f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.mark.parametrize("deploy", ["first", "second"])
def test_the_deploys_after_the_move_find_the_last_deploys_files(tmp_path, live, deploy):
    """First: the live site still has BC at its root. Second: it has this layout."""
    pytest.importorskip("requests")
    root, url = live
    bc_build(root)
    if deploy == "second":
        flip("move", root)
        national(root)
        flip("redirects", root)
        assert "META" not in (root / "map.html").read_text()  # the root's map page is a redirect
    # the next build, as map.yml runs it: live data before the move, keep after the redirects
    site = tmp_path / "_site"
    site.mkdir()
    (site / "map.html").write_text(META.replace("aaa", "new"))
    (site / "pool-1.new.bin").write_text("new")
    assert flip("live", url + "/", site, "pollination.json") == 0
    assert flip("live", url, site, "pollination.json", "absent.json", check=False) != 0
    flip("move", site)
    national(site)
    flip("redirects", site)
    flip("keep", site, url + "/")
    bc = site / "bc"
    assert {p.name: p.read_text() for p in bc.iterdir() if p.suffix != ".html"} == {
        "pollination.json": "old pollination.json",
        "pool-1.new.bin": "new",
        "pool-1.aaa.bin": "old pool-1.aaa.bin",  # a page cached from the last deploy finds it
        "pool-taxa.bbb.bin": "old pool-taxa.bbb.bin",
    }
    assert not list(site.glob("*.bin")) and land(site.resolve(), "map.html") == "bc/map.html"


def test_the_national_map_at_the_root_keeps_the_live_roots_files(tmp_path, live):
    pytest.importorskip("requests")
    root, url = live
    root.mkdir()
    bc_build(root / "bc")
    (root / "map.html").write_text(META)  # the live root is already the national map
    (root / "pool-1.aaa.bin").write_text("old")
    (root / "pool-taxa.bbb.bin").write_text("old")
    site = tmp_path / "_site"
    site.mkdir()
    (site / "map.html").write_text(META.replace("aaa", "new"))
    (site / "map-meta.json").write_text("{}")
    (site / "pool-1.new.bin").write_text("new")
    flip("move", site)
    for name in ("map.html", "map-meta.json", "pool-1.new.bin"):
        shutil.move(site / "bc" / name, site / name)
    flip("keep", site, url + "/")
    assert (site / "pool-1.aaa.bin").read_text() == "old"  # the root's own, beside bc/'s


def test_the_gate_decides_where_the_pages_point(monkeypatch):
    from what_to_id import page_identify, page_nav

    monkeypatch.delenv("ROOT_IS_CANADA", raising=False)
    assert page_nav.bc_base() == "../"
    assert 'href="canada/identify.html"' in page_identify.render()  # BC links to the preview
    monkeypatch.setenv("ROOT_IS_CANADA", "true")
    assert page_nav.bc_base() == "bc/"
    bc = page_identify.render()
    assert 'href="../identify.html"' in bc and 'href="canada/identify.html"' not in bc
    assert ">Canada (preview)</a>" not in bc and ">Canada</a>" in bc  # the root is no preview
    assert "location.replace('bc/" not in bc and "(BC)" not in bc
    monkeypatch.setattr(page_identify, "PLACE_ID", 6712)
    ca = page_identify.render(has_map=False)
    # with no map every filter goes to BC, with one the level tabs alone, with levels nothing
    assert page_identify.old_links(False, True) in ca and "taxa" in ca.split("<title>")[0]
    ca_map = page_identify.render(levelled=False).split("<title>")[0]
    assert "lvl=[1-5]" in ca_map and "taxa" not in ca_map
    assert page_identify.old_links(True, True) == ""
    assert 'href="bc/identify.html"' not in ca  # BC is a province pick in Where, not a link
    assert ca.count(" (BC)</a></li>") == 1 and 'href="../' not in ca
    # the pages built for Canada too stay beside it, unlabelled
    for page in page_nav.NATIONAL_PAGES:
        assert f'href="{page}' in ca and f'href="bc/{page}' not in ca
