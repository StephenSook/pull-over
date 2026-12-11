#!/usr/bin/env python3
"""Run Pull Over's on-target tests in the po guest and keep the logs as evidence.

  python3 -I tests/target/run.py push                 binaries, scripts and clips to /tmp/po
  python3 -I tests/target/run.py run <test> [--tag T]  run tests/target/<test>.sh in the guest

`run` writes evidence/target/<test>[-<tag>].log: the git commit and whether the tree was
dirty, the guest command, the rc tools/guest.py returned (the script's own exit code; 124
is a timeout), and the full output. The rc in the header is the test's verdict.

Clips come from the gitignored training data in the main checkout and go to the guest
only. They are never committed.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GUEST = [sys.executable, "-I", str(ROOT / "tools" / "guest.py")]
BIN = ROOT / "build-qnx" / "po"
DATA = Path.home() / "dev" / "pull-over" / "ml" / "data"
CLIPS = {
    "siren.wav": DATA / "mixes" / "heldout" / "siren_alone__sound_668.wav",
    "song.wav": DATA / "mixes" / "heldout" / "song_alone__late-drive_take2_seg05.wav",
    "traffic.wav": DATA / "mixes" / "heldout" / "traffic_alone__sound_650.wav",
}
TUNES = {
    "city-lights-siren_take1.wav": DATA / "clean" / "own-music" / "city-lights-siren_take1.wav",
    "late-drive_take1.wav": DATA / "clean" / "own-music" / "late-drive_take1.wav",
}


def guest(*args: str, timeout: int = 600) -> tuple[int, str]:
    p = subprocess.run([*GUEST, *args], capture_output=True, text=True, timeout=timeout + 60)
    return p.returncode, p.stdout + p.stderr


def push() -> int:
    rc, out = guest("run", "mkdir -p /tmp/po/bin /tmp/po/tests /tmp/po/clips /tmp/po/tunes /tmp/po/log /tmp/po/cfg; echo")
    if rc != 0:
        print(out)
        return rc
    items = [(p, f"/tmp/po/bin/{p.name}", True) for p in sorted(BIN.iterdir()) if p.is_file()]
    items += [(p, f"/tmp/po/tests/{p.name}", False) for p in sorted((ROOT / "tests" / "target").glob("*.sh"))]
    items += [(p, f"/tmp/po/cfg/{p.name}", False) for p in sorted((ROOT / "config" / "slm").glob("*.xml"))]
    items += [(src, f"/tmp/po/clips/{name}", False) for name, src in CLIPS.items() if src.exists()]
    items += [(src, f"/tmp/po/tunes/{name}", False) for name, src in TUNES.items() if src.exists()]
    bad = 0
    for src, dst, exe in items:
        rc, out = guest("push", str(src), dst, *(["--exec"] if exe else []))
        print(f"push {src.name} -> {dst} rc={rc}")
        bad += rc != 0
    return 1 if bad else 0


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def run(test: str, tag: str | None, timeout: int) -> int:
    script = ROOT / "tests" / "target" / f"{test}.sh"
    if not script.exists():
        print(f"no such test: {script}")
        return 2
    # No trailing "; echo": guest.py reports the rc of the last command. Each script ends
    # with a newline-terminated verdict line and `exit $rc`.
    cmd = f"sh /tmp/po/tests/{test}.sh"
    started = time.strftime("%Y-%m-%d %H:%M:%S %Z")
    rc, out = guest("run", "--timeout", str(timeout), cmd, timeout=timeout)
    head = git("rev-parse", "--short", "HEAD")
    dirty = "dirty" if git("status", "--porcelain", "--", "src", "Makefile.qnx", "ml/export", "config") else "clean"
    log = ROOT / "evidence" / "target" / f"{test}{'-' + tag if tag else ''}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(
        f"# test: tests/target/{test}.sh{'  tag: ' + tag if tag else ''}\n"
        f"# started: {started}\n# commit: {head} (code under test {dirty})\n"
        f"# guest command: {cmd}\n# rc: {rc}\n\n{out}"
    )
    print(out[-3000:])
    print(f"{test}: rc={rc} log={log.relative_to(ROOT)}")
    return rc


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    if argv[0] == "push":
        return push()
    if argv[0] == "run" and len(argv) >= 2:
        tag = argv[argv.index("--tag") + 1] if "--tag" in argv else None
        timeout = int(argv[argv.index("--timeout") + 1]) if "--timeout" in argv else 300
        return run(argv[1], tag, timeout)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
