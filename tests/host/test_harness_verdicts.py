"""Guest test harnesses must not pass on something that did not happen: a kill that missed, a
video that was not made, or a log that calls changed code clean. No guest runs here."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
sys.path.insert(0, str(ROOT / "host"))

import film_take_po  # noqa: E402
import live  # noqa: E402
import run  # noqa: E402
import snd_loss  # noqa: E402
import wow  # noqa: E402


@pytest.mark.parametrize("slayed, kind", [(1, snd_loss.REFUSED), (0, snd_loss.TRIAL_BAD), (2, snd_loss.TRIAL_BAD)])
def test_a_sound_trial_counts_only_when_its_kill_ended_one_io_snd(slayed, kind):
    assert snd_loss.trial_kind(f"pullctl_rc=1 slayed={slayed}", "status input=wav", []) == kind


def test_a_sound_trial_with_no_output_is_bad():
    assert snd_loss.trial_kind("", "status input=wav", []) == snd_loss.TRIAL_BAD


@pytest.mark.parametrize("rows, back", [
    (["  4711 proc/boot/io-snd"], False),                             # the old one still runs
    (["  4711 proc/boot/io-snd", "  4712 proc/boot/io-snd"], False),  # beside a second one
    ([], False),
    (["  4712 proc/boot/io-snd"], True),
])
def test_io_snd_is_back_only_under_a_new_pid(rows, back, monkeypatch):
    monkeypatch.setattr(snd_loss.snd_check, "guest", lambda cmd: (0 if rows else 1, "\n".join(rows)))
    monkeypatch.setattr(snd_loss.time, "sleep", lambda s: None)
    assert snd_loss.iosnd_back(["4711"], timeout=0.05) is back


@pytest.mark.parametrize("old", [[], ["4711", "4712"]])
def test_io_snd_cannot_be_back_without_one_pid_from_before(old, monkeypatch):
    monkeypatch.setattr(snd_loss.snd_check, "guest", lambda cmd: (0, "  4713 proc/boot/io-snd"))
    monkeypatch.setattr(snd_loss.time, "sleep", lambda s: None)
    assert snd_loss.iosnd_back(old, timeout=0.05) is False


@pytest.mark.parametrize("states, ok", [
    (["SIREN", "CLEARING", "NO_SOUND", "NO_SOUND"], True),
    (["NO_SOUND"], True),
    (["SIREN", "HELD", "NO_SOUND"], True),
    (["SIREN", "HELD"], False),
    (["NO_SOUND", "HELD"], False),
    (["SIREN", "SIREN"], False),
    (["SIREN", "STATE_DOWN", "SIREN"], False),
    (["SIREN", "STATE_DOWN", "NO_SOUND"], False),
    (["NO_SOUND", "SIREN"], False),
    ([], False),
])
def test_wow_warning_is_over_only_on_fresh_calm_states(states, ok):
    old = [{"seq": 1, "state": "LISTENING"}]  # before the clip ended: never counts
    assert wow.cleared(old + [{"seq": 10 + i, "state": st} for i, st in enumerate(states)], 5)[0] is ok


GONE = "stop_rc=0\nslm_lists=0\ntunes_procs=0"


@pytest.mark.parametrize("out, ok", [
    (GONE, True),
    (GONE.replace("stop_rc=0", "slmctl: unable to open SLM interface\nstop_rc=1"), False),
    (GONE.replace("slm_lists=0", "slm_lists=1"), False),
    (GONE.replace("tunes_procs=0", "tunes_procs=1"), False),
    ("", False),
])
def test_the_slm_stereo_is_stopped_only_when_slm_says_so(out, ok, monkeypatch):
    monkeypatch.setattr(live, "guest", lambda cmd: (0, out))
    assert live.stop_slm_stereo()[0] is ok


@pytest.mark.parametrize("dash, steps, console, video, rc", [
    (True, 0, 0, 0, 0), (True, 0, 0, 1, 1), (True, 0, 0, None, 1), (False, 0, 0, None, 0), (False, 1, 0, None, 1),
])
def test_a_film_take_needs_every_video(dash, steps, console, video, rc):
    assert film_take_po.verdict(dash, steps, console, video) == rc


@pytest.mark.parametrize("changed", ["gate/src/main.rs", "host/framed_send.py", "tools/guest.py", "src/mic/main.cpp"])
def test_a_change_in_any_code_a_test_runs_is_dirty(changed, tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", *args], cwd=tmp_path, check=True,
                       capture_output=True)

    path = tmp_path / changed
    path.parent.mkdir(parents=True)
    path.write_text("one\n")
    git("init")
    git("add", changed)
    git("commit", "-m", "one")
    monkeypatch.setattr(run, "ROOT", tmp_path)
    assert run.code_state() == "clean"
    path.write_text("two\n")
    assert run.code_state() == "dirty"
