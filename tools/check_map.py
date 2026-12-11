#!/usr/bin/env python3
"""Every WIRED row in docs/QNX-MAP.md must point at real, committed evidence.

For each table row whose Status column is WIRED, the last column must name at least one
`evidence/...` file in backticks and at least one commit. Each evidence file must be tracked
by git and non-empty; each commit must exist. The run fails if it finds fewer WIRED rows than
FLOOR, so a changed table layout cannot make it pass by reading nothing.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAP = ROOT / "docs" / "QNX-MAP.md"
FLOOR = 5
EVIDENCE = re.compile(r"`(evidence/[^`\s]+)`")
COMMIT = re.compile(r"(?<![\w/.-])([0-9a-f]{7,40})(?![\w.-])")


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def main() -> int:
    tracked = set(git("ls-files", "-z").stdout.split("\0"))
    problems: list[str] = []
    wired = 0
    for number, line in enumerate(MAP.read_text(encoding="utf-8").splitlines(), 1):
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 5 or cells[3] != "WIRED":
            continue
        wired += 1
        last = cells[4]
        files = EVIDENCE.findall(last)
        commits = COMMIT.findall(EVIDENCE.sub("", last))
        if not files:
            problems.append(f"QNX-MAP.md:{number}: WIRED row names no evidence/ file")
        if not commits:
            problems.append(f"QNX-MAP.md:{number}: WIRED row names no commit")
        for f in files:
            if f not in tracked:
                problems.append(f"QNX-MAP.md:{number}: {f} is not tracked by git")
            elif (ROOT / f).stat().st_size == 0:
                problems.append(f"QNX-MAP.md:{number}: {f} is empty")
        for c in commits:
            if git("cat-file", "-e", f"{c}^{{commit}}").returncode != 0:
                problems.append(f"QNX-MAP.md:{number}: commit {c} does not exist")
    if wired < FLOOR:
        problems.append(f"found {wired} WIRED rows, fewer than the floor of {FLOOR}")
    for p in problems:
        print(f"FAIL {p}")
    print(f"check_map: {wired} WIRED rows, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
