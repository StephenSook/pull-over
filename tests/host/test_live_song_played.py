"""tests/target/live.py song_played(): the stereo's song must sound from its start to its stop."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))

import live  # noqa: E402


def test_the_song_must_start_early_and_never_stop():
    assert live.song_played([True] * 41, 20)[0]
    assert live.song_played([False] * 3 + [True] * 30, 20)[0]
    assert not live.song_played([True] * 8 + [False] * 20 + [True] * 12, 20)[0]  # stopped mid-run
    assert not live.song_played([False] * 12 + [True] * 30, 20)[0]  # started late
    assert not live.song_played([True] * 19, 20)[0]  # shorter than the listening time
    assert not live.song_played([], 20)[0]  # no recording
