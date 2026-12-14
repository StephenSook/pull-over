"""Check the real command against clean files and one-number edits in temporary copies."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def check(root):
    return subprocess.run([sys.executable, "-B", "-I", str(root / "tools/numbers.py"), "--check"],
                          cwd=root.parent, text=True, capture_output=True, check=False)


def test_published_numbers():
    result = check(ROOT)
    assert result.returncode == 0, result.stderr
    assert "MATCH README.md, JUDGES.md, docs/devpost/README.md" in result.stdout


@pytest.mark.parametrize("path,before,after", [
    ("README.md", "caught 426 with the hint", "caught 799 with the hint"),
    ("README.md", "caught 32 and 31", "caught 39 and 31"),
    ("README.md", "32 of 52 mixes", "132 of 52 mixes"),
    ("README.md", "12 checks fail", "11 checks fail"),
    ("README.md", "414 of 800", "415 of 800"),
    ("README.md", "| 24 | 24 | 3 |", "| 24 | 24 | 4 |"),
    ("README.md", "held in 10 of 10 runs", "held in 9 of 10 runs"),
    ("JUDGES.md", "held in 10 of 10 counted", "held in 9 of 10 counted"),
    ("JUDGES.md", "mixes of 13 held-out", "mixes of 52 held-out"),
    ("JUDGES.md", "130 of 130", "129 of 130"),
    ("JUDGES.md", "17 | 14 | 4", "17 | 14 | 5"),
    ("JUDGES.md", "4544/1/0", "4544/0/0"),
    ("docs/devpost/README.md", "Only set 3", "Only set 2"),
    ("docs/devpost/README.md", "167,314", "167,315"),
])
def test_number_drift(tmp_path, path, before, after):
    for folder in ("evidence", "tests", "ml"):
        (tmp_path / folder).symlink_to(ROOT / folder, target_is_directory=True)
    for name in ["README.md", "JUDGES.md", "docs/devpost/README.md",
                 "tools/numbers.py", "tools/verify_evidence.py", "tools/recount.py",
                 "tools/claims.py", "tools/evidence-sha256.json"]:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / name).read_bytes())
    for image in (ROOT / "docs/devpost").glob("*.png"):
        (tmp_path / "docs/devpost" / image.name).symlink_to(image)
    target = tmp_path / path
    text = target.read_text()
    assert text.count(before) == 1
    target.write_text(text.replace(before, after))
    result = check(tmp_path)
    assert result.returncode == 1
    assert "MISMATCH" in result.stderr and Path(path).name in result.stderr
    assert not result.stdout


def test_browser_rows_match_rescored_logs():
    result = subprocess.run([sys.executable, "-B", "-I", str(ROOT / "tools/site_recounts.py"), "--check"],
                            text=True, capture_output=True, check=False)
    assert result.returncode == 0, result.stderr
    assert result.stdout.count("MATCH ") == 2
