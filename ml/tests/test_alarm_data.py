"""Run the alarm data scripts in a separate checkout with no downloads."""

import json
import runpy
import shutil
import subprocess
import sys
import time
import urllib.request
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

ML = Path(__file__).resolve().parents[1]


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    ml = tmp_path / "checkout/ml"
    for script in ("alarms-ml2/fetch.py", "alarms-ml3/fetch.py", "alarms-ml3/make_manifest.py",
                   "alarms-ml3/spectrograms.py"):
        dest = ml / script
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ML / script, dest)
    return ml


def fetch(ml, version, monkeypatch, decode):
    page = b"creativecommons.org/publicdomain/zero/1.0 https://cdn.freesound.org/previews/1/123_4-hq.mp3"
    replies = iter([page, b"ID3" + bytes(2048)])
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, **kw: SimpleNamespace(
        read=lambda: next(replies), geturl=lambda: req.full_url))
    monkeypatch.setattr(time, "sleep", lambda delay: None)
    monkeypatch.setattr(subprocess, "run", decode)
    selection = ml / "selection.txt"
    selection.write_text("car 123\n")
    output = ml / "rows.json"
    script = ml / f"alarms-{version}/fetch.py"
    monkeypatch.setattr(sys, "argv", [str(script), str(selection), str(output)])
    runpy.run_path(str(script), run_name="__main__")
    return output


@pytest.mark.parametrize("version", ["ml2", "ml3"])
def test_fetch_and_read_in_same_checkout(checkout, version, monkeypatch):
    def decode(cmd):
        with wave.open(cmd[-1], "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", ""))
            w.writeframes(bytes(32000))
        return SimpleNamespace(returncode=0)

    output = fetch(checkout, version, monkeypatch, decode)
    raw = checkout / f"data/raw/alarm-{version}"
    assert (raw / "freesound-123-16k.wav").is_file()
    assert json.loads(output.read_text())[0]["wav_seconds"] == 1
    if version == "ml3":
        for script in ("make_manifest.py", "spectrograms.py"):
            assert runpy.run_path(str(checkout / "alarms-ml3" / script))["RAW"] == raw
