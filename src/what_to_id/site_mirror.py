"""The national map's large data files, copied to a public Hugging Face dataset for the pages.

GitHub Pages has a soft limit of 100 GB a month and a filter press downloads about 42 MB. This step
runs on the finished site, before the deploy: it uploads the files `large` allows, drops the ones no
page names any more, then writes the dataset's address and each file's SHA-256 into the pages'
copy of site_assets/fetch_once.js. The pages check every file against that hash and take it from
the site itself when the mirror fails, so all files stay on the site too. Pages never stamped, as
when this step is off or the upload failed, use the site alone.

It also uploads patches (site_patch) to this build's version of each file, one from each of the last
BACK versions, about a day of builds. One from each, not one after the other: a sync moves the same
bytes again, so a chain of patches grows with every build and a direct one hardly does. The older
files stay on the mirror for this, and VERSIONS there lists them.

    python -m what_to_id.site_mirror --site _site --repo owner/dataset
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import sys
import time
from pathlib import Path

from what_to_id import site_files, site_patch

# by name, never by size alone: the study's file is large and stays on the site
ALLOWED = re.compile(r"(pool-[a-z0-9-]+|search-prov(?:-[a-z0-9-]+)?)\.[0-9a-f]{12}\.bin")
# stem, from, "to" and the SHA-256 of the patch, which the page checks before it unzips one
PATCH = re.compile(
    r"(pool-[a-z0-9-]+|search-prov(?:-[a-z0-9-]+)?)\.([0-9a-f]{12})\.(([0-9a-f]{12})\.[0-9a-f]{64})\.bin"
)
MIN_BYTES = 1_000_000
VERSIONS = "versions.json"  # {file name without the hash: hashes, newest first}
BACK = 3  # older versions with a patch
BUDGET = 360  # seconds: no patch is begun after this, as the workflow stops the step at 15 minutes
WORTH = 0.5  # of the whole file: a larger patch is left out
MOST = 1 << 27  # unzipped bytes: making a patch takes up to 80 times as much memory, or 10 GB
OFF = "/*mirror*/null"  # in fetch_once.js, once per page
CARD = """---
pretty_name: What to ID site data
---
Data files of [What to ID](https://id.openbiodiversity.ca), which lists iNaturalist photos in Canada
that still need a name. The site's pages download them from here. Each file is named by its own
bytes and replaced as the site is rebuilt, so names do not last: read the current ones from
[map-meta.json](https://id.openbiodiversity.ca/map-meta.json). The formats are described in the
[source code](https://github.com/PollockLab/what-to-id). Records come from iNaturalist.
"""


def large(site: Path) -> list[Path]:
    """The files to mirror: this build's and, after `site_files keep`, the live site's."""
    return sorted(
        p
        for p in Path(site).iterdir()
        if ALLOWED.fullmatch(p.name) and p.is_file() and p.stat().st_size >= MIN_BYTES
    )


def named(site: Path, files: list[Path]) -> list[Path]:
    """Those of ``files`` this build's own pages name."""
    names = set(site_files.data_files(json.loads((site / site_files.META_NAME).read_text())))
    return [p for p in files if p.name in names]


def versions(files: list[Path]) -> dict[str, list[Path]]:
    """The files by name without the hash; a province's files share one."""
    out: dict[str, list[Path]] = {}
    for p in files:
        out.setdefault(p.name.split(".")[0], []).append(p)
    return out


def history(files: list[Path], mine: list[Path], there: dict[str, int], past: dict) -> dict:
    """``past`` with this build's hash first: for each file, the versions to keep."""
    old, out = versions([p for p in files if p not in mine]), {}
    names = {p.name for p in files} | there.keys()
    for stem, now in versions(mine).items():
        if len(now) != 1 or not stem.startswith(("pool-", "search-prov")):
            continue
        to = now[0].name.split(".")[1]
        was = dict.fromkeys([p.name.split(".")[1] for p in old.get(stem, [])] + past.get(stem, []))
        held = [h for h in was if h != to and f"{stem}.{h}.bin" in names]
        out[stem] = [to, *held[:BACK]]
    return out


def patches(files: list[Path], there: dict[str, int], hold: dict, fetch) -> tuple[dict, dict]:
    """(name: bytes of each new patch, what the pages need) for the versions in ``hold``.

    ``fetch`` reads a file of the mirror. The pages get "next", for each old version this build's
    and the patch's SHA-256, and "raw", the SHA-256 of the unzipped file for each of this build's
    files that has a patch.
    """
    site = {p.name: p for p in files}
    have = {m.group(1, 2, 4): n for n in there if (m := PATCH.fullmatch(n))}
    new, after, raw, end = {}, {}, {}, time.monotonic() + BUDGET
    # newest old version first, largest current file first, so a tight budget saves the most bytes
    stems = sorted(
        hold,
        key=lambda s: site[n].stat().st_size if (n := f"{s}.{hold[s][0]}.bin") in site else 0,
        reverse=True,
    )
    for i, stem in ((i, s) for i in range(1, BACK + 1) for s in stems if i < len(hold[s])):
        if time.monotonic() > end:
            print("::warning::out of time for patches; the oldest versions have none")
            break
        to, was = hold[stem][0], hold[stem][i]
        try:
            whole = site[f"{stem}.{to}.bin"].read_bytes()
            plain = gzip.decompress(whole)
            if len(plain) > MOST or plain[:2] == b"\x1f\x8b":  # a reader would take that for gzip
                continue
            if not (name := have.get((stem, was, to))):
                old = f"{stem}.{was}.bin"
                before = gzip.decompress(site[old].read_bytes() if old in site else fetch(old))
                patch = site_patch.make(before, plain)
                if len(patch) > WORTH * len(whole):
                    continue
                name = f"{stem}.{was}.{to}.{hashlib.sha256(patch).hexdigest()}.bin"
                new[name] = patch
            after[was], raw[to] = PATCH.fullmatch(name)[3], hashlib.sha256(plain).hexdigest()
        except Exception as exc:
            print(f"::warning::no patch for {stem} {was}->{to}: {exc}")
            continue
    return new, {"next": after, "raw": raw}


def upload(api, repo: str, files: list[Path], there: dict[str, int], new: dict, after: dict, hold):
    """One commit with the new files and without the ones no longer served, and no older history."""
    from huggingface_hub import CommitOperationAdd, CommitOperationDelete

    def served(name: str) -> bool:
        m = PATCH.fullmatch(name)
        return after.get(m[2]) == m[3] if m else name in names or not ALLOWED.fullmatch(name)

    names = {p.name for p in files} | {f"{s}.{h}.bin" for s in hold for h in hold[s]}
    ops = [CommitOperationAdd(p.name, str(p)) for p in files if p.name not in there]
    ops += [CommitOperationAdd(n, b) for n, b in new.items()]
    ops += [CommitOperationDelete(n) for n in sorted(there) if not served(n)]
    if "README.md" not in there:
        ops.append(CommitOperationAdd("README.md", CARD.encode()))
    if ops:
        ops.append(CommitOperationAdd(VERSIONS, json.dumps(hold).encode()))
        api.create_commit(repo, ops, repo_type="dataset", commit_message="site data")
        # old versions count towards the account's storage until the history lets go of them
        api.super_squash_history(repo, repo_type="dataset", commit_message="site data")


def stamp(site: Path, repo: str, mine: list[Path], links: dict) -> int:
    """Name the mirror, this build's hashes and the patches in every root page; how many."""
    value = json.dumps(
        {
            "base": f"https://huggingface.co/datasets/{repo}/resolve/main/",
            "sha": [hashlib.sha256(p.read_bytes()).hexdigest() for p in mine],
            **links,
        },
        separators=(",", ":"),
    )
    n = 0
    for page in sorted(site.glob("*.html")):
        html = page.read_text()
        if OFF in html:
            page.write_text(html.replace(OFF, value))
            n += 1
    return n


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m what_to_id.site_mirror", description=__doc__)
    p.add_argument("--site", type=Path, required=True, help="the finished site directory")
    p.add_argument("--repo", required=True, help="the Hugging Face dataset, owner/name")
    a = p.parse_args(argv)
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", a.repo):
        p.error(f"not a dataset name: {a.repo!r}")
    from huggingface_hub import HfApi

    api, files = HfApi(), large(a.site)
    mine = named(a.site, files)
    api.create_repo(a.repo, repo_type="dataset", exist_ok=True)
    tree = api.list_repo_tree(a.repo, repo_type="dataset")
    there = {f.path: f.size for f in tree if hasattr(f, "size")}  # a folder has none

    def fetch(name: str) -> bytes:
        return Path(api.hf_hub_download(a.repo, name, repo_type="dataset")).read_bytes()

    hold = {}
    try:
        past = json.loads(fetch(VERSIONS)) if VERSIONS in there else {}
        hold = history(files, mine, there, past)
        new, links = patches(files, there, hold, fetch)
    except Exception as exc:  # the whole files still go up
        print(f"::warning::no patches in this build: {exc}")
        new, links = {}, {"next": {}, "raw": {}}
    upload(api, a.repo, files, there, new, links["next"], hold)
    n = stamp(a.site, a.repo, mine, links)
    mb = sum(f.stat().st_size for f in files) / 1e6
    print(f"site_mirror: {len(files)} files, {mb:.0f} MB, on {a.repo}; named in {n} pages")
    kb = sum(map(len, new.values())) / 1e3
    print(f"site_mirror: {len(new)} new patches, {kb:.0f} kB; {len(links['next'])} in use")
    return 0


if __name__ == "__main__":
    sys.exit(main())
