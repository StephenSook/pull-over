import hashlib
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


def test_all_published_counts():
    result = run_verifier(ROOT, "--all")
    assert result.returncode == 0, result.stderr
    for name in ("prereg", "software", "live", "alarms", "mixed", "io-snd", "mac", "host", "bench"):
        assert f"{name} MATCH" in result.stdout.splitlines()
    assert "passes=[19, 21, 22, 19, 25]" in result.stdout
    assert "live build 3 room: 5/5 hits, 0 false alarms in 5 runs (0 affected)" in result.stdout
    assert "live build 3 music: 5/5 hits, 3 false alarms in 5 runs (3 affected)" in result.stdout
    assert "mac ffmpeg music-green: miss, false alarms=6" in result.stdout
    assert "mac mic16k music-green: hit, false alarms=5" in result.stdout
    assert "CANNOT RECOMPUTE duck medians" in result.stdout
    assert "result=FAIL" in result.stdout
    assert "hits=[32, 31, 4, 5]" in result.stdout
    assert "io-snd set 1: hits=4 sirens=5 siren=17 quiet=29 music=10 recovery=11" in result.stdout
    assert "c3_valid=[5, 5, 4, 5]" in result.stdout  # one invalid case, not a miss


@pytest.mark.parametrize("name,path", [
    ("software", "prereg-2026-12-11-ml2/software/raw.log"),
    ("live", "prereg-2026-12-11/live/live-room-3-stream.jsonl"),
    ("alarms", "prereg-2026-12-11-ml2/heldout/raw.log"),
    ("mixed", "prereg-2026-12-11-ml/mixed/raw.log"),
    ("io-snd", "io-snd-live/live-set2-music-1.log"),
    ("mac", "live/live-room-green-stream.jsonl"),
    ("host", "ml/fresh-2026-12-11/results.csv"),
    ("bench", "replay-long/replay_long-green-4.log"),
])
def test_later_set_rejects_changed_and_missing_files(tmp_path, name, path):
    for folder in ("tests/target", "ml/alarms-ml2"):
        (tmp_path / folder).parent.mkdir(exist_ok=True)
        (tmp_path / folder).symlink_to(ROOT / folder, target_is_directory=True)
    files = json.loads((ROOT / "tools/evidence-sha256.json").read_text())[name]
    for src in [SCRIPT, "tools/recount.py", "tools/claims.py", "tools/evidence-sha256.json", *files]:
        dest = tmp_path / src
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / src, dest)
    target = tmp_path / "evidence" / path
    original = target.read_bytes()
    target.write_bytes(original[:-1] + b"!")
    result = run_verifier(tmp_path, name)
    assert result.returncode == 1 and f"{name} MISMATCH" in result.stderr
    assert "SHA-256" in result.stderr and path in result.stderr
    target.unlink()
    result = run_verifier(tmp_path, name)
    assert result.returncode == 1 and path in result.stderr and not result.stdout

    if name in ("software", "alarms", "mixed"):
        # Even if someone refreshes the hash after dropping a run, the plan must reject it.
        target.write_bytes(original[original.index(b"===== ", 1):])
        pins = tmp_path / "tools/evidence-sha256.json"
        manifest = json.loads(pins.read_bytes())
        manifest[name]["evidence/" + path] = hashlib.sha256(target.read_bytes()).hexdigest()
        pins.write_text(json.dumps(manifest))
        result = run_verifier(tmp_path, name)
        assert result.returncode == 1 and not result.stdout
        assert "missing or duplicate run" in result.stderr
