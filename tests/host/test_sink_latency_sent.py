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
    assert "spacing" in sink_latency.sent_mismatch(good[:5] + [v + 40 for v in good[5:]])
    assert "before" in sink_latency.sent_mismatch([v - 100 for v in good])
