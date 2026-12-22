"""Build the Food web page from this checkout against the live data files, and serve it.

    PYTHONPATH=src python scripts/preview_food_web.py          # http://127.0.0.1:8765/predation.html
    PYTHONPATH=src python scripts/preview_food_web.py --port 9000 --refresh

The data files are fetched once from id.openbiodiversity.ca into out/preview (--refresh fetches
them again). Rerun the script after an edit to the page's template, CSS or JS to see it.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import urllib.request
from pathlib import Path

from what_to_id import page_eating

LIVE = "https://id.openbiodiversity.ca/"
FILES = [page_eating.OBS_FILE, page_eating.METAWEB_FILE, page_eating.TEXT_FILE, page_eating.VLM_FILE,
         page_eating.POLLINATION_OBS, page_eating.POLLINATION_METAWEB]


def fetch(out: Path, refresh: bool) -> None:
    for name in FILES:
        target = out / name
        if target.exists() and not refresh:
            continue
        print("fetching", LIVE + name)
        with urllib.request.urlopen(LIVE + name, timeout=60) as r:
            target.write_bytes(r.read())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default="out/preview")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--refresh", action="store_true", help="fetch the data files again")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    fetch(out, args.refresh)
    page = page_eating.build(out)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(out))
    with http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        print(f"built {page}\nopen http://127.0.0.1:{args.port}/predation.html  (Ctrl-C stops)")
        server.serve_forever()


if __name__ == "__main__":
    main()
