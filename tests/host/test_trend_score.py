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


STEADY_CTL = {"s": [("SIREN", "steady")] * 300}


class ScoreTest(unittest.TestCase):
    def test_sides_respect_guard_and_span(self):
        blocks, lo, hi = clip(20.0, 20.5, "closer", "passing")
        approach, recede = score.sides(blocks, lo, hi)
        # 9 s each side (span 10 s minus the 1 s guard), in whole blocks
        self.assertTrue(abs(len(approach) - (score.SPAN_S - score.GUARD_S) / B) <= 2)
        self.assertTrue(abs(len(recede) - (score.SPAN_S - score.GUARD_S) / B) <= 2)
        self.assertEqual(set(approach), {"closer"})
        self.assertEqual(set(recede), {"passing"})
        quiet = [("LISTENING", w) for _, w in blocks]
        self.assertEqual(score.sides(quiet, lo, hi), ([], []))

    def test_all_words_pass(self):
        good = {f"c{i}": clip(20.0, 20.5, "closer", "passing") for i in range(2)}
        r = score.score(good, STEADY_CTL)
        self.assertEqual([r[w]["verdict"] for w in ("closer", "passing", "steady")], ["PASS"] * 3)

    def test_each_word_on_its_own(self):
        # approach reads steady: closer fails, passing still passes, steady fails with closer
        half = {f"c{i}": clip(20.0, 20.5, "steady", "passing") for i in range(2)}
        r = score.score(half, STEADY_CTL)
        self.assertEqual((r["closer"]["verdict"], r["passing"]["verdict"], r["steady"]["verdict"]),
                         ("FAIL", "PASS", "FAIL"))
        # one clip only: two sides are needed, so INCONCLUSIVE (a fail for the product)
        one = {"c0": clip(20.0, 20.5, "closer", "passing")}
        r = score.score(one, STEADY_CTL)
        self.assertEqual((r["closer"]["verdict"], r["passing"]["verdict"]), ("INCONCLUSIVE", "INCONCLUSIVE"))

    def test_empty_denominators_prove_nothing(self):
        # approach sides only (no recede block) and no control SIREN block: INCONCLUSIVE, never PASS
        only = {}
        for i in range(2):
            blocks, lo, hi = clip(20.0, 20.5, "closer", "passing", seconds=20.0)
            only[f"c{i}"] = (blocks, lo, hi)
        r = score.score(only, STEADY_CTL)
        self.assertEqual(r["closer"]["other_side_blocks"], 0)
        self.assertEqual(r["closer"]["verdict"], "INCONCLUSIVE")
        good = {f"c{i}": clip(20.0, 20.5, "closer", "passing") for i in range(2)}
        r = score.score(good, {"quiet": [("LISTENING", "unknown")] * 50})
        self.assertEqual((r["closer"]["verdict"], r["passing"]["verdict"], r["steady"]["verdict"]),
                         ("INCONCLUSIVE", "INCONCLUSIVE", "INCONCLUSIVE"))

    def test_wrong_side_and_controls(self):
        backwards = {f"c{i}": clip(20.0, 20.5, "passing", "closer") for i in range(2)}
        r = score.score(backwards, STEADY_CTL)
        self.assertEqual((r["closer"]["verdict"], r["passing"]["verdict"]), ("FAIL", "FAIL"))
        good = {f"c{i}": clip(20.0, 20.5, "closer", "passing") for i in range(2)}
        loud_ctl = {"s": [("SIREN", "steady")] * 280 + [("SIREN", "closer")] * 20, "t": [("SIREN", "closer")] * 10}
        r = score.score(good, loud_ctl)
        self.assertEqual(r["closer"]["controls_over"], ["t"])
        self.assertEqual(r["closer"]["verdict"], "FAIL")
        self.assertEqual(r["passing"]["verdict"], "PASS")
        # a pass-by side with the word in only half its blocks does not pass
        mixed = {}
        for i in range(2):
            blocks, lo, hi = clip(20.0, 20.5, "closer", "passing")
            blocks = [(s, "steady" if w == "closer" and k % 2 else w) for k, (s, w) in enumerate(blocks)]
            mixed[f"c{i}"] = (blocks, lo, hi)
        self.assertEqual(score.score(mixed, STEADY_CTL)["closer"]["verdict"], "FAIL")


if __name__ == "__main__":
    unittest.main()
