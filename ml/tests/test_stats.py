import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from stats import roc_auc, wilson  # noqa: E402


def test_known_values():
    # Reference values: Newcombe (1998), Table I, method 3 (Wilson score, no continuity correction).
    lo, hi = wilson(81, 263)
    assert lo == pytest.approx(0.2553, abs=5e-5) and hi == pytest.approx(0.3662, abs=5e-5)
    lo, hi = wilson(15, 148)
    assert lo == pytest.approx(0.0624, abs=5e-5) and hi == pytest.approx(0.1605, abs=5e-5)
    lo, hi = wilson(0, 20)
    assert lo == 0.0 and hi == pytest.approx(0.1611, abs=5e-5)
    lo, hi = wilson(1, 29)
    assert lo == pytest.approx(0.0061, abs=5e-5) and hi == pytest.approx(0.1718, abs=5e-5)


def test_symmetry_and_bounds():
    for n in (1, 7, 50, 333):
        for k in range(n + 1):
            lo, hi = wilson(k, n)
            assert 0.0 <= lo <= k / n <= hi <= 1.0
            lo2, hi2 = wilson(n - k, n)
            assert lo == pytest.approx(1 - hi2) and hi == pytest.approx(1 - lo2)


def test_empty_and_invalid():
    assert wilson(0, 0) == (0.0, 1.0)
    with pytest.raises(ValueError):
        wilson(3, 2)
    with pytest.raises(ValueError):
        wilson(-1, 2)
    with pytest.raises(ValueError):
        wilson(1.0, 2)


def test_roc_auc():
    assert roc_auc([3, 4], [1, 2]) == 1.0
    assert roc_auc([1, 2], [3, 4]) == 0.0
    assert roc_auc([1, 1], [1, 1]) == 0.5
    assert roc_auc([2, 0], [1]) == 0.5
    # brute-force cross-check
    import random
    rng = random.Random(5)
    a = [rng.randint(0, 9) for _ in range(40)]
    b = [rng.randint(0, 9) for _ in range(30)]
    brute = sum((x > y) + 0.5 * (x == y) for x in a for y in b) / (len(a) * len(b))
    assert roc_auc(a, b) == pytest.approx(brute)
    with pytest.raises(ValueError):
        roc_auc([], [1])
