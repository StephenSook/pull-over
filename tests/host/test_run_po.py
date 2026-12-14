"""tools/qemu/run-po.sh must say a guest started only when QEMU did. A stand-in qemu-system-x86_64
is put first on PATH, so nothing boots."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def launch(tmp_path: Path, body: str) -> subprocess.CompletedProcess:
    guest, fake = tmp_path / "guest", tmp_path / "bin"
    guest.mkdir()
    fake.mkdir()
    (guest / "ifs-po.bin").write_bytes(b"x")
    shutil.copy(ROOT / "tools" / "qemu" / "run-po.sh", guest / "run.sh")
    qemu = fake / "qemu-system-x86_64"
    qemu.write_text(f"#!/bin/sh\n{body}\n")
    qemu.chmod(0o755)
    return subprocess.run(["bash", str(guest / "run.sh")], capture_output=True, text=True,
                          env={**os.environ, "PATH": f"{fake}{os.pathsep}{os.environ['PATH']}"})


@pytest.mark.parametrize("body, rc", [
    ("exit 42", 42),                       # QEMU refused to start: its own exit code
    ("exit 0", 1),                         # no pid file
    ("echo 999999999 > qemu.pid", 1),      # a pid file, and no such process
])
def test_a_failed_launch_is_reported(tmp_path, body, rc):
    r = launch(tmp_path, body)
    assert r.returncode == rc
    assert "started pid" not in r.stdout


def test_a_running_qemu_is_reported_with_its_pid(tmp_path):
    r = launch(tmp_path, f"echo {os.getpid()} > qemu.pid")
    assert (r.returncode, r.stdout.strip()) == (0, f"started pid {os.getpid()}")
