"""Run the alarm data scripts in a separate checkout with no downloads."""

import csv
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
        folder = checkout / "alarms-ml3"
        monkeypatch.setattr(sys, "argv", ["make_manifest.py", str(output)])
        main = runpy.run_path(str(folder / "make_manifest.py"))["main"]
        assert main() == 0
        manifest = folder / "manifest.csv"
        assert "123,car,test" in manifest.read_text()
        manifest.write_text("old")
        with monkeypatch.context() as patch:
            write = csv.DictWriter.writerows

            def fail_on_second_file(writer, rows):
                if "why" in writer.fieldnames:
                    raise OSError("write failed")
                return write(writer, rows)

            patch.setattr(csv.DictWriter, "writerows", fail_on_second_file)
            with pytest.raises(OSError, match="write failed"):
                main()
        assert manifest.read_text() == "old"


@pytest.mark.parametrize("rows", [[], [{"id": "123", "kind": "car", "excluded": "missing"}]])
def test_manifest_needs_at_least_one_kept_clip(checkout, monkeypatch, rows):
    folder = checkout / "alarms-ml3"
    outputs = [folder / "manifest.csv", folder / "excluded.csv"]
    for output in outputs:
        output.write_text("old")
    source = checkout / "rows.json"
    source.write_text(json.dumps(rows))
    monkeypatch.setattr(sys, "argv", ["make_manifest.py", str(source)])
    with pytest.raises(SystemExit, match="no accepted clips"):
        runpy.run_path(str(folder / "make_manifest.py"), run_name="__main__")
    assert all(output.read_text() == "old" for output in outputs)


@pytest.mark.parametrize("rc", [1, 0])
def test_failed_or_unreadable_decode_is_not_a_clip(checkout, monkeypatch, capsys, rc):
    def bad_decode(cmd):
        Path(cmd[-1]).write_bytes(b"broken")
        return SimpleNamespace(returncode=rc)

    with pytest.raises(SystemExit) as err:
        fetch(checkout, "ml2", monkeypatch, bad_decode)
    assert err.value.code == 1
    row, = json.loads((checkout / "rows.json").read_text())
    assert "error" in row and "wav_sha256" not in row
    assert " ok " not in capsys.readouterr().out
