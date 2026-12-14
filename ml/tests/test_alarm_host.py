"""Host cases for the new alarm and siren clips."""

import csv
import importlib.util
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("host_eval", ROOT / "ml/alarms-ml3/host_eval.py")
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)


def test_watch_uses_the_full_song_and_delays_only_the_microphone(tmp_path, monkeypatch):
    song = np.arange(1, 40 * host.SR + 1, dtype=np.int32)
    outputs = {}
    monkeypatch.setattr(host, "read", lambda path: song)
    monkeypatch.setattr(host, "write", lambda path, x: outputs.update({path.name: x}))
    monkeypatch.setattr(host.p3, "alarms", lambda: [])
    monkeypatch.setattr(host.p3, "onsets", lambda: [])
    rows = host.items(tmp_path)
    assert len(rows) == 6
    for row in rows:
        ref, mic = outputs[row["ref"]], outputs[row["mic"]]
        assert len(ref) == len(mic) == 625 * host.prereg2.BLOCK
        np.testing.assert_array_equal(ref, song)
        assert not mic[:host.DELAY].any()
        np.testing.assert_array_equal(mic[host.DELAY:], song[:-host.DELAY])


def test_host_merge_needs_every_case_once_per_condition_and_build():
    with (ROOT / "evidence/prereg-2026-12-12-ml3/host/runs.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert host.summarize(rows)[0] == 1
    alarm = next(r for r in rows if r["build"] == "b3" and r["set"] == "alarms")
    alarm["false_alarms"] = str(int(alarm["false_alarms"]) + 1)
    assert host.summarize(rows)[0] == 0
    pair = [r for r in rows if r["case"] == alarm["case"] and r["cond"] == alarm["cond"]]
    assert len(pair) == 2
    assert host.summarize(pair)[0] == 1
    rows[-1] = rows[-2]
    assert host.summarize(rows)[0] == 1
