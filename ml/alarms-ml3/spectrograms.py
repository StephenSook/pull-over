#!/usr/bin/env python3
"""0 to 3 kHz spectrograms of lane PO-ML3's new siren clips, for labelling by eye.

  python3 -I ml/alarms-ml3/spectrograms.py [--range DB] <out folder> <id> [<id> ...]

For each id, reads ml/data/raw/alarm-ml3/freesound-<id>-16k.wav and writes <id>.png: one
row per 15 s of audio, 3 pixel columns per 64 ms block, 0 Hz at the bottom and 3 kHz at the top
(one pixel row per 15.6 Hz bin), log magnitude scaled to the clip's own range
(the top DB decibels below its 99.5th percentile, default 60; a smaller range shows faint lines). A white tick
on the row's top edge marks every second; a longer one every 5 s. Uses no detector code.
"""
import struct
import sys
import wave
import zlib
from pathlib import Path

import numpy as np

RAW = Path.home() / "dev" / "pull-over" / "ml" / "data" / "raw" / "alarm-ml3"
SR, N, HOP = 16000, 1024, 1024
TOP = int(3000 / (SR / N)) + 1
ROW_S = 15
GAP = 6
X = 3  # pixel columns per block


def png(path: Path, img: np.ndarray) -> None:
    h, w = img.shape
    raw = b"".join(b"\x00" + img[y].astype(np.uint8).tobytes() for y in range(h))
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main() -> int:
    args = sys.argv[1:]
    rng = 60.0
    if args[:1] == ["--range"]:
        rng, args = float(args[1]), args[2:]
    out = Path(args[0])
    out.mkdir(parents=True, exist_ok=True)
    for i in args[1:]:
        with wave.open(str(RAW / f"freesound-{i}-16k.wav"), "rb") as w:
            x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(float) / 32768
        frames = [x[k:k + N] for k in range(0, len(x) - N + 1, HOP)]
        spec = np.array([np.abs(np.fft.rfft(f * np.hanning(N)))[:TOP] for f in frames]).T  # (freq, time)
        db = 20 * np.log10(spec + 1e-9)
        hi = np.percentile(db, 99.5)
        lo = hi - rng
        g = np.clip((db - lo) / (hi - lo), 0, 1) * 220
        g = np.repeat(g, X, axis=1)
        per_row = int(ROW_S * SR / HOP * X)
        rows = []
        for r in range(0, g.shape[1], per_row):
            part = g[::-1, r:r + per_row]
            pad = np.zeros((TOP, per_row))
            pad[:, :part.shape[1]] = part
            band = np.zeros((GAP + TOP, per_row))
            band[GAP:] = pad
            for s in range(ROW_S + 1):
                c = int(s * SR / HOP * X)
                if c < per_row:
                    band[(0 if s % 5 == 0 else 3):GAP, c] = 255
            rows.append(band)
        png(out / (f"{i}.png" if rng == 60 else f"{i}-r{rng:g}.png"), np.vstack(rows))
        print(i, f"{len(x) / SR:.1f} s", f"{len(rows)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
