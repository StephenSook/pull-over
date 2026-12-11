"""Float model and a torch copy of the front end (for fast training only).

The numpy front end in frontend.py is the reference; tests/test_frontend.py checks
that this torch copy agrees with it.
"""
from __future__ import annotations

import numpy as np
import torch
from torch import nn

import frontend as fe

CHANNELS = (8, 16, 32)
N_CLASSES = 2  # index 0 = not_siren, 1 = siren


class SirenNet(nn.Module):
    """3 x [conv 3x3 pad 1, ReLU, max-pool 2x2], global average pool, linear to 2.

    Widths default to 8, 16, 32 (runs 1 and 2).

    Input (B, 1, 32 frames, 64 mels), already normalised: (logmel - mu) / sigma.
    """

    def __init__(self, channels: tuple[int, int, int] = CHANNELS, dropout: float = 0.0) -> None:
        super().__init__()
        c1, c2, c3 = channels
        self.channels = (c1, c2, c3)
        self.conv1 = nn.Conv2d(1, c1, 3, padding=1)
        self.conv2 = nn.Conv2d(c1, c2, 3, padding=1)
        self.conv3 = nn.Conv2d(c2, c3, 3, padding=1)
        self.fc = nn.Linear(c3, N_CLASSES)
        self.pool = nn.MaxPool2d(2)
        # Training only: dropout on the pooled vector. No parameters; a no-op in eval(),
        # so the int8 export is unchanged.
        self.drop = nn.Dropout(dropout)

    def features(self, x: torch.Tensor) -> list[torch.Tensor]:
        a1 = self.pool(torch.relu(self.conv1(x)))
        a2 = self.pool(torch.relu(self.conv2(a1)))
        a3 = self.pool(torch.relu(self.conv3(a2)))
        return [a1, a2, a3]

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        a3 = self.features(x)[-1]
        return self.fc(self.drop(a3.mean(dim=(2, 3))))


def n_params(m: nn.Module) -> int:
    return sum(p.numel() for p in m.parameters())


def channels_of(state: dict) -> tuple[int, int, int]:
    """Layer widths of a saved SirenNet state dict (run 1 and run 2 are 8, 16, 32)."""
    return tuple(int(state[f"conv{i}.weight"].shape[0]) for i in (1, 2, 3))  # type: ignore[return-value]


def from_state(state: dict) -> SirenNet:
    """A SirenNet in eval mode with the widths and weights of a saved state dict."""
    net = SirenNet(channels_of(state))
    net.load_state_dict(state)
    net.eval()
    return net


class TorchFrontEnd(nn.Module):
    """Same steps as frontend.log_mel, batched: (B, 16896) audio -> (B, 32, 64)."""

    def __init__(self) -> None:
        super().__init__()
        self.register_buffer("window", torch.from_numpy(fe.hann_periodic()))
        self.register_buffer("fb_t", torch.from_numpy(np.ascontiguousarray(fe.mel_filterbank().T)))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        fr = x.unfold(1, fe.N_FFT, fe.HOP) * self.window
        spec = torch.fft.rfft(fr, n=fe.N_FFT, dim=-1)
        power = spec.real.square() + spec.imag.square()
        return torch.log(power @ self.fb_t + fe.LOG_EPS)
