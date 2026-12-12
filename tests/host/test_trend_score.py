"""ml/trend/score.py, the trend's pre-registered scorer, on hand-made block lists.

    python3 -m pytest -q tests/host/test_trend_score.py
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ml" / "trend"))
import score  # noqa: E402

B = score.BLOCK_S


def clip(t_lo, t_hi, approach_word, recede_word, seconds=40.0):
    """A clip SIREN throughout; approach_word before the crossing, recede_word after it."""
    n = int(seconds / B)
    blocks = []
    for k in range(n):
        t = (k + 0.5) * B
        blocks.append(("SIREN", approach_word if t < t_lo else recede_word if t > t_hi else "unknown"))
    return blocks, t_lo, t_hi


class ScoreTest(unittest.TestCase):
    def test_sides_respect_guard_and_span(self):
        blocks, lo, hi = clip(20.0, 20.5, "closer", "passing")
        approach, recede = score.sides(blocks, lo, hi)
        # 9 s each side (span 10 s minus the 1 s guard), in whole blocks
        self.assertTrue(abs(len(approach) - (score.SPAN_S - score.GUARD_S) / B) <= 2)
        self.assertTrue(abs(len(recede) - (score.SPAN_S - score.GUARD_S) / B) <= 2)
        self.assertEqual(set(approach), {"closer"})
        self.assertEqual(set(recede), {"passing"})
        # LISTENING blocks are never scored
        quiet = [("LISTENING", w) for _, w in blocks]
        self.assertEqual(score.sides(quiet, lo, hi), ([], []))

    def test_pass_fail_inconclusive(self):
        good = {f"c{i}": clip(20.0, 20.5, "closer", "passing") for i in range(4)}
        steady_ctl = {"s": [("SIREN", "steady")] * 300}
        self.assertEqual(score.score(good, steady_ctl)["verdict"], "PASS")
        # too few scorable clips: INCONCLUSIVE, never PASS
        self.assertEqual(score.score(dict(list(good.items())[:3]), steady_ctl)["verdict"], "INCONCLUSIVE")
        # a backwards trend fails
        bad = {f"c{i}": clip(20.0, 20.5, "passing", "closer") for i in range(4)}
        self.assertEqual(score.score(bad, steady_ctl)["verdict"], "FAIL")
        # a control that says closer fails
        self.assertEqual(score.score(good, {"s": [("SIREN", "closer")] * 300})["verdict"], "FAIL")
        # all unknown: no side passes
        none = {f"c{i}": clip(20.0, 20.5, "unknown", "unknown") for i in range(4)}
        self.assertEqual(score.score(none, steady_ctl)["verdict"], "FAIL")


if __name__ == "__main__":
    unittest.main()
