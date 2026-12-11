import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
MANIFEST = Path("evidence/prereg-manifest.json")
SCRIPT = Path("tools/verify_evidence.py")


def run_verifier(root, *args):
    return subprocess.run(
        [sys.executable, "-B", "-I", str(root / SCRIPT), *args],
        cwd=root.parent, capture_output=True, text=True, check=False,
    )


@pytest.fixture
def evidence_copy(tmp_path):
    manifest = json.loads((ROOT / MANIFEST).read_text())
    spec = manifest["prereg"]
    for path in (SCRIPT, MANIFEST, spec["raw_log"], spec["harness_log"], spec["runs_csv"], spec["summary"]):
        dest = tmp_path / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, dest)
    return tmp_path


def test_clean_evidence_and_self_test():
    result = run_verifier(ROOT, "--self-test")
    assert result.returncode == 0, result.stderr
    assert "prereg: verified 25 unique runs" in result.stdout
    assert "self-test flipped byte: rejected" in result.stdout
    assert "self-test dropped run: rejected" in result.stdout


@pytest.mark.parametrize(
    ("path", "before", "after", "message"),
    [
        ("evidence/prereg/raw.log", b"seq=6251 state=SIREN", b"seq=6258 state=SIREN",
         "normal run 1 RESULT: c1_hit"),
        ("evidence/target/prereg.log", b"sha256=0a5c", b"sha256=1a5c", "image name or SHA-256"),
        ("evidence/target/prereg.log", b"7e894614", b"6e894614", "siren name or SHA-256"),
        ("evidence/target/prereg.log", b"60a430f8", b"70a430f8", "song name or SHA-256"),
        ("evidence/prereg/runs.csv", b"normal,2,1,", b"normal,1,1,", "duplicate run"),
        ("evidence/prereg/runs.csv", b"normal,1,1,0,2,", b"normal,1,1,0,,", "normal run 1: c1_lead"),
        ("evidence/prereg/summary.txt", b"c2_false_alarms=1 ", b"c2_false_alarms=2 ", "summary.txt, line 3"),
    ],
)
def test_changed_record_fails(evidence_copy, path, before, after, message):
    target = evidence_copy / path
    content = target.read_bytes()
    assert content.count(before) == 1
    target.write_bytes(content.replace(before, after, 1))
    result = run_verifier(evidence_copy)
    assert result.returncode == 1
    assert message in result.stderr
    assert "verified" not in result.stdout
