"""Check a downloaded embedding base before it becomes the Canada release.

    python -m what_to_id.publish_base BASE_DIR [WORKFLOW]

Every file in `hf-manifest.json` (name, bytes, sha256, rows) must exist with those bytes and sha256,
and no `.npz` may be missing from it. Every taxon group of the daily-ca shard matrix (WORKFLOW,
default .github/workflows/daily-ca.yml) needs a `base_<group>.npz` or `base_<group>.N.npz` part and
its `emb_<group>_bioclip25.npz`, and the release needs `base_manifest.json`. Assets stay under
GitHub's 2 GiB limit.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from what_to_id.manifest import sha256_file

WORKFLOW = ".github/workflows/daily-ca.yml"
LIMIT = 2 * 2**30
WARN = 1.2e9


def matrix_groups(workflow: Path) -> list[str]:
    """The taxon groups of the `groups:` matrix list (a line-based read, so no YAML dependency)."""
    lines = workflow.read_text().splitlines()
    start = next((i for i, s in enumerate(lines) if s.strip() == "groups:"), None)
    if start is None:
        raise ValueError(f"{workflow} has no groups matrix")
    groups = []
    for s in lines[start + 1 :]:
        m = re.match(r"\s+- (\S+)\s*$", s)
        if not m:
            break
        groups += m[1].split(",")
    if not groups:
        raise ValueError(f"{workflow} has an empty groups matrix")
    return groups


def check(base: Path, workflow: Path = Path(WORKFLOW)) -> tuple[list[str], list[str], list[str]]:
    """Return (errors, warnings, table rows)."""
    errors: list[str] = []
    warnings: list[str] = []
    listed = json.loads((base / "hf-manifest.json").read_text())
    entries = listed["files"] if isinstance(listed, dict) else listed
    entries = {e["name"]: e for e in entries}
    for name, e in entries.items():
        path = base / name
        if not path.is_file():
            errors.append(f"{name}: listed but missing")
        elif path.stat().st_size != e["bytes"]:
            errors.append(f"{name}: {path.stat().st_size} bytes, manifest says {e['bytes']}")
        elif sha256_file(path) != e["sha256"]:
            errors.append(f"{name}: sha256 differs from the manifest")
    errors += [
        f"{p.name}: not in hf-manifest.json"
        for p in sorted(base.glob("*.npz"))
        if p.name not in entries
    ]

    present = {p.name: p.stat().st_size for p in base.iterdir() if p.is_file()}
    if "base_manifest.json" not in present:
        errors.append("base_manifest.json missing")
    rows = ["group  parts  bytes  rows"]
    for g in matrix_groups(workflow):
        parts = [n for n in present if re.fullmatch(rf"base_{re.escape(g)}(\.\d+)?\.npz", n)]
        if not parts:
            errors.append(f"{g}: no base_{g}.npz part")
        if f"emb_{g}_bioclip25.npz" not in present:
            errors.append(f"{g}: emb_{g}_bioclip25.npz missing")
        size = sum(present[n] for n in parts)
        n_rows = sum(entries.get(n, {}).get("rows", 0) for n in parts)
        rows.append(f"{g}  {len(parts)}  {size}  {n_rows}")
    for n, size in sorted(present.items()):
        if size >= LIMIT:
            errors.append(f"{n}: {size} bytes, GitHub release assets stop below 2 GiB")
        elif size > WARN:
            warnings.append(f"{n}: {size} bytes is above {WARN:.1e}")
    return errors, warnings, rows


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        sys.exit(__doc__)
    try:
        errors, warnings, rows = check(Path(args[0]), Path(*args[1:2] or [WORKFLOW]))
    except (OSError, ValueError, KeyError) as exc:
        sys.exit(f"publish_base: {exc}")
    print("\n".join(rows))
    for w in warnings:
        print(f"::warning::{w}")
    for e in errors:
        print(f"::error::{e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
