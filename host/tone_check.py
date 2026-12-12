#!/usr/bin/env python3
"""Is a tone at a given frequency in a WAV? Measured, not listened for.

    python3 -I host/tone_check.py <file.wav> --freq 1000 [--within 5] [--min-db 20] [--start S] [--seconds N]
                                  [--fixed]

Reads the WAV (16-bit PCM, any rate; channels are averaged), takes the loudest window of
--seconds (default 1 s) at or after --start (with --fixed: the window that starts at --start,
for a recording whose tone is known to play then), and scans the power at --freq +/- 100 Hz in 1 Hz
steps (Goertzel), so the peak's frequency is measured. It also measures 24 frequencies spread
over 300 Hz to 0.4 x the sample rate, away from --freq, as the background. Exit 0 (PASS) when
the peak is within --within Hz of --freq and stands --min-db above the background median.
Standard library only.
"""
from __future__ import annotations

import argparse
import math
import statistics
import sys
import wave
from array import array


def read_mono(path: str) -> tuple[list[float], int]:
    with wave.open(path, "rb") as w:
        if w.getsampwidth() != 2:
            raise SystemExit(f"tone_check: {path} is not 16-bit PCM")
        rate, ch = w.getframerate(), w.getnchannels()
        a = array("h")
        a.frombytes(w.readframes(w.getnframes()))
    if sys.byteorder != "little":
        a.byteswap()
    if ch == 1:
        return [float(v) for v in a], rate
    return [sum(a[i:i + ch]) / ch for i in range(0, len(a) - ch + 1, ch)], rate


def power(x: list[float], rate: int, f: float) -> float:
    """Goertzel power at frequency f over all of x."""
    k = 2.0 * math.cos(2.0 * math.pi * f / rate)
    s1 = s2 = 0.0
    for v in x:
        s0 = v + k * s1 - s2
        s2, s1 = s1, s0
    return s1 * s1 + s2 * s2 - k * s1 * s2


def loudest_window(x: list[float], rate: int, start: float, seconds: float) -> tuple[list[float], float]:
    n = int(seconds * rate)
    first = int(start * rate)
    if len(x) - first < n:
        raise SystemExit(f"tone_check: fewer than {seconds} s after {start} s")
    hop = max(1, rate // 10)
    best, at = -1.0, first
    for i in range(first, len(x) - n + 1, hop):
        e = sum(v * v for v in x[i:i + n:8])
        if e > best:
            best, at = e, i
    return x[at:at + n], at / rate


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("wav")
    ap.add_argument("--freq", type=float, required=True)
    ap.add_argument("--within", type=float, default=5.0, help="Hz the peak may be from --freq")
    ap.add_argument("--min-db", type=float, default=20.0, help="dB the peak must stand above the background")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--seconds", type=float, default=1.0)
    ap.add_argument("--fixed", action="store_true", help="the window starts at --start (not the loudest after it)")
    a = ap.parse_args(argv)
    x, rate = read_mono(a.wav)
    if a.fixed:
        first, n = int(a.start * rate), int(a.seconds * rate)
        if len(x) - first < n:
            raise SystemExit(f"tone_check: fewer than {a.seconds} s after {a.start} s")
        win, at = x[first:first + n], a.start
    else:
        win, at = loudest_window(x, rate, a.start, a.seconds)
    mean = sum(win) / len(win)
    win = [v - mean for v in win]
    scan = [(power(win, rate, a.freq + d), a.freq + d) for d in range(-100, 101)]
    peak_p, peak_f = max(scan)
    hi = 0.4 * rate
    probes = [300 + i * (hi - 300) / 23 for i in range(24)]
    probes = [f for f in probes if abs(f - a.freq) > 150]
    floor = statistics.median(power(win, rate, f) for f in probes)
    db = 10 * math.log10(peak_p / floor) if floor > 0 else float("inf")
    rms = math.sqrt(sum(v * v for v in win) / len(win))
    ok = abs(peak_f - a.freq) <= a.within and db >= a.min_db
    print(f"tone_check: {a.wav} rate={rate} window={at:.1f}s+{a.seconds:g}s rms={rms:.0f} "
          f"peak={peak_f:g}Hz ({db:.1f} dB over the background median) want={a.freq:g}+/-{a.within:g}Hz "
          f">= {a.min_db:g} dB: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
