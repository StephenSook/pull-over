import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import frontend as fe  # noqa: E402


def test_constants():
    assert (fe.SAMPLE_RATE, fe.N_FFT, fe.HOP, fe.N_MELS, fe.WIN_FRAMES) == (16000, 1024, 512, 64, 32)
    assert fe.WIN_SAMPLES == 16896


def test_hann_is_periodic():
    w = fe.hann_periodic()
    assert w.shape == (1024,) and w[0] == 0.0 and abs(w[512] - 1.0) < 1e-7
    assert abs(w[1] - w[1023]) < 1e-7  # periodic: w[k] == w[N-k]


def test_filterbank_shape_and_corners():
    fb = fe.mel_filterbank()
    assert fb.shape == (64, 513) and fb.dtype == np.float32
    assert fb.min() >= 0.0 and fb.max() <= 1.0
    assert all(fb[b].sum() > 0 for b in range(64))
    # Nothing below 50 Hz (bin 3 = 46.9 Hz) and nothing at Nyquist.
    assert fb[:, :4].sum() == 0.0 and fb[:, 512].sum() == 0.0
    # HTK formula round trip.
    assert abs(fe.mel_to_hz(fe.hz_to_mel(1000.0)) - 1000.0) < 1e-9
    assert abs(fe.hz_to_mel(700.0) - 2595.0 * np.log10(2.0)) < 1e-9


def test_frames_and_tone_peak():
    t = np.arange(fe.WIN_SAMPLES) / fe.SAMPLE_RATE
    x = (0.5 * np.sin(2 * np.pi * 1000.0 * t)).astype(np.float32)
    lm = fe.log_mel(x)
    assert lm.shape == (32, 64)
    edges = fe.mel_to_hz(np.linspace(fe.hz_to_mel(50), fe.hz_to_mel(8000), 66))
    centres = edges[1:-1]
    assert abs(centres[int(np.argmax(lm[10]))] - 1000.0) < 60.0
    assert fe.windows(lm).shape == (1, 32, 64)


def test_torch_matches_numpy():
    import torch

    from model import TorchFrontEnd

    rng = np.random.default_rng(0)
    x = (rng.normal(0, 0.05, (3, fe.WIN_SAMPLES))).astype(np.float32)
    ref = np.stack([fe.log_mel(v) for v in x])
    got = TorchFrontEnd()(torch.from_numpy(x)).numpy()
    assert np.max(np.abs(ref - got)) < 1e-3
