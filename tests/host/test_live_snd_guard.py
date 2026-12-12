"""The live io-snd harness's audio guard: it must fail closed, and its override must stay narrow.

tests/target/live_snd.py unmutes the Mac speaker only when no other app plays audio (macOS
"Playing audio" assertions from `pmset -g assertions`). A guard that cannot read pmset must count
that as audio playing (a "Playing audio" row it cannot parse too), and --allow-audio-pid with
--allow-audio-app must let exactly one pid through, under the app name bound before the run
starts (ps), even when that pid is not playing at the start. No pmset and no ps run here:
subprocess.run and app_of are replaced.

LIVE_SND_PATH=<file> runs the same checks against another copy of the harness (the red run uses
the copy from before the fix).
"""
from __future__ import annotations

import importlib.util
import inspect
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
PARENS = '   pid 900(Foo (Bar)): [0x3] 00:00:02 NoIdleSleepAssertion named: "Playing audio"  \n'
GARBLED = '   something else entirely named: "Playing audio"  \n'


def fake_pmset(monkeypatch, stdout="", rc=0, raises=None):
    def run(cmd, *a, **k):
        assert cmd[:2] == ["pmset", "-g"]
        if raises:
            raise raises
        return subprocess.CompletedProcess(cmd, rc, stdout=stdout, stderr="")

    monkeypatch.setattr(L.subprocess, "run", run)


def make_allow(monkeypatch, pid, app_now="Google Chrome"):
    """An override for `pid` and Google Chrome, as the harness builds it at the start, with ps
    saying the pid runs `app_now`. Returns (allow, started): started is False when the harness
    would refuse to start. Works on the version before the fix too (no app name, no binding)."""
    if hasattr(L, "app_of"):
        monkeypatch.setattr(L, "app_of", lambda p: app_now if p == pid else None)
    if "app" in inspect.signature(L.Allow).parameters:
        allow = L.Allow(pid, "test", "Google Chrome")
    else:
        allow = L.Allow(pid, "test")
    started = not allow.bind() if hasattr(allow, "bind") else True
    return allow, started


def busy(monkeypatch=None, allow_pid=None):
    """What the harness's start check sees as other audio playing (works on both versions)."""
    if hasattr(L, "Allow"):
        if allow_pid is None:
            allow = L.Allow(None, None)
        else:
            allow, _ = make_allow(monkeypatch, allow_pid)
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


def test_a_row_that_does_not_parse_fails_closed(monkeypatch):
    fake_pmset(monkeypatch, HEADER + GARBLED)
    _, seen = busy()
    assert seen, "a Playing audio row the guard cannot read must stop the run"


def test_an_app_name_with_parentheses_is_seen(monkeypatch):
    fake_pmset(monkeypatch, HEADER + PARENS)
    _, seen = busy()
    assert seen == {"Foo (Bar) (pid 900)"}


def test_override_binds_the_app_before_the_run_even_when_not_playing(monkeypatch):
    if not hasattr(L, "Allow"):
        pytest.skip("this version has no override")
    fake_pmset(monkeypatch, HEADER)  # pid 694 is not playing at the start
    allow, started = make_allow(monkeypatch, 694)
    assert started
    assert allow.foreign(L.playing_now()) == set()  # the start check
    # Later another app plays under that pid: it must stop the run, not be bound as the app.
    assert allow.foreign({(694, "Safari")}) == {"Safari (pid 694)"}
    assert allow.foreign({(694, "Google Chrome")}) == set()


def test_override_refuses_to_start_when_the_pid_runs_another_app(monkeypatch):
    if not hasattr(L, "Allow"):
        pytest.skip("this version has no override")
    fake_pmset(monkeypatch, HEADER)
    _, started = make_allow(monkeypatch, 694, app_now="Safari")
    assert not started, "the pid runs Safari, not Google Chrome: the run must not start"
    _, started = make_allow(monkeypatch, 694, app_now=None)
    assert not started, "no process with that pid: the run must not start"


def test_override_lets_only_that_pid_and_app_through(monkeypatch):
    if not hasattr(L, "Allow"):
        pytest.skip("this version has no override")
    fake_pmset(monkeypatch, HEADER + CHROME)
    allow, seen = busy(monkeypatch, 694)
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
