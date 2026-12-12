#!/usr/bin/env python3
"""Ground truth for the siren trend (lane PO-TREND): when the vehicle in a stereo pass-by
recording crosses in front of the microphone pair, from the time difference between the two
channels alone.

    python3 -I ml/trend/bearing_truth.py <stereo.wav> [...] > truth.jsonl

It never reads loudness over time, so it is independent of the trend estimator
(src/core/trend.cpp reads one channel's loudness over time and nothing else). Method:

1. 0.2 s frames every 0.05 s. In 450 to 3000 Hz (the siren band), the phase-transform
   cross-correlation of the left and right channel (GCC-PHAT), 8 times finer than a sample,
   within +-1.2 ms. A frame is coherent when its correlation peak is at least 0.25.
2. The time difference (ITD) of the coherent frames, smoothed by a running median over 1 s.
3. A side is +1 when the smoothed ITD is at least +0.02 ms, -1 at -0.02 ms or less, 0 between.
   A run is a stretch of coherent frames on one side, allowed gaps of up to 0.5 s.
4. A crossing is a run of one side of at least 1.5 s followed by a run of the other side of at
   least 1.5 s, with only side-0 or incoherent frames between them, and it must glide: at
   least 3 coherent frames from 0.5 s before the end of the first run to 0.5 s after the start
   of the second whose raw ITD lies inside 0.75 of the smaller of the two runs' median ITD. A moving source glides through the middle; a jump straight
   from one side to the other is a different source taking over (another vehicle, a
   reflection, a siren stopping), not a pass. Its interval [t_lo, t_hi] runs from the last
   frame of the first run to the first frame of the second; the pass is the middle. When
   there are several gliding crossings, the one whose two runs differ most in median ITD is
   taken, and the clip is accepted only if no other gliding crossing comes within 0.6 of that
   difference (one vehicle, not two).
5. Accepted also needs at least 3 s of the clip before t_lo and after t_hi.

The source on the microphone pair's front axis is where its time difference is zero. That is
the closest point of a straight road only when the pair faces the road square on; the
recordings do not say how the microphones were placed, so the interval is a stated estimate,
not a measurement of distance. Output: one JSON object per clip, times in seconds.
Prototype, not for real-world use.
"""
from __future__ import annotations

import hashlib
import json
import sys
import wave

import numpy as np

SR = 16000
FRAME = 3200
HOP = 800
UP = 8
MAX_LAG_S = 0.0012
COHERENT = 0.25
SIDE_MS = 0.02
MIN_RUN_S = 1.5
GAP_S = 0.5
OTHER = 0.6
MIN_SIDE_S = 3.0
GLIDE_FRAMES = 3
GLIDE_FRACTION = 0.75


def read_stereo(path: str):
    with wave.open(path, "rb") as w:
        if w.getframerate() != SR or w.getsampwidth() != 2 or w.getnchannels() != 2:
            raise SystemExit(f"{path}: expected 16 kHz stereo 16-bit PCM")
        data = w.readframes(w.getnframes())
    x = np.frombuffer(data, dtype="<i2").astype(np.float64) / 32768.0
    return x[0::2], x[1::2]


def itd_track(left, right):
    n = 1 + max(0, (len(left) - FRAME) // HOP)
    freqs = np.fft.rfftfreq(FRAME, 1.0 / SR)
    band = (freqs >= 450) & (freqs <= 3000)
    win = np.hanning(FRAME)
    max_lag = int(MAX_LAG_S * SR * UP)
    itd = np.full(n, np.nan)
    peak = np.zeros(n)
    for i in range(n):
        a = np.fft.rfft(left[i * HOP:i * HOP + FRAME] * win)
        b = np.fft.rfft(right[i * HOP:i * HOP + FRAME] * win)
        cross = a * np.conj(b)
        cross[~band] = 0
        cross = cross / (np.abs(cross) + 1e-12)
        cc = np.fft.irfft(cross, FRAME * UP) * UP * FRAME / max(1, band.sum()) / 2
        cc = np.concatenate([cc[-max_lag:], cc[:max_lag + 1]])
        k = int(np.argmax(cc))
        peak[i] = cc[k]
        itd[i] = (k - max_lag) / (SR * UP) * 1000.0
    t = (np.arange(n) * HOP + FRAME / 2) / SR
    return t, itd, peak


def runs(t, side, coherent):
    """Runs of one side: (sign, first index, last index, coherent seconds)."""
    out = []
    gap = int(round(GAP_S * SR / HOP))
    i = 0
    n = len(t)
    while i < n:
        if not coherent[i] or side[i] == 0:
            i += 1
            continue
        s = side[i]
        first = last = i
        count = 1
        j = i + 1
        miss = 0
        while j < n and miss <= gap:
            if coherent[j] and side[j] == s:
                last = j
                count += 1
                miss = 0
            elif coherent[j] and side[j] == -s:
                break
            else:
                miss += 1
            j += 1
        out.append((int(s), first, last, count * HOP / SR))
        i = last + 1
    return out


def truth(path: str) -> dict:
    raw = open(path, "rb").read()
    left, right = read_stereo(path)
    t, itd, peak = itd_track(left, right)
    coherent = peak >= COHERENT
    smooth = np.full(len(t), np.nan)
    half = int(round(0.5 * SR / HOP))
    for i in range(len(t)):
        window = itd[max(0, i - half):i + half + 1][coherent[max(0, i - half):i + half + 1]]
        if coherent[i] and len(window):
            smooth[i] = np.median(window)
    side = np.where(np.isnan(smooth), 0, np.where(smooth >= SIDE_MS, 1, np.where(smooth <= -SIDE_MS, -1, 0)))
    found = runs(t, side, coherent)
    out = {"clip": path.rsplit("/", 1)[-1], "sha256": hashlib.sha256(raw).hexdigest(),
           "seconds": round(len(left) / SR, 3), "coherent_s": round(float(coherent.sum() * HOP / SR), 2)}
    crossings = []
    jumps = 0
    long_runs = [r for r in found if r[3] >= MIN_RUN_S]
    for a, b in zip(long_runs, long_runs[1:]):
        if a[0] == -b[0]:
            # Only side-0 or incoherent frames between the two runs.
            between = side[a[2] + 1:b[1]][coherent[a[2] + 1:b[1]]]
            if np.all(between == 0):
                ma = float(np.nanmedian(smooth[a[1]:a[2] + 1]))
                mb = float(np.nanmedian(smooth[b[1]:b[2] + 1]))
                pad = int(round(0.5 * SR / HOP))
                gap = slice(max(0, a[2] - pad), b[1] + pad + 1)
                inner = np.abs(itd[gap][coherent[gap]]) < GLIDE_FRACTION * min(abs(ma), abs(mb))
                if int(inner.sum()) >= GLIDE_FRAMES:
                    crossings.append((abs(ma - mb), a, b, ma, mb))
                else:
                    jumps += 1
    out["crossings"] = len(crossings)
    out["jumps"] = jumps
    if not crossings:
        out["accepted"] = False
        out["reason"] = "no gliding crossing: no 1.5 s run on one side, a glide, then 1.5 s on the other"
        return out
    crossings.sort(key=lambda c: -c[0])
    best = crossings[0]
    t_lo = float(t[best[1][2]])
    t_hi = float(t[best[2][1]])
    out.update({"t_lo": round(t_lo, 3), "t_hi": round(t_hi, 3), "pass_s": round((t_lo + t_hi) / 2, 3),
                "itd_before_ms": round(best[3], 4), "itd_after_ms": round(best[4], 4),
                "direction": "left-to-right" if best[3] > best[4] else "right-to-left"})
    reasons = []
    if len(crossings) > 1 and crossings[1][0] >= OTHER * best[0]:
        reasons.append("another crossing of at least 0.6 of the largest (two vehicles or a reflection)")
    if t_lo < MIN_SIDE_S:
        reasons.append("under 3 s before the crossing")
    if out["seconds"] - t_hi < MIN_SIDE_S:
        reasons.append("under 3 s after the crossing")
    out["accepted"] = not reasons
    if reasons:
        out["reason"] = "; ".join(reasons)
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    for p in sys.argv[1:]:
        print(json.dumps(truth(p)), flush=True)
