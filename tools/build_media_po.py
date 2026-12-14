#!/usr/bin/env python3
"""Build the stereo's media disk (media.img): a QNX6 file system holding our own songs.

    python3 -I tools/build_media_po.py --out <guest dir>/media.img

The disk is attached to the guest on its own AHCI (SATA) controller by tools/qemu/run-po.sh,
so its driver (devb-ahci) is a different process from the system disk's (devb-eide on the IDE
bus). The boot image starts devb-ahci from /proc/boot, which mounts the disk at /media, and
`tunes --stream /media/tunes` reads each block of a song from it as it plays.

The songs are our own (Suno V6 via kie.ai). Their MP3s are in git under ml/own-music/audio/.
Run `python3 -I ml/install_songs.py` then `ml/.venv/bin/python -I ml/prepare_data.py --songs-only`.
This script reads 16 kHz WAVs from ml/data/clean/own-music/ (or --songs-dir). The file system is made in the
build container with the SDP's mkqnx6fsimg (nothing from QNX is in this repo; licence 4.6(g)).
Exit 0 when the image was written and its file list matches the songs.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import subprocess
import sys
import tarfile
import uuid
from pathlib import Path

CONTAINER = "qnx-dev"
SONGS_DIR = Path(__file__).resolve().parents[1] / "ml" / "data" / "clean" / "own-music"
# No song with a siren sound in it (city-lights-siren): the media disk is the stereo's
# ordinary music, so a warning during a media test comes only from the test's own siren.
SONGS = ("late-drive_take1.wav", "windows-down_take1.wav")
SECTORS = 32768  # 16 MiB of 512-byte sectors: room for the songs and the file system


def sh(cmd: str, stdin: bytes | None = None) -> subprocess.CompletedProcess:
    full = f"source ~/qnx800/qnxsdp-env.sh >/dev/null && {cmd}"
    r = subprocess.run(["docker", "exec", "-i", CONTAINER, "bash", "-c", full], input=stdin, capture_output=True)
    if r.returncode != 0:
        sys.stderr.write(r.stdout.decode(errors="replace") + r.stderr.decode(errors="replace"))
        raise SystemExit(f"build_media_po: failed: {cmd}")
    return r


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path, help="where to write media.img")
    ap.add_argument("--songs-dir", type=Path, default=SONGS_DIR,
                    help="folder with the 16 kHz song WAVs (default: ml/data/clean/own-music/ here)")
    a = ap.parse_args()
    songs_dir = a.songs_dir
    missing = [s for s in SONGS if not (songs_dir / s).is_file()]
    if missing:
        raise SystemExit(f"build_media_po: songs not found in {songs_dir}: {missing} "
                         "(run python3 -I ml/install_songs.py, then ml/.venv/bin/python -I ml/prepare_data.py --songs-only)")
    work = f"/tmp/po-media-{uuid.uuid4().hex[:8]}"
    build = [f"[num_sectors={SECTORS}]", "[uid=0 gid=0 dperms=0555 perms=0444]"]
    build += [f"tunes/{s}={work}/{s}" for s in SONGS]
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for s in SONGS:
            tar.add(songs_dir / s, arcname=s)
        data = ("\n".join(build) + "\n").encode()
        info = tarfile.TarInfo("media.build")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    sh(f"mkdir -p {work} && tar -xf - -C {work}", stdin=buf.getvalue())
    sh(f"cd {work} && mkqnx6fsimg -nn -f files.txt media.build media.img")
    listing = sh(f"cat {work}/files.txt").stdout.decode()
    want = {f"/tunes/{s}" for s in SONGS}
    got = {line.split()[0] for line in listing.splitlines() if line.split() and line.split()[0].endswith(".wav")}
    if got != want:
        raise SystemExit(f"build_media_po: image lists {sorted(got)}, want {sorted(want)}")
    img = sh(f"cat {work}/media.img").stdout
    sh(f"cd /tmp && rm -r -- {work.removeprefix('/tmp/')}")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_bytes(img)
    print(f"media: {len(SONGS)} songs {sorted(want)}")
    print(f"wrote {a.out} bytes={len(img)} sha256={hashlib.sha256(img).hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
