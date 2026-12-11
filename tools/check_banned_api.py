#!/usr/bin/env python3
"""Fail on QNX APIs this project must not use, and on private timing fields in public files.

Banned in code (src/, gate/, gate-cpp/, tests/, and build files):
  APS (SchedCtl SCHED_APS*), PPS (/pps/), HAM (ham_*()), io-pkt, Qnet, syslogd and
  InterruptAttach( (an interrupt handler in user code). These are deprecated, discontinued
  or not part of our design on QNX 8.0.

Banned in public evidence and docs (evidence/, docs/): timing fields such as latency_us=,
jitter_ms= or ns_per_wake: with a number. QNX licence 4.6(i) keeps timing figures of QNX
components out of public files; our own counts (late blocks, frames) are allowed.

The file set is what git would ship (tracked plus untracked, not ignored), so a file is
checked before its first commit. The run fails if it walks fewer files than FLOOR, so a scan
that found nothing to read cannot report clean.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE_DIRS = ("src", "gate", "gate-cpp", "tests")
PUBLIC_DIRS = ("evidence", "docs")
BUILD_FILES = ("Makefile.qnx", "tools/build_gate_qnx.sh")
FLOOR = {"code": 60, "public": 30}
BANNED = {
    "APS": re.compile(r"\bSchedCtl\s*\(\s*SCHED_APS\w*\b"),
    "PPS": re.compile(r"/pps/"),
    "HAM": re.compile(r"\bham_\w+\s*\("),
    "io-pkt": re.compile(r"\bio-pkt\b"),
    "Qnet": re.compile(r"\bqnet\b", re.IGNORECASE),
    "syslogd": re.compile(r"\bsyslogd\b"),
    "InterruptAttach": re.compile(r"\bInterruptAttach\s*\("),
}
# A timing field followed by a number: latency_us=12, "jitter_ms": 3, p99_ns 400.
TIMING = re.compile(
    r"""["']?\b((?:\w+_)?(?:latency|jitter|wake_cost|per_wake|ns_per_wake|slack|overrun|cpu_load|cpu_pct"""
    r"""|p50|p90|p95|p99|p999)(?:_\w+)?)\b["']?\s*[:=]?\s*-?\d""",
    re.IGNORECASE)
# This file names every banned pattern on purpose.
SELF = "tools/check_banned_api.py"


def files(paths: tuple[str, ...]) -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *paths,
                          f":(exclude){SELF}"], cwd=ROOT, capture_output=True, check=True).stdout
    return sorted({p for p in out.decode().split("\0") if p and (ROOT / p).is_file()})


def text(path: str) -> str | None:
    raw = (ROOT / path).read_bytes()
    return None if b"\0" in raw else raw.decode("utf-8", errors="replace")


def main() -> int:
    findings: list[str] = []
    code = files(CODE_DIRS + BUILD_FILES)
    public = files(PUBLIC_DIRS)
    for path in code:
        body = text(path)
        if body is None:
            continue
        for name, pattern in BANNED.items():
            for m in pattern.finditer(body):
                findings.append(f"{path}:{body.count(chr(10), 0, m.start()) + 1}: banned API {name}")
    for path in public:
        body = text(path)
        if body is None:
            continue
        for m in TIMING.finditer(body):
            findings.append(f"{path}:{body.count(chr(10), 0, m.start()) + 1}: timing field {m.group(1)}")
    for finding in findings:
        print(f"FAIL {finding}")
    short = [f"{k} walked {n} < floor {FLOOR[k]}" for k, n in (("code", len(code)), ("public", len(public)))
             if n < FLOOR[k]]
    for s in short:
        print(f"FAIL {s}")
    print(f"check_banned_api: walked {len(code)} code and {len(public)} public files, "
          f"{len(findings)} violation(s)")
    return 1 if findings or short else 0


if __name__ == "__main__":
    sys.exit(main())
