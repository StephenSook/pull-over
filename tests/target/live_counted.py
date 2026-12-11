#!/usr/bin/env python3
"""The live condition of the PREREG amendment of 2026-12-11: 5 room runs, then 5 music runs.

  python3 -I tests/target/live_counted.py

Each run is tests/target/live.py (the Mac's speaker and microphone, through the Rust gate,
labelled LIVE) with --listen-seconds 20 and --siren-plays 3:
  room-<k>    no stereo in the cabin
  music-<k>   our song late-drive_take1 from the same speaker (host/sink.py)
Logs go to evidence/prereg-2026-12-11/live/. This script reads each log and writes
live-runs.csv and live-summary.txt there. Per run: SIREN raises while no siren played (false
alarms), whether a SIREN with source LIVE came while the siren played (hit), whether the
stream showed LIVE, whether NO_SOUND followed the microphone stopping, and the listener's
block counters. Counts only. A run with no log line for a field is written as "err".
"""
from __future__ import annotations

import csv
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = "evidence/prereg-2026-12-11/live"
RUNS = 5
SETS = [("room", "none"), ("music", "late-drive_take1.wav")]
FIELDS = ["tag", "cabin", "rc", "source_live", "false_alarms", "hit", "nosound_after_stop", "blocks", "late", "dropped"]


def parse(text: str) -> dict[str, str]:
    def find(pattern: str) -> re.Match | None:
        return re.search(pattern, text, re.M)

    row = {}
    m = find(r"^# rc: (\d+)")
    row["rc"] = m.group(1) if m else "err"
    row["source_live"] = "1" if find(r"^PASS the stream shows source LIVE") else "0"
    m = find(r"^(PASS|FAIL) no SIREN raised while no siren was played \(false alarms\): (\d+) raised")
    row["false_alarms"] = m.group(2) if m else "err"
    m = find(r"^(PASS|FAIL) SIREN raised with source LIVE while the siren played")
    row["hit"] = ("1" if m.group(1) == "PASS" else "0") if m else "err"
    m = find(r"^(PASS|FAIL) the stream shows NO_SOUND when the live input stops")
    row["nosound_after_stop"] = ("1" if m.group(1) == "PASS" else "0") if m else "err"
    m = find(r"^our counters over the run \(listener\): blocks=(\d+) late=(\d+) dropped=(\d+)")
    row["blocks"], row["late"], row["dropped"] = m.groups() if m else ("err", "err", "err")
    return row


def main() -> int:
    rows = []
    for cabin, music in SETS:
        for k in range(1, RUNS + 1):
            tag = f"{cabin}-{k}"
            subprocess.run([sys.executable, "-I", str(ROOT / "tests" / "target" / "live.py"), "--tag", tag,
                            "--music", music, "--siren-plays", "3", "--listen-seconds", "20", "--outdir", OUT],
                           cwd=ROOT, capture_output=True, text=True)
            log = ROOT / OUT / f"live-{tag}.log"
            row = {"tag": tag, "cabin": cabin, **(parse(log.read_text()) if log.exists() else {"rc": "err"})}
            rows.append(row)
            print(" ".join(f"{k}={row.get(k, 'err')}" for k in FIELDS), flush=True)
    with open(ROOT / OUT / "live-runs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "err") for k in FIELDS})
    lines = ["# live condition: the Mac's speaker and microphone through the air, LIVE through the Rust gate; "
             "one room, one Mac; counts only"]
    for cabin, _ in SETS:
        rs = [r for r in rows if r["cabin"] == cabin]

        def total(key: str) -> int:
            return sum(int(r[key]) for r in rs if r.get(key, "err").isdigit())

        errs = sum(1 for r in rs for key in FIELDS[3:] if r.get(key, "err") == "err")
        lines.append(f"{cabin}: runs={len(rs)} source_live={total('source_live')} false_alarms={total('false_alarms')} "
                     f"hits={total('hit')} nosound_after_stop={total('nosound_after_stop')} blocks={total('blocks')} "
                     f"late={total('late')} dropped={total('dropped')} err_fields={errs}")
    (ROOT / OUT / "live-summary.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
