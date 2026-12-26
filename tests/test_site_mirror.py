"""Only the national map's large data files go to the mirror; the pages name it after the upload."""

import hashlib
import json
import sys
import types
from collections import namedtuple
from pathlib import Path

import pytest

from what_to_id import site_files, site_mirror

ROOT = Path(__file__).parents[1]
BIG = b"x" * site_mirror.MIN_BYTES
Add = namedtuple("Add", "name source")
Delete = namedtuple("Delete", "name")
PAGE = f"<script>var M={site_mirror.OFF};</script>"


class Api:
    def __init__(self, there=(), fail=False):
        self.there, self.fail, self.calls = list(there), fail, []

    def create_repo(self, repo, **kw):
        self.calls.append(("create", repo))

    def list_repo_files(self, repo, **kw):
        return self.there

    def create_commit(self, repo, ops, **kw):
        if self.fail:
            raise OSError("no upload")
        self.calls.append(("commit", ops))

    def super_squash_history(self, repo, **kw):
        self.calls.append(("squash", repo))


@pytest.fixture
def hub(monkeypatch):
    def use(api):
        names = {"CommitOperationAdd": Add, "CommitOperationDelete": Delete, "HfApi": lambda: api}
        monkeypatch.setitem(sys.modules, "huggingface_hub", types.SimpleNamespace(**names))
        return api

    return use


@pytest.fixture
def site(tmp_path):
    """A finished site: this build's files, the last deploy's, and all that must stay off it."""
    names = {
        "shard": site_files.hashed("pool-1.bin", BIG),
        "rows": site_files.hashed("pool-rows-prov.bin", BIG),
        "search": site_files.hashed("search-prov.bin", BIG),
        "small": site_files.hashed("pool-levels-fit.bin", b"x"),
        "study": site_files.hashed("study.json", BIG),
    }
    kept = "pool-1.0123456789ab.bin"
    others = ("study.json", "build-0123456789ab.json", "build-1.0123456789ab.bin", "pool-1.bin")
    more = ("pollination.0123456789ab.bin", "pool-1.0123456789ab.json", "study.0123456789ab.bin")
    for name in [*names.values(), kept, *others, *more]:
        (tmp_path / name).write_bytes(b"x" if name == names["small"] else BIG)
    (tmp_path / "bc").mkdir()
    (tmp_path / "bc" / names["shard"]).write_bytes(BIG)
    for page in ("index.html", "map.html", "bc/index.html"):
        (tmp_path / page).write_text(PAGE)
    (tmp_path / "terms.html").write_text("no data")
    files = {k: v for k, v in names.items() if k != "shard"}
    meta = {"shards": [{"file": names["shard"]}], "taxa": names["small"], "files": files}
    site_files.write_meta(tmp_path, meta)
    return tmp_path, names, kept


def run(site, repo="me/data"):
    return site_mirror.main(["--site", str(site), "--repo", repo])


def test_only_the_named_large_files_are_uploaded_and_the_unused_ones_dropped(site, hub):
    root, names, kept = site
    want = {names["shard"], names["rows"], names["search"], kept}
    gone = "pool-2.aaaaaaaaaaaa.bin"
    api = hub(Api([kept, gone, "README.md", ".gitattributes"]))
    assert run(root) == 0
    (_, ops) = api.calls[1]
    assert {o.name for o in ops if isinstance(o, Add)} == want - {kept}
    assert [o.name for o in ops if isinstance(o, Delete)] == [gone]
    assert [c[0] for c in api.calls] == ["create", "commit", "squash"]
    # a second run of the same build has nothing to send
    api = hub(Api([*want, "README.md"]))
    assert run(root) == 0 and [c[0] for c in api.calls] == ["create"]


def test_the_root_pages_name_the_mirror_and_this_builds_hashes(site, hub):
    root, names, _ = site
    hub(Api())
    run(root)
    value = json.loads((root / "index.html").read_text().split("M=")[1].split(";<")[0])
    assert value["base"] == "https://huggingface.co/datasets/me/data/resolve/main/"
    assert value["sha"] == [hashlib.sha256(BIG).hexdigest()] * 3  # not the last deploy's file
    assert (root / "map.html").read_text() == (root / "index.html").read_text()
    assert (root / "bc/index.html").read_text() == PAGE
    assert (root / "terms.html").read_text() == "no data"


def test_a_failed_upload_leaves_the_pages_on_the_site_alone(site, hub):
    root, *_ = site
    hub(Api(fail=True))
    with pytest.raises(OSError):
        run(root)
    assert (root / "index.html").read_text() == PAGE


def test_the_step_is_off_by_default_cannot_stop_a_deploy_and_runs_on_the_finished_site():
    yaml = pytest.importorskip("yaml")
    steps = yaml.safe_load((ROOT / ".github/workflows/map.yml").read_text())["jobs"]["refresh"][
        "steps"
    ]
    at = [i for i, s in enumerate(steps) if "site_mirror" in s.get("run", "")]
    assert len(at) == 1
    step = steps[at[0]]
    assert "vars.DATA_MIRROR != ''" in step["if"] and step["continue-on-error"] is True
    keep = max(i for i, s in enumerate(steps) if s.get("name") == "Keep the live site's data files")
    pack = next(i for i, s in enumerate(steps) if "upload-pages-artifact" in s.get("uses", ""))
    assert keep < at[0] < pack
