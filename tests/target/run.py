#!/usr/bin/env python3
"""Run Pull Over's on-target tests in the po guest and keep the logs as evidence.

  python3 -I tests/target/run.py push                 binaries, scripts and clips to /tmp/po
  python3 -I tests/target/run.py run <test> [--tag T]  run tests/target/<test>.sh in the guest
  python3 -I tests/target/run.py host-kat [--tag T]    build po_kat with the Mac's c++ and run it
  python3 -I tests/target/run.py host-test <name> [--tag T]  the same for tests/target/<name>.cpp
  python3 -I tests/target/run.py host-py <name> [--tag T]    run tests/target/<name>.py on the Mac

`run` writes evidence/target/<test>[-<tag>].log: the git commit and whether the tree was
dirty, the guest command, the rc tools/guest.py returned (the script's own exit code; 124
is a timeout), and the full output. The rc in the header is the test's verdict.

Clips come from the gitignored training data in the main checkout and go to the guest
only. They are never committed.
"""
from __future__ import annotations

import shutil
import tempfile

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
    items += [(ROOT / "ml" / "export" / "kat.bin", "/tmp/po/clips/kat.bin", False)]
    bad = 0
    for src, dst, exe in items:
        rc, out = guest("push", str(src), dst, *(["--exec"] if exe else []))
        print(f"push {src.name} -> {dst} rc={rc}")
        bad += rc != 0
    return 1 if bad else 0


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


CODE_PATHS = ("src", "Makefile.qnx", "ml/export", "config", "tests/target")


def code_state() -> str:
    return "dirty" if git("status", "--porcelain", "--", *CODE_PATHS) else "clean"


def host_kat(tag: str | None) -> int:
    """The KAT on the Mac: the same po_kat.cpp and sirennet.hpp the guest runs."""
    return host_test("po_kat", tag, kat=True)


def host_test(name: str, tag: str | None, kat: bool = False) -> int:
    """Build tests/target/<name>.cpp with the Mac's c++ and run it; log to evidence/."""
    src = ROOT / "tests" / "target" / f"{name}.cpp"
    if not src.exists():
        print(f"no such test: {src}")
        return 2
    exe = ROOT / "build-host" / name
    exe.parent.mkdir(exist_ok=True)
    cc = ["c++", "-std=c++20", "-O2", "-Wall", "-Wextra", "-Wpedantic", "-Werror", "-ffp-contract=off",
          "-Isrc", "-Iml/export", f"tests/target/{name}.cpp", "-o", str(exe.relative_to(ROOT))]
    p = subprocess.run(cc, cwd=ROOT, capture_output=True, text=True)
    version = subprocess.run(["c++", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    out = p.stdout + p.stderr
    rc = p.returncode
    started = time.strftime("%Y-%m-%d %H:%M:%S %Z")
    if rc == 0 and not kat:
        q = subprocess.run([str(exe)], cwd=ROOT, capture_output=True, text=True)
        out += q.stdout + q.stderr
        rc = q.returncode
    elif rc == 0:
        with tempfile.TemporaryDirectory() as d:
            for name, src in CLIPS.items():
                if src.exists():
                    shutil.copyfile(src, Path(d) / name)
            q = subprocess.run([str(exe), "ml/export/kat.bin", d], cwd=ROOT, capture_output=True, text=True)
            out += q.stdout.replace(d, "<clips>") + q.stderr
            rc = q.returncode
    stem = "kat-host" if kat else f"{name}-host"
    log = ROOT / "evidence" / "target" / f"{stem}{'-' + tag if tag else ''}.log"
    log.write_text(
        f"# test: {name} on the host (Mac){'  tag: ' + tag if tag else ''}\n# started: {started}\n"
        f"# commit: {git('rev-parse', '--short', 'HEAD')} (code under test {code_state()})\n"
        f"# compiler: {version}\n# build: {' '.join(cc)}\n"
        f"# run: build-host/{name}{' ml/export/kat.bin <clips>' if kat else ''}\n# rc: {rc}\n\n{out}"
    )
    print(out[-2500:])
    print(f"{stem}: rc={rc} log={log.relative_to(ROOT)}")
    return rc


def host_py(name: str, tag: str | None) -> int:
    """Run tests/target/<name>.py on the Mac (it drives the guest itself); log to evidence/."""
    script = ROOT / "tests" / "target" / f"{name}.py"
    if not script.exists():
        print(f"no such test: {script}")
        return 2
    started = time.strftime("%Y-%m-%d %H:%M:%S %Z")
    head = git("rev-parse", "--short", "HEAD")
    dirty = code_state()
    q = subprocess.run([sys.executable, "-I", str(script)], cwd=ROOT, capture_output=True, text=True)
    out, rc = q.stdout + q.stderr, q.returncode
    log = ROOT / "evidence" / "target" / f"{name}{'-' + tag if tag else ''}.log"
    log.write_text(
        f"# test: tests/target/{name}.py on the host (Mac){'  tag: ' + tag if tag else ''}\n"
        f"# started: {started}\n# commit: {head} (code under test {dirty})\n"
        f"# run: python3 -I tests/target/{name}.py\n# rc: {rc}\n\n{out}"
    )
    print(out[-3000:])
    print(f"{name}: rc={rc} log={log.relative_to(ROOT)}")
    return rc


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
    dirty = code_state()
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
    if argv[0] == "host-test" and len(argv) >= 2:
        return host_test(argv[1], argv[argv.index("--tag") + 1] if "--tag" in argv else None)
    if argv[0] == "host-py" and len(argv) >= 2:
        return host_py(argv[1], argv[argv.index("--tag") + 1] if "--tag" in argv else None)
    if argv[0] == "host-kat":
        return host_kat(argv[argv.index("--tag") + 1] if "--tag" in argv else None)
    if argv[0] == "run" and len(argv) >= 2:
        tag = argv[argv.index("--tag") + 1] if "--tag" in argv else None
        timeout = int(argv[argv.index("--timeout") + 1]) if "--timeout" in argv else 300
        return run(argv[1], tag, timeout)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
