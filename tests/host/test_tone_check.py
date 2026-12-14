"""Check automatic tone selection against a quieter second tone."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "host"))

import tone_check  # noqa: E402


def test_loudest_window_includes_samples_between_zero_crossings():
    rate = 16_000
    loud = [round(15_000 * math.sin(math.tau * 1000 * i / rate)) for i in range(rate)]
    quiet = [round(100 * math.cos(math.tau * 700 * i / rate)) for i in range(rate)]
    window, start = tone_check.loudest_window(loud + quiet, rate, 0, 1)
    assert start == 0
    assert window == loud
