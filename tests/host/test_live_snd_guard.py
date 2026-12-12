"""The live io-snd harness's audio guard: it must fail closed, and its override must stay narrow.

tests/target/live_snd.py unmutes the Mac speaker only when no other app plays audio (macOS
"Playing audio" assertions from `pmset -g assertions`). A guard that cannot read pmset must count
that as audio playing, and --allow-audio-pid must let exactly one pid through, under the app name
it had when the run started. No pmset is run here: subprocess.run is replaced.

LIVE_SND_PATH=<file> runs the same checks against another copy of the harness (the red run uses
the copy from before the fix).
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
sys.path.insert(0, str(ROOT / "host"))


def load():
    path = Path(os.environ.get("LIVE_SND_PATH", ROOT / "tests" / "target" / "live_snd.py"))
    spec = importlib.util.spec_from_file_location("live_snd_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


L = load()

HEADER = "2026-12-11 21:00:00 -0500 \nAssertion status system-wide:\n   UserIsActive 1\nListed by owning process:\n"
CHROME = '   pid 694(Google Chrome): [0x1] 00:01:15 NoIdleSleepAssertion named: "Playing audio"  \n'
MUSIC = '   pid 812(Music): [0x2] 00:00:05 NoIdleSleepAssertion named: "Playing audio"  \n'


def fake_pmset(monkeypatch, stdout="", rc=0, raises=None):
    def run(cmd, *a, **k):
        assert cmd[:2] == ["pmset", "-g"]
        if raises:
            raise raises
        return subprocess.CompletedProcess(cmd, rc, stdout=stdout, stderr="")

    monkeypatch.setattr(L.subprocess, "run", run)


def busy(allow_pid=None):
    """What the harness's start check sees as other audio playing (works on both versions)."""
    if hasattr(L, "Allow"):
        allow = L.Allow(allow_pid, "test" if allow_pid is not None else None)
        return allow, allow.foreign(L.playing_now())
    assert allow_pid is None
    return None, L.foreign_audio()


@pytest.mark.parametrize("case", ["exit 1", "no answer", "raises"])
def test_unreadable_pmset_counts_as_audio_playing(monkeypatch, case):
    if case == "exit 1":
        fake_pmset(monkeypatch, stdout="", rc=1)
    elif case == "no answer":
        fake_pmset(monkeypatch, stdout="something else\n")
    else:
        fake_pmset(monkeypatch, raises=OSError("no pmset"))
    try:
        _, seen = busy()
    except OSError:
        pytest.fail("the guard raised instead of failing closed")
    assert seen, "an unreadable pmset must stop the run"


def test_other_app_playing_stops_the_run(monkeypatch):
    fake_pmset(monkeypatch, HEADER + MUSIC)
    _, seen = busy()
    assert seen == {"Music (pid 812)"}


def test_nothing_playing_lets_the_run_start(monkeypatch):
    fake_pmset(monkeypatch, HEADER)
    _, seen = busy()
    assert seen == set()


def test_override_lets_only_that_pid_and_app_through(monkeypatch):
    if not hasattr(L, "Allow"):
        pytest.skip("this version has no override")
    fake_pmset(monkeypatch, HEADER + CHROME)
    allow, seen = busy(694)
    assert seen == set()
    assert allow.foreign({(694, "Google Chrome"), (812, "Music")}) == {"Music (pid 812)"}
    assert allow.foreign({(695, "Google Chrome")}) == {"Google Chrome (pid 695)"}  # a new pid
    assert allow.foreign({(694, "Safari")}) == {"Safari (pid 694)"}  # the pid reused by another app
    assert allow.foreign(None)  # still fails closed


def test_watcher_that_dies_is_reported(monkeypatch):
    if not hasattr(L, "Allow"):
        pytest.skip("this version's watcher has no error state")
    fake_pmset(monkeypatch, raises=RuntimeError("boom"))
    monkeypatch.setattr(L, "playing_now", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    w = L.AudioWatch(L.Allow(None, None))
    w.start()
    w.join(5)
    assert not w.is_alive() and w.error.startswith("RuntimeError")
