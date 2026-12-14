"""Check the scenario exit status without a guest."""
import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("run_s0", ROOT / "probes/s0/run_s0.py")
run_s0 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_s0)


def test_run_needs_a_scenario():
    assert run_s0.main(["run"]) == 2


@pytest.mark.parametrize("scenario,transfer", [(127, 0), (0, 1), (0, 0)])
def test_run_checks_scenario_and_transfer(monkeypatch, tmp_path, scenario, transfer):
    monkeypatch.setattr(run_s0, "RAW", tmp_path)
    monkeypatch.setitem(run_s0.SCENARIOS, "test", [("test", f"sh -c 'exit {scenario}'", 5)])
    calls = []

    def guest(action, *args, **kwargs):
        calls.append(action)
        if action == "pull":
            return transfer, ""
        cmd = args[-1].replace("/tmp/s0/test.out", "test.out")
        result = subprocess.run(["sh", "-c", cmd], cwd=tmp_path, text=True, capture_output=True)
        return result.returncode, result.stdout

    monkeypatch.setattr(run_s0, "guest", guest)
    assert run_s0.main(["run", "test"]) == max(scenario, transfer)
    assert calls == ["run", "pull"]
