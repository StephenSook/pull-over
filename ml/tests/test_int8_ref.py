"""int8_ref.py against a separate plain-Python-integer implementation."""
import sys
from pathlib import Path

import numpy as np
import pytest

ML = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML))
import int8_ref as q8  # noqa: E402


def naive_requant(acc: int, m: int, s: int) -> int:
    return (acc * m + (1 << (s - 1))) >> s  # Python ints: >> is floor, exact


def naive_forward(x, p):
    """Plain nested loops on Python ints; shares no code with int8_ref.forward."""
    a = [[[int(v) for v in row] for row in x]]  # [C=1][32][64]
    for i in (1, 2, 3):
        w, b = p[f"conv{i}_w"].tolist(), p[f"conv{i}_b"].tolist()
        m, s = p[f"conv{i}_mult"], p[f"conv{i}_shift"]
        cin, h, wd = len(a), len(a[0]), len(a[0][0])
        out = []
        for o in range(len(w)):
            plane = []
            for y in range(h):
                row = []
                for xx in range(wd):
                    acc = b[o]
                    for c in range(cin):
                        for dy in range(3):
                            for dx in range(3):
                                yy, xq = y + dy - 1, xx + dx - 1
                                if 0 <= yy < h and 0 <= xq < wd:
                                    acc += w[o][c][dy][dx] * a[c][yy][xq]
                    assert -(2**31) <= acc < 2**31
                    row.append(min(127, max(0, naive_requant(acc, m, s))))
                plane.append(row)
            out.append(plane)
        a = [[[max(pl[2 * y][2 * xx], pl[2 * y][2 * xx + 1], pl[2 * y + 1][2 * xx], pl[2 * y + 1][2 * xx + 1])
               for xx in range(len(pl[0]) // 2)] for y in range(len(pl) // 2)] for pl in out]
    sums = [sum(sum(r) for r in pl) for pl in a]
    logits = []
    for k in range(2):
        acc = int(p["fc_b"][k]) + sum(int(p["fc_w"][k][c]) * sums[c] for c in range(len(sums)))
        logits.append(min(127, max(-127, naive_requant(acc, p["fc_mult"], p["fc_shift"]))))
    return logits


def random_params(seed):
    rng = np.random.default_rng(seed)
    p = {}
    for i, (o, c) in enumerate(((8, 1), (16, 8), (32, 16)), start=1):
        p[f"conv{i}_w"] = rng.integers(-127, 128, (o, c, 3, 3)).astype(np.int8)
        p[f"conv{i}_b"] = rng.integers(-20000, 20000, o).astype(np.int32)
        p[f"conv{i}_mult"], p[f"conv{i}_shift"] = q8.choose_mult_shift(float(rng.uniform(1e-4, 5e-3)))
    p["fc_w"] = rng.integers(-127, 128, (2, 32)).astype(np.int8)
    p["fc_b"] = rng.integers(-5000, 5000, 2).astype(np.int32)
    p["fc_mult"], p["fc_shift"] = q8.choose_mult_shift(float(rng.uniform(1e-4, 1e-2)))
    return p


def inputs(seed):
    rng = np.random.default_rng(seed)
    yield rng.integers(-127, 128, (32, 64)).astype(np.int8)
    yield np.full((32, 64), 127, np.int8)
    yield np.full((32, 64), -127, np.int8)
    yield np.zeros((32, 64), np.int8)


def test_requant_rounding_is_half_up():
    half = 2**30  # m / 2^31 = 0.5
    assert int(q8.requant(np.array([3]), half, 31)[0]) == 2  # 1.5 -> 2
    assert int(q8.requant(np.array([-3]), half, 31)[0]) == -1  # -1.5 -> -1
    assert int(q8.requant(np.array([-5]), half, 31)[0]) == -2  # -2.5 -> -2
    assert int(q8.requant(np.array([4]), half, 31)[0]) == 2


def test_round_half_away():
    t = np.array([0.5, -0.5, 1.5, -1.5, 2.5, np.nextafter(np.float32(0.5), np.float32(0)), 126.5, -127.49], np.float32)
    assert q8.round_half_away(t).tolist() == [1, -1, 2, -2, 3, 0, 127, -127]


def test_choose_mult_shift():
    for m in (1e-6, 3.3e-4, 0.0123, 0.5, 0.99999, 1.0, 7.25):
        mult, shift = q8.choose_mult_shift(m)
        assert 2**30 <= mult < 2**31 and 1 <= shift <= 62
        assert abs(mult / 2.0**shift - m) <= m * 2.0**-30


@pytest.mark.parametrize("seed", [1, 2])
def test_forward_matches_naive_random_params(seed):
    p = random_params(seed)
    for x in inputs(seed):
        assert q8.forward(x, p).tolist() == naive_forward(x, p)


TRAINED = sorted((ML / "runs").glob("*/qparams.npz"))


@pytest.mark.skipif(not TRAINED, reason="no trained qparams on this machine")
@pytest.mark.parametrize("path", TRAINED, ids=lambda p: p.parent.name)
def test_forward_matches_naive_trained_params(path):
    p = q8.load_qparams(path)
    for x in inputs(3):
        assert q8.forward(x, p).tolist() == naive_forward(x, p)
