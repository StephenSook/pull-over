"""Held-out pins (docs/PREREG.md): fail if any pinned held-out file changes.

The audio lives only on the machine that built it (ml/data is gitignored). Where
ml/data/clean is absent (hosted CI) the file-content check is skipped with that
reason; the pin file's own shape is always checked.
"""
import hashlib
import re
from pathlib import Path

import pytest

ML = Path(__file__).resolve().parents[1]
PIN = ML / "heldout.sha256"
EXPECTED = 195  # 87 siren + 63 traffic + 45 synthetic music (ml/DATA-CARD.md)
LINE = re.compile(r"^([0-9a-f]{64})  (data/clean/[A-Za-z0-9_/]+\.wav)$")


def pins():
    out = []
    for ln in PIN.read_text().splitlines():
        m = LINE.match(ln)
        assert m, f"malformed pin line: {ln!r}"
        out.append((m.group(1), m.group(2)))
    return out


def test_pin_file_shape():
    p = pins()
    assert len(p) == EXPECTED
    assert len({path for _, path in p}) == EXPECTED
    kinds = [path.split("/")[2] for _, path in p]
    assert kinds.count("sirennet") == 150 and kinds.count("synthmusic") == 45


@pytest.mark.skipif(not (ML / "data" / "clean").is_dir(), reason="held-out audio not on this machine")
def test_heldout_files_unchanged():
    bad = []
    for digest, rel in pins():
        f = ML / rel
        if not f.is_file():
            bad.append(f"missing {rel}")
        elif hashlib.sha256(f.read_bytes()).hexdigest() != digest:
            bad.append(f"changed {rel}")
    assert not bad, bad


MUSIC_PIN = ML / "heldout-music.sha256"
MUSIC_LINE = re.compile(r"^([0-9a-f]{64})  (data/(?:raw/own-music/[a-z-]+/take[12]\.mp3|clean/own-music/[a-z-]+_take[12]\.wav))$")


def music_pins():
    out = []
    for ln in MUSIC_PIN.read_text().splitlines():
        m = MUSIC_LINE.match(ln)
        assert m, f"malformed music pin line: {ln!r}"
        out.append((m.group(1), m.group(2)))
    return out


def test_music_pin_file_shape():
    p = music_pins()
    assert len(p) == 8 and len({path for _, path in p}) == 8
    songs = {re.search(r"(late-drive|city-lights-siren|windows-down|alarm-drop)", path).group(1) for _, path in p}
    assert songs == {"late-drive", "city-lights-siren"}  # held out by song (ml/DATA-CARD.md section 3)


@pytest.mark.skipif(not (ML / "data" / "clean" / "own-music").is_dir(), reason="held-out songs not on this machine")
def test_music_heldout_files_unchanged():
    bad = [rel for digest, rel in music_pins()
           if not (ML / rel).is_file() or hashlib.sha256((ML / rel).read_bytes()).hexdigest() != digest]
    assert not bad, bad
