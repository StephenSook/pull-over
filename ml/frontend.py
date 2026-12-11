"""Pull Over log-mel front end (reference implementation, numpy).

Every parameter is stated in ml/frontend.md. The C++ front end in src/core must
follow the same steps. Parity target for the front end is closeness (float32
FFTs differ in the last bits); bit-exact parity starts at the int8 input tensor.
"""
from __future__ import annotations

import numpy as np

SAMPLE_RATE = 16000
N_FFT = 1024
HOP = 512
N_BINS = N_FFT // 2 + 1  # 513
N_MELS = 64
F_MIN = 50.0
F_MAX = 8000.0
LOG_EPS = 1e-6
WIN_FRAMES = 32
WIN_SAMPLES = (WIN_FRAMES - 1) * HOP + N_FFT  # 16896 samples, 1.056 s


def hann_periodic(n: int = N_FFT) -> np.ndarray:
    """w[i] = 0.5 - 0.5 cos(2 pi i / n), i = 0..n-1 (periodic, not symmetric)."""
    i = np.arange(n, dtype=np.float64)
    return (0.5 - 0.5 * np.cos(2.0 * np.pi * i / n)).astype(np.float32)


def hz_to_mel(f):
    """HTK: mel = 2595 log10(1 + f / 700)."""
    return 2595.0 * np.log10(1.0 + np.asarray(f, dtype=np.float64) / 700.0)


def mel_to_hz(m):
    return 700.0 * (10.0 ** (np.asarray(m, dtype=np.float64) / 2595.0) - 1.0)


def mel_filterbank() -> np.ndarray:
    """64 x 513 float32 triangular filters, HTK mel, no area normalisation.

    Band b has corners (lo, centre, hi) = edges[b], edges[b+1], edges[b+2], where
    the 66 edges are equally spaced in mel between mel(50 Hz) and mel(8000 Hz).
    Bin k sits at f_k = k * 16000 / 1024 Hz. Weight = max(0, min(rising, falling))
    with rising = (f_k - lo) / (centre - lo) and falling = (hi - f_k) / (hi - centre),
    computed in float64 and stored as float32. Peak value is at most 1.
    """
    edges_hz = mel_to_hz(np.linspace(hz_to_mel(F_MIN), hz_to_mel(F_MAX), N_MELS + 2))
    edges_hz[0], edges_hz[-1] = F_MIN, F_MAX  # exact end points (no round-trip residue)
    fk = np.arange(N_BINS, dtype=np.float64) * SAMPLE_RATE / N_FFT
    fb = np.zeros((N_MELS, N_BINS), dtype=np.float64)
    for b in range(N_MELS):
        lo, c, hi = edges_hz[b], edges_hz[b + 1], edges_hz[b + 2]
        rising = (fk - lo) / (c - lo)
        falling = (hi - fk) / (hi - c)
        fb[b] = np.maximum(0.0, np.minimum(rising, falling))
    return fb.astype(np.float32)


_WINDOW = hann_periodic()
_FB = mel_filterbank()


def pcm16_to_float(x: np.ndarray) -> np.ndarray:
    """int16 PCM to float32 in [-1, 1): x / 32768."""
    return (np.asarray(x, dtype=np.int16).astype(np.float32)) / np.float32(32768.0)


def frames(x: np.ndarray) -> np.ndarray:
    """No padding, no centring: frame i is samples [i*512, i*512 + 1024)."""
    n = 1 + (len(x) - N_FFT) // HOP if len(x) >= N_FFT else 0
    if n <= 0:
        return np.zeros((0, N_FFT), dtype=np.float32)
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    return x[idx].astype(np.float32)


def log_mel(x: np.ndarray) -> np.ndarray:
    """float32 audio at 16 kHz -> (n_frames, 64) float32 log-mel.

    power[k] = |rfft(frame * hann)[k]|^2, k = 0..512 (no scaling by 1/N)
    mel[b]   = sum_k fb[b, k] * power[k]
    out[b]   = ln(mel[b] + 1e-6)
    """
    f = frames(np.asarray(x, dtype=np.float32))
    if len(f) == 0:
        return np.zeros((0, N_MELS), dtype=np.float32)
    spec = np.fft.rfft(f * _WINDOW, n=N_FFT, axis=1)
    power = (spec.real.astype(np.float64) ** 2 + spec.imag.astype(np.float64) ** 2).astype(np.float32)
    mel = power @ _FB.T
    return np.log(mel.astype(np.float32) + np.float32(LOG_EPS)).astype(np.float32)


def windows(lm: np.ndarray, hop_frames: int = 16) -> np.ndarray:
    """(n_frames, 64) -> (n_windows, 32, 64): 32-frame windows every hop_frames frames."""
    if len(lm) < WIN_FRAMES:
        return np.zeros((0, WIN_FRAMES, N_MELS), dtype=np.float32)
    starts = np.arange(0, len(lm) - WIN_FRAMES + 1, hop_frames)
    return np.stack([lm[s : s + WIN_FRAMES] for s in starts]).astype(np.float32)
