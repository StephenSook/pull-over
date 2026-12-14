"""The gate test must use this checkout's gate program and clip, not another folder's."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_gate_test_defaults_to_this_checkout():
    env = {k: v for k, v in os.environ.items() if k != "PO_GATE_BIN"}
    code = "import sys; sys.path.insert(0, 'tests/target'); import gate; print(gate.GATE_BIN); print(gate.SIREN.name)"
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, check=True).stdout
    assert out.splitlines() == [str(ROOT / "build-qnx" / "po" / "pogate"), "siren_alone__sound_668.wav"]
