"""The stereo WAVs come from the checked-in MP3s alone."""
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

ML = Path(__file__).resolve().parents[1]


def test_songs_only(tmp_path):
    for script in ("install_songs.py", "prepare_data.py", "frontend.py", "synth_music.py"):
        shutil.copyfile(ML / script, tmp_path / script)
    (tmp_path / "own-music").symlink_to(ML / "own-music", target_is_directory=True)
    subprocess.run([sys.executable, "-I", "install_songs.py"], cwd=tmp_path, check=True)
    subprocess.run([sys.executable, "-I", "prepare_data.py", "--songs-only"], cwd=tmp_path, check=True)

    wavs = [line.split() for line in (ML / "own-music/own-music.sha256").read_text().splitlines()
            if line.endswith(".wav")]
    assert len(wavs) == 8
    for digest, path in wavs:
        assert hashlib.sha256((tmp_path / path).read_bytes()).hexdigest() == digest
    assert not (tmp_path / "data/splits.csv").exists()
    assert not list(tmp_path.glob("heldout*.sha256"))
