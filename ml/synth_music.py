"""SYNTHETIC music-like placeholder signals (not real music, not measured evidence).

Chords with decaying harmonics, a bass line, and drum-like noise bursts. Used only
until our own licensed music tracks arrive (music is OPEN in ml/DATA-CARD.md).
Every file made here is labelled synthetic in the split and mix manifests.
No pitch glides apart from a short low kick sweep, so nothing here imitates a siren.
"""
from __future__ import annotations

import numpy as np

SR = 16000


def _note_hz(midi: float) -> float:
    return 440.0 * 2.0 ** ((midi - 69.0) / 12.0)


def _tone(rng, f0: float, n: int, n_harm: int, tilt: float) -> np.ndarray:
    t = np.arange(n) / SR
    out = np.zeros(n)
    for k in range(1, n_harm + 1):
        fk = f0 * k * (1.0 + rng.normal(0, 0.0007))
        if fk >= SR / 2 - 200:
            break
        out += np.sin(2 * np.pi * fk * t + rng.uniform(0, 2 * np.pi)) / k**tilt
    return out


def _env(n: int, attack: float, decay: float) -> np.ndarray:
    t = np.arange(n) / SR
    a = np.clip(t / max(attack, 1e-3), 0, 1)
    return a * np.exp(-t / decay)


def make_clip(seed: int, seconds: float = 3.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(round(seconds * SR))
    bpm = rng.uniform(80, 140)
    beat = int(SR * 60.0 / bpm)
    root = rng.integers(40, 56)
    scale = np.array([0, 2, 4, 5, 7, 9, 11]) if rng.random() < 0.5 else np.array([0, 2, 3, 5, 7, 8, 10])
    prog = rng.choice(7, size=4)
    out = np.zeros(n)

    # Chords: one chord per bar of 4 beats, 3 or 4 notes, decaying harmonics.
    bar = 4 * beat
    for b, start in enumerate(range(0, n, bar)):
        deg = prog[b % 4]
        notes = [scale[(deg + i) % 7] + 12 * ((deg + i) // 7) for i in (0, 2, 4, 6)[: rng.integers(3, 5)]]
        seg = min(bar, n - start)
        chord = np.zeros(seg)
        for nt in notes:
            chord += _tone(rng, _note_hz(root + 12 + nt), seg, int(rng.integers(4, 10)), rng.uniform(1.0, 2.0))
        chord *= _env(seg, 0.02, rng.uniform(0.8, 2.5))
        out[start : start + seg] += 0.25 * chord

    # Bass: root of the chord on each beat.
    for i, start in enumerate(range(0, n, beat)):
        deg = prog[(i // 4) % 4]
        seg = min(beat, n - start)
        out[start : start + seg] += 0.3 * _tone(rng, _note_hz(root + scale[deg]), seg, 6, 1.2) * _env(seg, 0.005, 0.25)

    # Drums: kick on 1 and 3, snare on 2 and 4, hats on eighths.
    for i, start in enumerate(range(0, n, beat)):
        seg = min(int(0.25 * SR), n - start)
        t = np.arange(seg) / SR
        if i % 2 == 0:
            f = 50 + 70 * np.exp(-t / 0.03)
            out[start : start + seg] += 0.6 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.12)
        else:
            noise = rng.normal(0, 1, seg)
            noise = np.convolve(noise, np.ones(4) / 4, mode="same") - np.convolve(noise, np.ones(32) / 32, mode="same")
            out[start : start + seg] += 0.35 * noise * np.exp(-t / 0.07)
        for half in (0, beat // 2):
            s2 = start + half
            if s2 >= n:
                continue
            seg2 = min(int(0.05 * SR), n - s2)
            hat = rng.normal(0, 1, seg2)
            hat = hat - np.convolve(hat, np.ones(3) / 3, mode="same")
            out[s2 : s2 + seg2] += 0.12 * hat * np.exp(-np.arange(seg2) / SR / 0.015)

    rms = np.sqrt(np.mean(out**2)) + 1e-12
    out = out * (0.1 / rms)
    peak = np.max(np.abs(out))
    if peak > 0.98:
        out *= 0.98 / peak
    return out.astype(np.float32)
