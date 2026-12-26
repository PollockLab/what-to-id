"""The national map's large data files, copied to a public Hugging Face dataset for the pages.

GitHub Pages has a soft limit of 100 GB a month and a filter press downloads about 42 MB. This step
runs on the finished site, before the deploy: it uploads the files `large` allows, drops the ones no
page names any more, then writes the dataset's address and each file's SHA-256 into the pages'
copy of site_assets/fetch_once.js. The pages check every file against that hash and take it from
the site itself when the mirror fails, so all files stay on the site too. Pages never stamped, as
when this step is off or the upload failed, use the site alone.

    python -m what_to_id.site_mirror --site _site --repo owner/dataset
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from what_to_id import site_files

# by name, never by size alone: the study's file is large and stays on the site
ALLOWED = re.compile(r"(pool-[a-z0-9-]+|search-prov)\.[0-9a-f]{12}\.bin")
MIN_BYTES = 1_000_000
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


def upload(api, repo: str, files: list[Path]) -> None:
    """One commit with the new files and without the ones no longer served, and no older history."""
    from huggingface_hub import CommitOperationAdd, CommitOperationDelete

    api.create_repo(repo, repo_type="dataset", exist_ok=True)
    there = set(api.list_repo_files(repo, repo_type="dataset"))
    names = {p.name for p in files}
    ops = [CommitOperationAdd(p.name, str(p)) for p in files if p.name not in there]
    ops += [CommitOperationDelete(n) for n in sorted(there - names) if ALLOWED.fullmatch(n)]
    if "README.md" not in there:
        ops.append(CommitOperationAdd("README.md", CARD.encode()))
    if ops:
        api.create_commit(repo, ops, repo_type="dataset", commit_message="site data")
        # old versions count towards the account's storage until the history lets go of them
        api.super_squash_history(repo, repo_type="dataset", commit_message="site data")


def stamp(site: Path, repo: str, files: list[Path]) -> int:
    """Name the mirror and this build's hashes in every page at the site's root; how many."""
    named = set(site_files.data_files(json.loads((site / site_files.META_NAME).read_text())))
    value = json.dumps(
        {
            "base": f"https://huggingface.co/datasets/{repo}/resolve/main/",
            "sha": [hashlib.sha256(p.read_bytes()).hexdigest() for p in files if p.name in named],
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

    files = large(a.site)
    upload(HfApi(), a.repo, files)
    n = stamp(a.site, a.repo, files)
    mb = sum(f.stat().st_size for f in files) / 1e6
    print(f"site_mirror: {len(files)} files, {mb:.0f} MB, on {a.repo}; named in {n} pages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
