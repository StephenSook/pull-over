"""Wilson score interval (stdlib only)."""
from __future__ import annotations

import math

Z95 = 1.959963984540054  # two-sided 95% normal quantile


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    """Wilson score interval for k successes in n trials. Returns (low, high).

    n == 0 returns (0.0, 1.0): no data, no information.
    """
    if not (isinstance(k, int) and isinstance(n, int)) or n < 0 or k < 0 or k > n:
        raise ValueError(f"need integers 0 <= k <= n, got k={k!r} n={n!r}")
    if n == 0:
        return 0.0, 1.0
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    centre = (p + z2 / (2 * n)) / denom
    half = (z / denom) * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n))
    lo = 0.0 if k == 0 else max(0.0, centre - half)  # exact at the edges (no rounding residue)
    hi = 1.0 if k == n else min(1.0, centre + half)
    return lo, hi


def roc_auc(pos, neg) -> float:
    """Area under the ROC curve = P(random pos score > random neg score), ties count 1/2.

    Exact pairwise count via sorting (O(n log n)); stdlib only.
    """
    pos, neg = sorted(float(v) for v in pos), sorted(float(v) for v in neg)
    if not pos or not neg:
        raise ValueError("need at least one positive and one negative score")
    import bisect

    wins = 0.0
    for v in pos:
        lo = bisect.bisect_left(neg, v)
        hi = bisect.bisect_right(neg, v)
        wins += lo + 0.5 * (hi - lo)
    return wins / (len(pos) * len(neg))
