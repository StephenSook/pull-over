#!/usr/bin/env python3
"""Download the openly licensed siren datasets into ml/data/raw/<source>/.

Each archive is checked by its published hash (sha256 for Mendeley Data, md5 for
figshare) and by its zip magic bytes, so a challenge page or a truncated file is
never kept. Nothing downloaded is ever executed. Run with python3 -I.

Usage: python3 -I ml/fetch_data.py [sirennet] [asif]
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

ML = Path(__file__).resolve().parent
RAW = ML / "data" / "raw"
UA = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
}
PACE_S = 5.0

# Licences are recorded in ml/DATA-CARD.md with where each was read.
SOURCES = {
    "sirennet": {
        "meta": "https://data.mendeley.com/public-api/datasets/j4ydzzv4kb",
        "files": [
            {
                "name": "sireNNet.zip",
                "url": "https://data.mendeley.com/public-files/datasets/j4ydzzv4kb/files/"
                "486fe1d9-9e0f-44cd-8ed9-aafaee2ebcac/file_downloaded",
                "size": 826234457,
                "sha256": "a4c18b81c78d0ef26ba5bab718645b078d8fd93b0c3c6de54b4cd1bab224b8d9",
            }
        ],
    },
    "asif": {
        "meta": "https://api.figshare.com/v2/articles/19291472/versions/2",
        "files": [
            {
                "name": "Emergency Vehicle Sirens.zip",
                "url": "https://ndownloader.figshare.com/files/34272599",
                "size": 1086241971,
                "md5": "c1ecd379f4733a8cce25d989f8288699",
            },
            {
                "name": "Road Noises.zip",
                "url": "https://ndownloader.figshare.com/files/34272605",
                "size": 1208215622,
                "md5": "0a31a070604c32450a2a2c497c5f8d13",
            },
        ],
    },
}


def fetch_meta(src: str, url: str, out: Path) -> None:
    req = urllib.request.Request(url, headers={**UA, "Accept": "application/json"})
    body = urllib.request.urlopen(req, timeout=60).read()
    json.loads(body)  # refuse anything that is not JSON
    (out / "metadata.json").write_bytes(body)


def download(f: dict, out: Path) -> None:
    dest = out / f["name"]
    if dest.exists() and dest.stat().st_size == f["size"] and verify(dest, f):
        print(f"ok (cached) {dest.name}")
        return
    part = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(f["url"], headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r, open(part, "wb") as w:
        if r.headers.get("x-amzn-waf-action") or r.status == 202:
            part.unlink(missing_ok=True)
            # A bot challenge. Never work around it: download by hand in a browser
            # into this directory; the size and hash checks above then accept it.
            raise SystemExit(
                f"{f['name']}: HTTP {r.status}, x-amzn-waf-action={r.headers.get('x-amzn-waf-action')!r}; "
                f"the host refuses scripted downloads. Place the file by hand in {out}."
            )
        head = r.read(4)
        if head != b"PK\x03\x04":
            part.unlink(missing_ok=True)
            raise SystemExit(f"{f['name']}: not a zip (first bytes {head!r}); likely a challenge page")
        w.write(head)
        n = 4
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            w.write(chunk)
            n += len(chunk)
    if n != f["size"]:
        part.unlink(missing_ok=True)
        raise SystemExit(f"{f['name']}: got {n} bytes, expected {f['size']}")
    if not verify(part, f):
        part.unlink(missing_ok=True)
        raise SystemExit(f"{f['name']}: hash mismatch")
    part.rename(dest)
    print(f"ok {dest.name} {n} bytes")


def verify(p: Path, f: dict) -> bool:
    algo = "sha256" if "sha256" in f else "md5"
    h = hashlib.new(algo)
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest() == f[algo]


def main(argv: list[str]) -> int:
    names = argv or list(SOURCES)
    for src in names:
        spec = SOURCES[src]
        out = RAW / src
        out.mkdir(parents=True, exist_ok=True)
        fetch_meta(src, spec["meta"], out)
        time.sleep(PACE_S)
        for f in spec["files"]:
            download(f, out)
            time.sleep(PACE_S)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
