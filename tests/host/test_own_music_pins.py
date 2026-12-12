"""The four generated songs in git match their pins, and install_songs.py refuses a bad take."""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "ml" / "install_songs.py"
AUDIO = ROOT / "ml" / "own-music" / "audio"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], capture_output=True, text=True)


def test_eight_takes_committed_and_pinned(tmp_path: Path) -> None:
    takes = sorted(AUDIO.glob("*/take*.mp3"))
    assert len(takes) == 8
    r = run("--dest", str(tmp_path))
    assert r.returncode == 0, r.stderr
    assert "8 of 8 takes" in r.stdout
    for t in takes:
        rel = t.relative_to(AUDIO)
        a = hashlib.sha256(t.read_bytes()).hexdigest()
        b = hashlib.sha256((tmp_path / rel).read_bytes()).hexdigest()
        assert a == b


def test_changed_take_is_refused(tmp_path: Path) -> None:
    # Red case: run a copy of the script against a copy of the audio with one byte changed.
    ml = tmp_path / "ml"
    shutil.copytree(ROOT / "ml" / "own-music", ml / "own-music")
    shutil.copy(SCRIPT, ml / "install_songs.py")
    victim = ml / "own-music" / "audio" / "late-drive" / "take1.mp3"
    data = bytearray(victim.read_bytes())
    data[-1] ^= 0xFF
    victim.write_bytes(bytes(data))
    dest = tmp_path / "out"
    r = subprocess.run([sys.executable, "-I", str(ml / "install_songs.py"), "--dest", str(dest)],
                       capture_output=True, text=True)
    assert r.returncode == 1
    assert "MISMATCH" in r.stderr and "late-drive/take1.mp3" in r.stderr
    assert not (dest / "late-drive" / "take1.mp3").exists()
