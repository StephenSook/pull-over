"""Pure-integer reference for the Pull Over int8 SirenNet. The C++ must match it bit for bit.

Tensors are channel-major: activations [C][H][W], input [32 frames][64 mels] as
one channel, conv weights [out][in][3][3], fc weights [2][C3] (C3 = 32 in runs 1
and 2). All scales are symmetric (zero point 0), so zero padding is the integer 0.

Input quantisation (the only float step, float32 throughout):
    t = (logmel - IN_MU) * IN_K                      # two float32 ops, no FMA
    q = clamp(round_half_away_from_zero(t), -127, 127)
C++: std::round(t) rounds half away from zero.

Each conv layer L (3x3, stride 1, pad 1):
    acc[o][y][x] = B[o] + sum_{i,dy,dx} W[o][i][dy][dx] * in[i][y+dy-1][x+dx-1]   (int32)
    out = clamp(requant(acc, MULT, SHIFT), 0, 127)                             (ReLU folded in)
    then 2x2 max pool, stride 2.
requant(acc, m, s) = (int64(acc) * m + (1 << (s - 1))) >> s   (arithmetic shift: round half up)

Head:
    sum[c]   = sum over the 4 x 8 positions of a3[c]          (int32, max 32 * 127)
    acc[k]   = FC_B[k] + sum_c FC_W[k][c] * sum[c]            (int32)
    logit[k] = clamp(requant(acc[k], FC_MULT, FC_SHIFT), -127, 127)   (int8)
The 1/32 of the average pool is folded into FC_MULT and FC_B.
Index 0 = not_siren, 1 = siren. The exported model calls a siren when
int(logit[1]) - int(logit[0]) > kSirenMarginThreshold. The current threshold is 4.
"""
from __future__ import annotations

import numpy as np

QMIN, QMAX = -127, 127
INT32_MIN, INT32_MAX = -(2**31), 2**31 - 1


def round_half_away(t: np.ndarray) -> np.ndarray:
    """Exact for float32 inputs: the +0.5 is done in float64, which holds it exactly."""
    t64 = np.asarray(t, dtype=np.float32).astype(np.float64)
    return np.sign(t64) * np.floor(np.abs(t64) + 0.5)


def quantize_input(logmel: np.ndarray, mu: np.float32, k: np.float32) -> np.ndarray:
    x = np.asarray(logmel, dtype=np.float32)
    t = (x - np.float32(mu)).astype(np.float32) * np.float32(k)
    t = t.astype(np.float32)
    return np.clip(round_half_away(t), QMIN, QMAX).astype(np.int8)


def requant(acc: np.ndarray, mult: int, shift: int) -> np.ndarray:
    assert 1 <= shift <= 62 and 0 < mult < 2**31
    a = np.asarray(acc, dtype=np.int64)
    return (a * np.int64(mult) + (np.int64(1) << np.int64(shift - 1))) >> np.int64(shift)


def _check_int32(a: np.ndarray, what: str) -> None:
    if a.size and (a.min() < INT32_MIN or a.max() > INT32_MAX):
        raise OverflowError(f"{what}: accumulator leaves int32")


def conv3x3_acc(x: np.ndarray, w: np.ndarray, b: np.ndarray) -> np.ndarray:
    """x int8 [C][H][W], w int8 [O][C][3][3], b int32 [O] -> int32-range acc [O][H][W] (as int64)."""
    c, h, wd = x.shape
    xp = np.zeros((c, h + 2, wd + 2), dtype=np.int64)
    xp[:, 1:-1, 1:-1] = x
    acc = np.zeros((w.shape[0], h, wd), dtype=np.int64) + b.astype(np.int64)[:, None, None]
    w64 = w.astype(np.int64)
    for dy in range(3):
        for dx in range(3):
            patch = xp[:, dy : dy + h, dx : dx + wd]  # [C][H][W]
            acc += np.einsum("oc,chw->ohw", w64[:, :, dy, dx], patch)
    _check_int32(acc, "conv")
    return acc


def maxpool2(x: np.ndarray) -> np.ndarray:
    c, h, w = x.shape
    return x.reshape(c, h // 2, 2, w // 2, 2).max(axis=(2, 4))


def forward(q_in: np.ndarray, p: dict, trace: dict | None = None) -> np.ndarray:
    """q_in int8 [32][64] -> int8 logits [2]. p holds the exported integer parameters."""
    a = np.asarray(q_in, dtype=np.int8)[None, :, :]
    for i in (1, 2, 3):
        acc = conv3x3_acc(a, p[f"conv{i}_w"], p[f"conv{i}_b"])
        y = np.clip(requant(acc, p[f"conv{i}_mult"], p[f"conv{i}_shift"]), 0, QMAX).astype(np.int8)
        a = maxpool2(y)
        if trace is not None:
            trace[f"conv{i}_acc_absmax"] = int(np.abs(acc).max())
            trace[f"a{i}"] = a
    s = a.astype(np.int64).sum(axis=(1, 2))  # [32]
    acc = p["fc_b"].astype(np.int64) + p["fc_w"].astype(np.int64) @ s
    _check_int32(acc, "fc")
    if trace is not None:
        trace["gap_sum"] = s
        trace["fc_acc"] = acc
    return np.clip(requant(acc, p["fc_mult"], p["fc_shift"]), QMIN, QMAX).astype(np.int8)


def forward_batch(q: np.ndarray, p: dict) -> np.ndarray:
    return np.stack([forward(x, p) for x in q])


def choose_mult_shift(m: float) -> tuple[int, int]:
    """Real multiplier m > 0 -> (mult, shift) with mult in [2^30, 2^31) and m ~= mult / 2^shift."""
    if not (0.0 < m < 2.0**30):
        raise ValueError(f"multiplier out of range: {m}")
    e = int(np.floor(np.log2(m)))
    shift = 30 - e
    mult = int(round(m * 2.0**shift))
    if mult >= 2**31:
        mult //= 2
        shift -= 1
    if not (1 <= shift <= 62):
        raise ValueError(f"shift out of range for m={m}: {shift}")
    return mult, shift


def load_qparams(path) -> dict:
    """Load qparams.npz with the exact types the reference expects."""
    z = np.load(path)
    p = {}
    for k in z.files:
        v = z[k]
        if k.endswith(("_mult", "_shift")):
            p[k] = int(v)
        elif k in ("in_mu", "in_k"):
            p[k] = np.float32(v)
        else:
            p[k] = v.copy()
    return p
