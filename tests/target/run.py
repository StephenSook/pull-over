#!/usr/bin/env python3
"""Run Pull Over's on-target tests in the po guest and keep the logs as evidence.

  python3 -I tests/target/run.py push                 binaries, scripts and clips to /tmp/po
  python3 -I tests/target/run.py run <test> [--tag T] [--dir D] [--args "A ..."]
                                                       run tests/target/<test>.sh in the guest
  python3 -I tests/target/run.py host-kat [--tag T]    build po_kat with the Mac's c++ and run it
  python3 -I tests/target/run.py host-test <name> [--tag T]  the same for tests/target/<name>.cpp
  python3 -I tests/target/run.py host-py <name> [--tag T] [--args "A ..."]
                                                       run tests/target/<name>.py on the Mac

`run` writes evidence/target/<test>[-<tag>].log (evidence/<D>/ with --dir D; --args are
passed to the script): the git commit and whether the tree was
dirty, the QEMU command the guest was started with and the SHA-256 of its boot image, the
guest command, the rc tools/guest.py returned (the script's own exit code; 124 is a
timeout), and the full output. The rc in the header is the test's verdict.

Clips come from the gitignored training data in the main checkout and go to the guest
only. They are never committed.
"""
from __future__ import annotations

import hashlib
import importlib.util
import os
import re
import secrets
import shutil
import tempfile

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GUEST = [sys.executable, "-I", str(ROOT / "tools" / "guest.py")]
BIN = ROOT / "build-qnx" / "po"
# This checkout's clips (ml/README.md, steps 1 to 3), or the main checkout's when a worktree has none.
DATA = ROOT / "ml" / "data"
if not DATA.exists():
    DATA = Path.home() / "dev" / "pull-over" / "ml" / "data"
CLIPS = {
    "siren.wav": DATA / "mixes" / "heldout" / "siren_alone__sound_668.wav",
    "song.wav": DATA / "mixes" / "heldout" / "song_alone__late-drive_take2_seg05.wav",
    "traffic.wav": DATA / "mixes" / "heldout" / "traffic_alone__sound_650.wav",
    # An ambulance siren 6 dB under a late-drive segment (held out from training). wow.py.
    "under-music.wav": DATA / "mixes" / "heldout" / "siren+song__sound_100__late-drive_take1_seg02__-6dB.wav",
}
# The bridge's pairing code (settings need it): made once on the Mac, never committed or printed.
PAIR = ROOT / ".private" / "pair-code"
PAIR_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no I, L, O, 0 or 1
PAIR_GUEST = "/tmp/po-secret/pair-code"
TUNES = {
    "city-lights-siren_take1.wav": DATA / "clean" / "own-music" / "city-lights-siren_take1.wav",
    "late-drive_take1.wav": DATA / "clean" / "own-music" / "late-drive_take1.wav",
}


def guest(*args: str, timeout: int = 600) -> tuple[int, str]:
    p = subprocess.run([*GUEST, *args], capture_output=True, text=True, timeout=timeout + 60)
    return p.returncode, p.stdout + p.stderr


def push() -> int:
    rc, out = guest("run", "mkdir -p /tmp/po/bin /tmp/po/tests /tmp/po/clips /tmp/po/tunes /tmp/po/log /tmp/po/cfg "
                           "/tmp/po/q2; echo")
    if rc != 0:
        print(out)
        return rc
    items = [(p, f"/tmp/po/bin/{p.name}", True) for p in sorted(BIN.iterdir()) if p.is_file()]
    items += [(p, f"/tmp/po/tests/{p.name}", False) for p in sorted((ROOT / "tests" / "target").glob("*.sh"))]
    items += [(p, f"/tmp/po/cfg/{p.name}", False) for p in sorted((ROOT / "config" / "slm").glob("*.xml"))]
    items += [(ROOT / "config" / "secpol" / "slm-types.txt", "/tmp/po/cfg/slm-types.txt", False)]
    items += [(src, f"/tmp/po/clips/{name}", False) for name, src in CLIPS.items() if src.exists()]
    items += [(src, f"/tmp/po/tunes/{name}", False) for name, src in TUNES.items() if src.exists()]
    items += [(ROOT / "ml" / "export" / "kat.bin", "/tmp/po/clips/kat.bin", False)]
    items += [(src, f"/tmp/po/bin/{src.name}", True) for src in sdp_tools()]
    items += [(src, f"/tmp/po/q2/{src.name}", False) for src in q2_clips()]
    bad = 0
    for src, dst, exe in items:
        rc, out = guest("push", str(src), dst, *(["--exec"] if exe else []))
        print(f"push {src.name} -> {dst} rc={rc}")
        bad += rc != 0
    bad += push_pair_code() != 0
    return 1 if bad else 0


# Tools from the installed SDP that the image lacks, for the PO-Q2 tests (traceprinter turns a
# kernel trace into text). Copied out of the build container into a temporary folder, pushed to
# the guest, never committed (licence 4.6(g)).
SDP_TOOLS = ("usr/bin/traceprinter",)


def sdp_tools() -> list[Path]:
    out = []
    d = Path(tempfile.mkdtemp(prefix="po-sdp-"))
    for rel in SDP_TOOLS:
        dst = d / Path(rel).name
        r = subprocess.run(["docker", "exec", "qnx-dev", "bash", "-c",
                            f"source ~/qnx800/qnxsdp-env.sh >/dev/null && cat $QNX_TARGET/x86_64/{rel}"],
                           capture_output=True)
        if r.returncode == 0 and r.stdout[:4] == b"\x7fELF":
            dst.write_bytes(r.stdout)
            out.append(dst)
        else:
            print(f"sdp tool {rel}: not copied (rc={r.returncode})")
    if len(out) != len(SDP_TOOLS):
        raise SystemExit("push: an SDP tool could not be copied out of the build container")
    return out


def q2_clips() -> list[Path]:
    """The duck and trace tests' test tone: 60 s of 440 Hz at a fixed level (16 kHz mono PCM16),
    made here so its level is known exactly."""
    import math
    import struct
    import wave
    d = Path(tempfile.mkdtemp(prefix="po-q2-"))
    tone = d / "tone.wav"
    with wave.open(str(tone), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"".join(struct.pack("<h", round(8192 * math.sin(2 * math.pi * 440 * i / 16000)))
                               for i in range(16000 * 60)))
    return [tone]


def pair_code() -> str:
    """The pairing code from .private/pair-code (mode 0600), made on first use. Never printed."""
    if not PAIR.exists():
        PAIR.parent.mkdir(exist_ok=True)
        code = "".join(secrets.choice(PAIR_ALPHABET) for _ in range(8))
        fd = os.open(PAIR, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(code + "\n")
        print(f"pairing code: made {PAIR.relative_to(ROOT)} (not shown)")
    lines = PAIR.read_text().splitlines()
    code = lines[0].strip() if lines else ""
    if len(code) != 8 or any(ch not in PAIR_ALPHABET for ch in code):
        raise SystemExit(f"{PAIR.relative_to(ROOT)} does not hold an 8-character pairing code")
    return code


def push_pair_code() -> int:
    """Puts the code in the guest at PAIR_GUEST: root-owned, mode 0400, in a root-owned 0700
    folder directly under the sticky /tmp, which no other user can rename or replace.

    The code goes over the serial console with the guest's echo off (tools/guest.py
    put-secret), straight into a root-only file: no copy is ever staged where the login user
    can read it, and no HTTP server carries it. The local file it is read from is in
    .private (mode 0600) and is removed after.
    """
    code = pair_code()
    stage = PAIR.with_name("pair-code.push")
    fd = os.open(stage, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(code + "\n")
    try:
        rc, out = guest("put-secret", str(stage), PAIR_GUEST)
    finally:
        os.remove(stage)
    if rc == 0:
        # A bridge reads the code once, at start: restart a running one (SLM starts it again).
        guest("run", "sudo -n slay -f -Q bridge > /dev/null 2>&1; echo restarted")
    print(f"push pairing code -> {PAIR_GUEST} (root, 0400; not shown) rc={rc}")
    if rc != 0:
        print(out.replace(code, "<code>"))
    return rc


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


# What the tests here run: the guest's programs (the Rust gate too), the Mac's helpers and driver.
CODE_PATHS = ("src", "gate", "Makefile.qnx", "ml/export", "config", "tests/target", "host", "tools/guest.py")


# State ages and gap lengths our processes print are timings of a run on QNX: the QNX
# licence (4.6(i)) keeps such figures out of public files, so every log is redacted here.
REDACT = ((re.compile(r"\b(age_ms|since_ms)=\d+"), r"\1=<redacted>"),
          (re.compile(r"\bno block for \d+ ms\b"), "no block for <redacted> ms"))


def redact(text: str) -> str:
    for pattern, repl in REDACT:
        text = pattern.sub(repl, text)
    return text


def code_state() -> str:
    """"clean" only when git ran and showed no change under CODE_PATHS; a git failure is never clean."""
    r = subprocess.run(["git", "status", "--porcelain", "--", *CODE_PATHS], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        return f"unknown (git status rc={r.returncode})"
    return "dirty" if r.stdout.strip() else "clean"


def guest_dir() -> Path:
    """The guest's folder on the Mac, where its serial socket is. The socket comes from where
    tools/guest.py takes it, read by that file's own parser, so a test looks at the guest the
    driver talks to."""
    spec = importlib.util.spec_from_file_location("guest_driver", ROOT / "tools" / "guest.py")
    driver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(driver)
    sock = os.environ.get("QNX_GUEST_SOCK") or driver.local_env(ROOT / ".private" / "guest.env").get("QNX_GUEST_SOCK")
    if not sock:
        raise FileNotFoundError("no QNX_GUEST_SOCK in .private/guest.env")
    return Path(sock).parent


def qemu_header() -> str:
    """The running guest's QEMU command (read from the process, so it is the one actually
    used) and the SHA-256 of the boot image it names; the command uses paths relative to the
    guest's folder."""
    try:
        gdir = guest_dir()
        pid = (gdir / "qemu.pid").read_text().strip()
        cmd = subprocess.run(["ps", "-o", "command=", "-p", pid], capture_output=True, text=True).stdout.strip()
        if not cmd:
            return "# qemu_cmd: unknown (no QEMU process for qemu.pid)\n"
        args = cmd.split()
        kernel = args[args.index("-kernel") + 1] if "-kernel" in args else ""
        digest = hashlib.sha256((gdir / kernel).read_bytes()).hexdigest() if kernel else "unknown"
        return f"# qemu_cmd: {cmd}\n# boot image: {kernel} sha256={digest}\n"
    except (OSError, ValueError, IndexError) as e:
        return f"# qemu_cmd: unknown ({type(e).__name__})\n"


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
            for clip, clip_src in CLIPS.items():
                if clip_src.exists():
                    shutil.copyfile(clip_src, Path(d) / clip)
            q = subprocess.run([str(exe), "ml/export/kat.bin", d], cwd=ROOT, capture_output=True, text=True)
            out += q.stdout.replace(d, "<clips>") + q.stderr
            rc = q.returncode
    stem = "kat-host" if kat else f"{name}-host"
    log = ROOT / "evidence" / "target" / f"{stem}{'-' + tag if tag else ''}.log"
    log.write_text(
        f"# test: {name} on the host (Mac){'  tag: ' + tag if tag else ''}\n# started: {started}\n"
        f"# commit: {git('rev-parse', '--short', 'HEAD')} (code under test {code_state()})\n"
        f"# compiler: {version}\n# build: {' '.join(cc)}\n"
        f"# run: {exe.relative_to(ROOT)}{' ml/export/kat.bin <clips>' if kat else ''}\n# rc: {rc}\n\n{redact(out)}"
    )
    print(out[-2500:])
    print(f"{stem}: rc={rc} log={log.relative_to(ROOT)}")
    return rc


def host_py(name: str, tag: str | None, out_dir: str = "target", args: str = "") -> int:
    """Run tests/target/<name>.py on the Mac (it drives the guest itself); log to evidence/."""
    script = ROOT / "tests" / "target" / f"{name}.py"
    if not script.exists():
        print(f"no such test: {script}")
        return 2
    started = time.strftime("%Y-%m-%d %H:%M:%S %Z")
    head = git("rev-parse", "--short", "HEAD")
    dirty = code_state()
    q = subprocess.run([sys.executable, "-I", str(script), *args.split()], cwd=ROOT, capture_output=True, text=True)
    out, rc = q.stdout + q.stderr, q.returncode
    log = ROOT / "evidence" / out_dir / f"{name}{'-' + tag if tag else ''}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(
        f"# test: tests/target/{name}.py on the host (Mac){'  tag: ' + tag if tag else ''}\n"
        f"# started: {started}\n# commit: {head} (code under test {dirty})\n{qemu_header()}"
        f"# run: python3 -I tests/target/{name}.py{' ' + args if args else ''}\n# rc: {rc}\n\n{redact(out)}"
    )
    print(out[-3000:])
    print(f"{name}: rc={rc} log={log.relative_to(ROOT)}")
    return rc


def run(test: str, tag: str | None, timeout: int, out_dir: str = "target", args: str = "") -> int:
    script = ROOT / "tests" / "target" / f"{test}.sh"
    if not script.exists():
        print(f"no such test: {script}")
        return 2
    # No trailing "; echo": guest.py reports the rc of the last command. Each script ends
    # with a newline-terminated verdict line and `exit $rc`.
    cmd = f"sh /tmp/po/tests/{test}.sh{' ' + args if args else ''}"
    started = time.strftime("%Y-%m-%d %H:%M:%S %Z")
    rc, out = guest("run", "--timeout", str(timeout), cmd, timeout=timeout)
    head = git("rev-parse", "--short", "HEAD")
    dirty = code_state()
    log = ROOT / "evidence" / out_dir / f"{test}{'-' + tag if tag else ''}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(
        f"# test: tests/target/{test}.sh{'  tag: ' + tag if tag else ''}\n"
        f"# started: {started}\n# commit: {head} (code under test {dirty})\n{qemu_header()}"
        f"# guest command: {cmd}\n# rc: {rc}\n\n{redact(out)}"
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
    out_dir = argv[argv.index("--dir") + 1] if "--dir" in argv else "target"
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", out_dir):
        print(f"--dir must be a plain folder name under evidence/: {out_dir}")
        return 2
    args = argv[argv.index("--args") + 1] if "--args" in argv else ""
    if argv[0] == "host-py" and len(argv) >= 2:
        return host_py(argv[1], argv[argv.index("--tag") + 1] if "--tag" in argv else None, out_dir, args)
    if argv[0] == "host-kat":
        return host_kat(argv[argv.index("--tag") + 1] if "--tag" in argv else None)
    if argv[0] == "run" and len(argv) >= 2:
        tag = argv[argv.index("--tag") + 1] if "--tag" in argv else None
        timeout = int(argv[argv.index("--timeout") + 1]) if "--timeout" in argv else 300
        return run(argv[1], tag, timeout, out_dir, args)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
