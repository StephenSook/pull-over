#!/usr/bin/env python3
"""Copy our four generated songs from the repo into ml/data/raw/own-music/ and check every pin.

The eight MP3 takes live in git under ml/own-music/audio/<song>/take1.mp3 and take2.mp3.
The data pipeline (ml/prepare_data.py) and the stereo's media disk (tools/build_media_po.py,
through prepare_data's WAVs) read them from the gitignored ml/data/ tree, so this script puts
them there. Each file is checked against ml/own-music/own-music.sha256 before and after the
copy. A missing take or a hash that differs is an error, and nothing is written for it.

Usage: python3 -I ml/install_songs.py [--dest DIR]
Exit 0 when all eight takes are in place and match their pins, 1 otherwise.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
from pathlib import Path

ML = Path(__file__).resolve().parent
AUDIO = ML / "own-music" / "audio"
PINS = ML / "own-music" / "own-music.sha256"
RAW_PREFIX = "data/raw/own-music/"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def mp3_pins() -> dict[str, str]:
    """Map '<song>/<take>.mp3' to its pinned SHA-256."""
    pins: dict[str, str] = {}
    for line in PINS.read_text().splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].startswith(RAW_PREFIX):
            pins[parts[1][len(RAW_PREFIX):]] = parts[0]
    return pins


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dest", type=Path, default=ML / "data" / "raw" / "own-music")
    args = ap.parse_args(argv)

    pins = mp3_pins()
    if len(pins) != 8:
        print(f"install_songs: expected 8 MP3 pins in {PINS}, found {len(pins)}", file=sys.stderr)
        return 1
    bad = 0
    for rel, want in sorted(pins.items()):
        src = AUDIO / rel
        if not src.is_file():
            print(f"MISSING {src}", file=sys.stderr)
            bad += 1
            continue
        got = sha256_file(src)
        if got != want:
            print(f"MISMATCH {src}: {got} != pin {want}", file=sys.stderr)
            bad += 1
            continue
        dst = args.dest / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        if sha256_file(dst) != want:
            print(f"COPY FAILED {dst}", file=sys.stderr)
            bad += 1
            continue
        print(f"ok {rel}")
    if bad:
        print(f"install_songs: {bad} of 8 takes failed", file=sys.stderr)
        return 1
    print(f"install_songs: 8 of 8 takes in {args.dest}, all match own-music.sha256")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
