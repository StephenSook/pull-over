"""tests/target/sink_latency.py --rescore: a kept sent.txt must be this harness's click times."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))

import sink_latency  # noqa: E402


def test_only_the_clicks_spacing_is_accepted():
    good = [37 + round((t - sink_latency.CLICKS[0]) * 100) for t in sink_latency.CLICKS]
    assert sink_latency.sent_mismatch(good) == ""
    assert "frames" in sink_latency.sent_mismatch(good[:9])
    assert "start time" in sink_latency.sent_mismatch(good[:5] + [v + 40 for v in good[5:]])
    assert "before" in sink_latency.sent_mismatch([v - 100 for v in good])


def test_every_frame_must_round_from_one_start():
    import random
    rng = random.Random(5)
    for _ in range(200):  # what the harness writes, for any start: always accepted
        t0 = rng.uniform(0, 30)
        assert sink_latency.sent_mismatch([round((t0 + t) * 100) for t in sink_latency.CLICKS]) == ""
    # Codex review round 5: one frame added to every click but the first (1.000 s scored as
    # 1.010 s). Within a frame of the spacing, but no single start rounds to all of them.
    good = [round((0.007 + t) * 100) for t in sink_latency.CLICKS]  # a start the old check let through
    assert "start time" in sink_latency.sent_mismatch(good[:1] + [v + 1 for v in good[1:]])
