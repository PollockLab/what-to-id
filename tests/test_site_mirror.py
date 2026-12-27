"""Only the national map's large data files go to the mirror; the pages name it after the upload."""

import gzip
import hashlib
import json
import random
import sys
import types
import zlib
from collections import namedtuple
from pathlib import Path

import pytest

from what_to_id import site_files, site_mirror, site_patch

ROOT = Path(__file__).parents[1]
BIG = gzip.compress(random.Random(0).randbytes(site_mirror.MIN_BYTES), mtime=0)
Add = namedtuple("Add", "name source")
Delete = namedtuple("Delete", "name")
File = namedtuple("File", "path size")
PAGE = f"<script>var M={site_mirror.OFF};</script>"


class Api:
    def __init__(self, there=(), fail=False):
        self.there, self.fail, self.calls = list(there), fail, []

    def create_repo(self, repo, **kw):
        self.calls.append(("create", repo))

    def list_repo_tree(self, repo, **kw):
        return [n if isinstance(n, File) else File(n, 1) for n in self.there]

    def hf_hub_download(self, repo, name, **kw):
        path = self.dir / name
        path.write_bytes(self.blobs[name])
        return str(path)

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
    added = {o.name for o in ops if isinstance(o, Add)} - {site_mirror.VERSIONS}
    (link,) = added - want
    assert added == want - {kept} | {link}
    assert link.startswith(f"pool-1.0123456789ab.{names['shard'].split('.')[1]}.")
    assert [o.name for o in ops if isinstance(o, Delete)] == [gone]
    assert [c[0] for c in api.calls] == ["create", "commit", "squash"]
    # a second run of the same build has nothing to send
    api = hub(Api([*want, link, "README.md"]))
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


def build(root, api, hub, live, now):
    """One deploy of a site with one large file, over the ``live`` one; what its pages say."""
    root.mkdir()
    packed = [gzip.compress(b, mtime=0) for b in (live, now)]
    names = [site_files.hashed("pool-1.bin", p) for p in packed]
    for name, blob in zip(names, packed, strict=True):
        (root / name).write_bytes(blob)
    (root / "index.html").write_text(PAGE)
    site_files.write_meta(root, {"shards": [{"file": names[1]}], "taxa": names[1]})
    hub(api)
    assert run(root) == 0
    commit = api.calls[-2][1] if api.calls[-1][0] == "squash" else []
    for op in commit:  # the mirror after the commit
        api.there = [f for f in api.there if f.path != op.name]
        if isinstance(op, Add):
            blob = op.source if isinstance(op.source, bytes) else Path(op.source).read_bytes()
            api.there.append(File(op.name, len(blob)))
            api.blobs[op.name] = blob
    value = json.loads((root / "index.html").read_text().split("M=")[1].split(";<")[0])
    for was, link in value["next"].items():  # what a page asks for is there and is what it says
        to, sha = link.split(".")
        assert hashlib.sha256(api.blobs[f"pool-1.{was}.{link}.bin"]).hexdigest() == sha
        value["next"][was] = to
    # nothing else is left there but whole files, no patch the pages do not name
    left = [m for f in api.there if (m := site_mirror.PATCH.fullmatch(f.path))]
    assert {m[2]: m[4] for m in left} == value["next"]
    return value, *[n.split(".")[1] for n in names]


@pytest.fixture
def mirror(tmp_path):
    api = Api()
    api.blobs, api.dir = {}, tmp_path
    return api


def test_each_recent_version_has_one_patch_to_this_builds(tmp_path, hub, mirror):
    rnd = random.Random(1)
    v = [rnd.randbytes(1_200_000)]
    for _ in range(
        5
    ):  # the same third of the file each time: one after the other they would add up
        v.append(v[-1][:500] + rnd.randbytes(400_000) + v[-1][400_500:])
    said, a, b = build(tmp_path / "1", mirror, hub, v[0], v[1])
    assert said["next"] == {a: b} and said["raw"] == {b: hashlib.sha256(v[1]).hexdigest()}
    said, _, c = build(tmp_path / "2", mirror, hub, v[1], v[2])
    assert said["next"] == {a: c, b: c} and said["raw"] == {c: hashlib.sha256(v[2]).hexdigest()}
    (patch,) = (x for n, x in mirror.blobs.items() if n.startswith(f"pool-1.{a}.{c}."))
    assert site_patch.apply(v[0], patch) == v[2]
    said, _, d = build(tmp_path / "3", mirror, hub, v[2], v[3])
    assert said["next"] == {a: d, b: d, c: d}
    # the first is now too old: its patch goes and so does its file
    said, _, e = build(tmp_path / "4", mirror, hub, v[3], v[4])
    assert said["next"] == {b: e, c: e, d: e}
    whole = {f.path.split(".")[1] for f in mirror.there if site_mirror.ALLOWED.fullmatch(f.path)}
    assert whole == {b, c, d, e}
    # the same build again makes nothing, and back to an earlier version there is no loop
    n = len(mirror.calls)
    said, *_ = build(tmp_path / "5", mirror, hub, v[4], v[4])
    assert said["next"] == {b: e, c: e, d: e}
    assert [c[0] for c in mirror.calls[n:]] == ["create"]
    said, _, back = build(tmp_path / "6", mirror, hub, v[4], v[2])
    assert back == c and said["next"] == {e: c, d: c, b: c}


def test_out_of_time_the_oldest_versions_have_no_patch(tmp_path, hub, mirror, monkeypatch):
    v = random.Random(4).randbytes(1_200_000)
    _, a, b = build(tmp_path / "1", mirror, hub, v, v[1:])
    clock = iter([0, 0, site_mirror.BUDGET + 1])
    monkeypatch.setattr(site_mirror.time, "monotonic", lambda: next(clock))
    said, _, c = build(tmp_path / "2", mirror, hub, v[1:], v[2:])
    assert said["next"] == {b: c}


def test_an_unreadable_list_of_versions_costs_the_patches_only(tmp_path, hub, mirror):
    v = random.Random(5).randbytes(1_200_000)
    build(tmp_path / "1", mirror, hub, v, v[1:])
    mirror.blobs[site_mirror.VERSIONS] = b"{"
    said, *_ = build(tmp_path / "2", mirror, hub, v[1:], v[2:])
    assert said["next"] == {} and len(said["sha"]) == 1
    said, b, c = build(tmp_path / "3", mirror, hub, v[2:], v[3:])  # and the next build has them
    assert said["next"] == {b: c}


def test_a_file_that_changed_too_much_has_no_patch(tmp_path, hub, mirror):
    rnd, api = random.Random(2), mirror
    said, *_ = build(tmp_path / "1", api, hub, rnd.randbytes(1_200_000), rnd.randbytes(1_200_000))
    assert said["next"] == {} == said["raw"]
    assert not [n for n in api.blobs if site_mirror.PATCH.fullmatch(n)]


def test_a_very_large_file_has_no_patch(tmp_path, hub, mirror, monkeypatch):
    monkeypatch.setattr(site_mirror, "MOST", 1_100_000)
    v = random.Random(3).randbytes(1_200_000)
    said, *_ = build(tmp_path / "1", mirror, hub, v, v[1:])
    assert said["next"] == {}


@pytest.mark.parametrize("error", [ValueError, EOFError, zlib.error])  # the last two: a cut gzip
def test_a_failed_patch_still_sends_the_files(site, hub, monkeypatch, error):
    root, names, _ = site
    api = hub(Api())
    monkeypatch.setattr(site_patch, "make", lambda *a: (_ for _ in ()).throw(error("no")))
    assert run(root) == 0
    assert names["shard"] in {o.name for o in api.calls[1][1]}
    assert '"next":{}' in (root / "index.html").read_text()


def test_one_bad_older_version_does_not_drop_other_patches(tmp_path, hub, mirror):
    v = random.Random(6).randbytes(1_200_000)
    _, a, b = build(tmp_path / "1", mirror, hub, v, v[1:])
    # Break only the older mirrored file (i=2) while i=1 stays readable in _site.
    mirror.blobs[f"pool-1.{a}.bin"] = b"not-gzip"
    said, _, c = build(tmp_path / "2", mirror, hub, v[1:], v[2:])
    assert said["next"] == {b: c}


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


def test_search_page_uses_fetch_once_and_gets_stamped_for_province_files(tmp_path, monkeypatch):
    from what_to_id import atlas_search_page

    monkeypatch.setattr(atlas_search_page, "PLACE_ID", 6712)
    target = atlas_search_page.build(tmp_path)
    html = target.read_text()
    assert site_mirror.OFF in html
    assert "fetchOnce(new URL(provOf(name)[2],location.href))" in html
    prov = tmp_path / site_files.hashed("search-prov-ontario.bin", BIG)
    prov.write_bytes(BIG)
    assert site_mirror.stamp(tmp_path, "me/data", [prov], {"next": {}, "raw": {}}) == 1
    assert hashlib.sha256(BIG).hexdigest() in target.read_text()


def test_province_stems_each_get_independent_delta_patches(tmp_path, hub, mirror):
    rnd = random.Random(9)
    stems = ("pool-rows-prov-ontario", "pool-rows-prov-quebec", "search-prov-ontario")
    v0 = {s: rnd.randbytes(1_200_000) for s in stems}
    v1 = {s: b[:500] + rnd.randbytes(10_000) + b[10_500:] for s, b in v0.items()}
    root = tmp_path / "site"
    root.mkdir()
    live = {s: site_files.hashed(f"{s}.bin", gzip.compress(b, mtime=0)) for s, b in v0.items()}
    now = {s: site_files.hashed(f"{s}.bin", gzip.compress(b, mtime=0)) for s, b in v1.items()}
    for s in stems:
        (root / live[s]).write_bytes(gzip.compress(v0[s], mtime=0))
        (root / now[s]).write_bytes(gzip.compress(v1[s], mtime=0))
    (root / "index.html").write_text(PAGE)
    site_files.write_meta(
        root,
        {
            "shards": [],
            "taxa": now[stems[0]],
            "files": {s: now[s] for s in stems},
        },
    )
    hub(mirror)
    assert run(root) == 0
    value = json.loads((root / "index.html").read_text().split("M=")[1].split(";<")[0])
    for s in stems:
        was = live[s].split(".")[1]
        to = now[s].split(".")[1]
        assert value["next"][was].startswith(f"{to}.")
        assert value["raw"][to] == hashlib.sha256(v1[s]).hexdigest()


def test_largest_files_get_patches_first_under_budget(tmp_path, hub, mirror, monkeypatch):
    rnd = random.Random(11)
    small0 = rnd.randbytes(1_100_000)
    small1 = small0[:500] + rnd.randbytes(5_000) + small0[5_500:]
    big0 = rnd.randbytes(2_200_000)
    big1 = big0[:500] + rnd.randbytes(5_000) + big0[5_500:]
    root = tmp_path / "site"
    root.mkdir()
    files = {
        "a0": (site_files.hashed("pool-a.bin", gzip.compress(small0, mtime=0)), small0),
        "a1": (site_files.hashed("pool-a.bin", gzip.compress(small1, mtime=0)), small1),
        "z0": (site_files.hashed("pool-z.bin", gzip.compress(big0, mtime=0)), big0),
        "z1": (site_files.hashed("pool-z.bin", gzip.compress(big1, mtime=0)), big1),
    }
    for name, raw in files.values():
        (root / name).write_bytes(gzip.compress(raw, mtime=0))
    (root / "index.html").write_text(PAGE)
    site_files.write_meta(
        root,
        {"shards": [], "taxa": files["a1"][0], "files": {"a": files["a1"][0], "z": files["z1"][0]}},
    )
    clock = iter([0, 0, site_mirror.BUDGET + 1])
    monkeypatch.setattr(site_mirror.time, "monotonic", lambda: next(clock))
    hub(mirror)
    assert run(root) == 0
    value = json.loads((root / "index.html").read_text().split("M=")[1].split(";<")[0])
    assert files["z0"][0].split(".")[1] in value["next"]
    assert files["a0"][0].split(".")[1] not in value["next"]
