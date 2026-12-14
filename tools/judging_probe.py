#!/usr/bin/env python3
"""Checks that the judged site serves each page and its share image.

Every route in tools/judging_probe.json must answer HTTP 200 with its own
expected string (the page's <title>, which no other page has). A route that
answers 200 with another page (a redirect to the home page, a host error
page, a bot check) fails. The share image must answer 200 with PNG bytes of
a plausible size, not a small stub.

  python3 tools/judging_probe.py --base https://pull-over-web.vercel.app
  python3 tools/judging_probe.py --saved DIR     no network: DIR/<name>.html, DIR/og.png

Exit 0 when every check passes, 1 when any fails, 2 on a usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

TABLE = Path(__file__).with_name("judging_probe.json")
PNG = b"\x89PNG\r\n\x1a\n"
RETRY_PAUSES = (5, 20)  # seconds before each retry of a request that got no answer or a 5xx


def load_table(path: Path = TABLE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def fetch(url: str) -> tuple[int, bytes]:
    """HTTP status and body. Asks again after no answer or a 5xx, never after a wrong page or a 404."""
    status, body = fetch_once(url)
    for pause in RETRY_PAUSES:
        if status != 0 and status < 500:
            break
        print(f"  retry in {pause} s: {url} (HTTP {status})")
        time.sleep(pause)
        status, body = fetch_once(url)
    return status, body


def fetch_once(url: str) -> tuple[int, bytes]:
    """HTTP status and body. A failed request is status 0, never a pass."""
    req = urllib.request.Request(url, headers={"User-Agent": "pull-over-judging-probe"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""
    except (urllib.error.URLError, OSError) as e:
        print(f"  fetch failed: {url}: {e}")
        return 0, b""


def read_saved(path: Path) -> tuple[int, bytes]:
    return (200, path.read_bytes()) if path.is_file() else (404, b"")


def check_page(name: str, expect: str, status: int, body: bytes) -> list[str]:
    if status != 200:
        return [f"{name}: HTTP {status}, want 200"]
    if expect not in body.decode("utf-8", "replace"):
        return [f"{name}: answered 200 but is not this page (missing {expect})"]
    return []


def check_image(name: str, min_bytes: int, status: int, body: bytes) -> list[str]:
    if status != 200:
        return [f"{name}: HTTP {status}, want 200"]
    if not body.startswith(PNG):
        return [f"{name}: answered 200 but is not a PNG ({len(body)} bytes)"]
    if len(body) < min_bytes:
        return [f"{name}: PNG of {len(body)} bytes, want at least {min_bytes}"]
    return []


def run(table: dict, get) -> list[str]:
    """`get(route)` returns (status, body). Prints one line per check."""
    problems: list[str] = []
    for r in table["routes"]:
        status, body = get(r)
        found = check_page(r["name"], r["expect"], status, body)
        print(f"{'FAIL' if found else 'ok  '} {r['path']} ({r['name']})")
        problems += found
    img = table["image"]
    status, body = get(img)
    found = check_image(img["name"], img["min_bytes"], status, body)
    print(f"{'FAIL' if found else 'ok  '} {img['path']} ({img['name']})")
    problems += found
    if not table["routes"]:
        problems.append("the route table is empty")
    return problems


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--base", help="site to fetch, e.g. https://pull-over-web.vercel.app")
    src.add_argument("--saved", type=Path, help="folder of saved pages: <name>.html and og.png")
    args = ap.parse_args(argv)
    table = load_table()
    if args.base:
        base = args.base.rstrip("/")
        problems = run(table, lambda r: fetch(base + r["path"]))
    else:
        if not args.saved.is_dir():
            print(f"no such folder: {args.saved}")
            return 2
        problems = run(table, lambda r: read_saved(args.saved / (r["name"] + (".png" if r is table["image"] else ".html"))))
    for p in problems:
        print(f"problem: {p}")
    print(f"judging_probe: {len(table['routes'])} pages and 1 image checked, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
