#!/usr/bin/env python3
"""Fetch and build the virtio sound driver for QNX io-snd (sndrv-ctrl-virtio_snd.so).

    python3 -I tools/build_vsnd.py [--no-fix]

The driver is not ours. It is github.com/Midknight56/qnx-virtio-snd (Apache-2.0, "Copyright
2026 Adrian Ferguson"), credited in docs/lanes/po-snd.md. This repo holds none of its code and
no binary of it: this script clones it at one pinned commit into build-snd/ (gitignored),
checks that HEAD is that commit, that the tree is clean and that its LICENSE is Apache-2.0,
then builds it in the build container (qnx-dev) the way its own scripts/build.sh does. The
output goes to build-qnx/snd/ (gitignored), with the driver's LICENSE and NOTICE beside it,
because the boot image carries the binary.

Our one change, made to a copy and never to the clone: in src/qnx/pcm_play.c,
play_count_return() counted a returned playback period as an error whenever the device
reported a nonzero latency_bytes. In the virtio sound spec that field is the device's current
latency in bytes, not a failure (the status field carries success or failure); QEMU 11 fills it
in, so on QEMU nearly every returned period was counted as an I/O error. With the change a
period is judged by its status field only (vsnd_parse_xfer still rejects a short reply or a
status that is not OK). --no-fix builds the driver as published, for the red log.

Exit 0 when the driver was built and its outputs were written.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import shutil
import subprocess
import sys
import tarfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTAINER = "qnx-dev"
REPO = "https://github.com/Midknight56/qnx-virtio-snd"
PIN = "109716e022f6fabc489b217b2614a41dc83ae62b"
SRC = ROOT / "build-snd" / "qnx-virtio-snd"
OUT = ROOT / "build-qnx" / "snd"

# The one expression we change, in src/qnx/pcm_play.c play_count_return().
FIX_FILE = "src/qnx/pcm_play.c"
FIX_OLD = "!vsnd_parse_xfer(reply, written, &latency) && !latency;"
FIX_NEW = "!vsnd_parse_xfer(reply, written, &latency); /* po-snd: latency is not an error */"

# The driver's own build line (scripts/build.sh at the pinned commit).
CC = "qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Isrc/core -Isrc/qnx"
BUILD = (f"{CC} -fPIC -shared src/core/*.c src/qnx/*.c -lhypS -lpci -o sndrv-ctrl-virtio_snd.so"
         f" && {CC} tools/vsnd-info.c -o vsnd-info")


def git(*args: str, cwd: Path = SRC) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"build_vsnd: git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout.strip()


def fetch() -> None:
    if not (SRC / ".git").is_dir():
        SRC.parent.mkdir(parents=True, exist_ok=True)
        git("clone", "--quiet", REPO, str(SRC), cwd=SRC.parent)
    if git("rev-parse", "HEAD") != PIN:
        git("fetch", "--quiet", "origin")
        git("-c", "advice.detachedHead=false", "checkout", "--quiet", PIN)
    head = git("rev-parse", "HEAD")
    if head != PIN:
        raise SystemExit(f"build_vsnd: HEAD is {head}, want the pinned {PIN}")
    if git("status", "--porcelain"):
        raise SystemExit(f"build_vsnd: {SRC} has local changes; the build uses the pinned tree only")
    lic = (SRC / "LICENSE").read_text()
    if "Apache License" not in lic or "Version 2.0" not in lic:
        raise SystemExit("build_vsnd: LICENSE is not the Apache License 2.0")
    print(f"source: {REPO} at {head} (Apache-2.0)")


def tree(fix: bool) -> bytes:
    """The pinned tree as a tar (tracked files only), with our change applied when fix is set."""
    files = git("ls-files", "-z").split("\0")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name in filter(None, files):
            data = (SRC / name).read_bytes()
            if name == FIX_FILE and fix:
                text = data.decode()
                if text.count(FIX_OLD) != 1:
                    raise SystemExit(f"build_vsnd: {FIX_FILE} does not hold the expression to change exactly once")
                data = text.replace(FIX_OLD, FIX_NEW).encode()
                print(f"fix: {FIX_FILE} play_count_return() judges a period by its status only")
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def sh(cmd: str, stdin: bytes | None = None) -> bytes:
    full = f"source ~/qnx800/qnxsdp-env.sh >/dev/null && {cmd}"
    r = subprocess.run(["docker", "exec", "-i", CONTAINER, "bash", "-c", full], input=stdin, capture_output=True)
    if r.returncode != 0:
        sys.stderr.write(r.stdout.decode(errors="replace") + r.stderr.decode(errors="replace"))
        raise SystemExit(f"build_vsnd: failed in {CONTAINER}: {cmd}")
    return r.stdout


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-fix", action="store_true", help="build the driver as published (red log)")
    args = ap.parse_args()
    fetch()
    work = f"/tmp/po-vsnd-{uuid.uuid4().hex[:8]}"
    sh(f"mkdir {work} && tar -xf - -C {work}", stdin=tree(not args.no_fix))
    sh(f"cd {work} && {BUILD}")
    OUT.mkdir(parents=True, exist_ok=True)
    for name in ("sndrv-ctrl-virtio_snd.so", "vsnd-info"):
        data = sh(f"cat {work}/{name}")
        if data[:4] != b"\x7fELF":
            raise SystemExit(f"build_vsnd: {name} is not an ELF file")
        (OUT / name).write_bytes(data)
        print(f"wrote {OUT / name} bytes={len(data)} sha256={hashlib.sha256(data).hexdigest()}")
    for name in ("LICENSE", "NOTICE"):
        shutil.copyfile(SRC / name, OUT / f"virtio-snd-{name}")
    sh(f"cd /tmp && rm -r -- {work.removeprefix('/tmp/')}")
    print(f"build: {'as published' if args.no_fix else 'with the po-snd latency change'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
