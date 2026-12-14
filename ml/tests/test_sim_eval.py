import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sim_eval  # noqa: E402


def test_median_lead_averages_the_two_middle_hits(tmp_path):
    path = tmp_path / "results.jsonl"
    rows = [dict(kind=kind, code="base", gate="on", ai="off", mode="headroom", drop=0,
                 group="song", ratio=0, onset=32, first_siren=32 + lead)
            for kind in ("pos", "alone") for lead in (5, 6, 9)]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    cells = [line.split("|")[-2].strip() for line in sim_eval.report(path).splitlines()
             if line.startswith("| base |")]
    assert cells == ["5.5", "5.5"]


@pytest.fixture
def dev(tmp_path, monkeypatch):
    monkeypatch.setattr(sim_eval, "SIM", tmp_path)
    monkeypatch.delenv("PO_SIM_HOP", raising=False)
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/bins.json").write_text(json.dumps(dict(base_hop=16, lane_hop=16, lane_dirty=False)))
    (tmp_path / "dev").mkdir()
    return tmp_path / "dev"


def test_no_items_or_no_matching_jobs(dev):
    items = dev / "items.jsonl"
    items.write_text("")
    with pytest.raises(SystemExit, match="empty"):
        sim_eval.run("dev", True, None)
    items.write_text(json.dumps(dict(kind="pos", mode="clamp", name="clamped")))
    with pytest.raises(SystemExit, match="no jobs"):
        sim_eval.run("dev", False, None, fast=True)
    assert not (dev / "results.jsonl").exists()


def test_failed_job_leaves_no_partial_result(dev, monkeypatch):
    out = dev / "results.jsonl"
    (dev / "items.jsonl").write_text(json.dumps(dict(kind="neg", name="song")))

    def fail(*args):
        raise SystemExit("failed job")

    monkeypatch.setattr(sim_eval, "run_one", fail)
    with pytest.raises(SystemExit, match="failed job"):
        sim_eval.run("dev", True, None)
    assert not out.exists()
    monkeypatch.setattr(sim_eval, "run_one", lambda *args: {"warnings": 0})
    sim_eval.run("dev", True, None)
    rows = sim_eval.load_results(out)
    assert len(rows) == len([c for c in sim_eval.conditions(dict(base_hop=16, lane_hop=16), True)
                             if c["mode"] == "headroom"])
    with pytest.raises(SystemExit, match="exists"):
        sim_eval.run("dev", True, None)
    monkeypatch.setattr(sim_eval, "run_one", fail)
    with pytest.raises(SystemExit, match="failed job"):
        sim_eval.run("dev", False, None)
    assert sim_eval.load_results(out) == rows
