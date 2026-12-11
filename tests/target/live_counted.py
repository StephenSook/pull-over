#!/usr/bin/env python3
"""The live condition of the PREREG amendment of 2026-12-11: 5 room runs, then 5 music runs.

  python3 -I tests/target/live_counted.py [--out evidence/prereg-2026-12-11/live]
  python3 -I tests/target/live_counted.py rescore <folder>    parse that batch's logs again

Each run is tests/target/live.py (the Mac's speaker and microphone, through the Rust gate,
labelled LIVE) with --listen-seconds 20 and --siren-plays 3:
  room-<k>    no stereo in the cabin
  music-<k>   our song late-drive_take1 from the same speaker (host/sink.py)
It refuses unless the amendment and the clip pins are committed and unchanged, the code under
test is clean (the same preflight as tests/target/prereg2.py) and the output folder is new.
It writes live-runs.csv and live-summary.txt there. Per run:
  valid         1 when every prerequisite check in the run's log passed: doctor, the gate source
                accepted, the stream showed LIVE and kept coming, every siren play ran, this run's
                own sender was the connected one, the input was live just before the stop, the
                stereo's player exited 0 (music runs) and the run completed
  false_alarms  SIREN raises while no siren was played
  hit           a SIREN with source LIVE while the siren played or within 2 s
  nosound_after_stop, blocks, late, dropped, and the child's exit status
Outcomes are totalled over valid runs only; invalid runs are listed, never dropped.
Counts only.
"""
from __future__ import annotations

import csv
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import prereg2  # noqa: E402

RUNS = 5
SETS = [("room", "none"), ("music", "late-drive_take1.wav")]
FIELDS = ["tag", "cabin", "child_rc", "log_rc", "valid", "invalid_why", "false_alarms", "hit",
          "nosound_after_stop", "blocks", "late", "dropped"]
PREREQ = [
    ("doctor", r"^PASS pullctl doctor exits 0"),
    ("source", r"^PASS pullctl source gate --live is accepted"),
    ("live", r"^PASS the stream shows source LIVE and a live judgment"),
    ("stream", r"^PASS the stream kept coming while listening"),
    ("sender", r"^PASS this run's sender was the one connected"),
    ("live-before-stop", r"^PASS the input was live just before the stop"),
]


def parse(text: str, cabin: str) -> dict[str, str]:
    def has(pattern: str) -> bool:
        return re.search(pattern, text, re.M) is not None

    row: dict[str, str] = {}
    m = re.search(r"^# rc: (\d+)", text, re.M)
    row["log_rc"] = m.group(1) if m else "err"
    why = [name for name, pattern in PREREQ if not has(pattern)]
    if not has(r"^PASS every siren play ran"):
        why.append("siren-play")
    if cabin == "music" and not has(r"^PASS the stereo reached the speaker"):
        why.append("stereo")
    if has(r"^FAIL the run completed"):
        why.append("incomplete")
    m = re.search(r"^(PASS|FAIL) no SIREN raised while no siren was played \(false alarms\): (\d+) raised", text, re.M)
    row["false_alarms"] = m.group(2) if m else "err"
    m = re.search(r"^(PASS|FAIL) SIREN raised with source LIVE while the siren played", text, re.M)
    row["hit"] = ("1" if m.group(1) == "PASS" else "0") if m else "err"
    m = re.search(r"^(PASS|FAIL) the stream shows NO_SOUND when the live input stops", text, re.M)
    row["nosound_after_stop"] = ("1" if m.group(1) == "PASS" else "0") if m else "err"
    m = re.search(r"^our counters over the run \(listener\): blocks=(\d+) late=(\d+) dropped=(\d+)", text, re.M)
    row["blocks"], row["late"], row["dropped"] = m.groups() if m else ("err", "err", "err")
    if "err" in (row["false_alarms"], row["hit"]):
        why.append("outcome lines")
    row["valid"] = "0" if why else "1"
    row["invalid_why"] = ";".join(why)
    return row


def summarize(rows: list[dict[str, str]]) -> list[str]:
    lines = ["# live condition: the Mac's speaker and microphone through the air, LIVE through the Rust gate; "
             "one room, one Mac; counts only; outcomes over valid runs"]
    for cabin, _ in SETS:
        rs = [r for r in rows if r["cabin"] == cabin]
        ok = [r for r in rs if r.get("valid") == "1"]

        def total(key: str) -> int:
            return sum(int(r[key]) for r in ok if r.get(key, "err").isdigit())

        lines.append(f"{cabin}: runs={len(rs)} valid={len(ok)} invalid={[r['tag'] for r in rs if r.get('valid') != '1']} "
                     f"false_alarms={total('false_alarms')} runs_with_false_alarms="
                     f"{sum(1 for r in ok if r.get('false_alarms', '0') not in ('0', 'err'))} hits={total('hit')} "
                     f"nosound_after_stop={total('nosound_after_stop')} blocks={total('blocks')} "
                     f"late={total('late')} dropped={total('dropped')}")
    return lines


def write(out_dir: Path, rows: list[dict[str, str]]) -> list[str]:
    with open(out_dir / "live-runs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "err") for k in FIELDS})
    lines = summarize(rows)
    (out_dir / "live-summary.txt").write_text("\n".join(lines) + "\n")
    return lines


def rescore(out: str) -> int:
    """Parse the batch's logs again (the logs are the record; the CSV and summary come from them)."""
    out_dir = ROOT / out
    old = {r["tag"]: r for r in csv.DictReader(open(out_dir / "live-runs.csv"))}
    rows = []
    for cabin, _ in SETS:
        for k in range(1, RUNS + 1):
            tag = f"{cabin}-{k}"
            log = out_dir / f"live-{tag}.log"
            row = {"tag": tag, "cabin": cabin, "child_rc": old.get(tag, {}).get("child_rc", "err")}
            row.update(parse(log.read_text(), cabin) if log.exists() else
                       {"valid": "0", "invalid_why": "no log", "log_rc": "err"})
            rows.append(row)
            print(" ".join(f"{k}={row.get(k, 'err')}" for k in FIELDS))
    print("\n".join(write(out_dir, rows)))
    return 0


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "rescore":
        return rescore(argv[1])
    out = argv[1] if len(argv) == 2 and argv[0] == "--out" else "evidence/prereg-2026-12-11/live"
    why = prereg2.preflight()
    if why:
        print(f"live_counted: refused: {why}")
        return 2
    out_dir = ROOT / out
    if out_dir.exists() and any(out_dir.iterdir()):
        print(f"live_counted: refused: {out} already holds files; counted runs go to a new folder")
        return 2
    rows = []
    for cabin, music in SETS:
        for k in range(1, RUNS + 1):
            tag = f"{cabin}-{k}"
            p = subprocess.run([sys.executable, "-I", str(ROOT / "tests" / "target" / "live.py"), "--tag", tag,
                                "--music", music, "--siren-plays", "3", "--listen-seconds", "20", "--outdir", out],
                               cwd=ROOT, capture_output=True, text=True)
            log = out_dir / f"live-{tag}.log"
            row = {"tag": tag, "cabin": cabin, "child_rc": str(p.returncode)}
            row.update(parse(log.read_text(), cabin) if log.exists() else
                       {"valid": "0", "invalid_why": "no log", "log_rc": "err"})
            rows.append(row)
            print(" ".join(f"{k}={row.get(k, 'err')}" for k in FIELDS), flush=True)
    print("\n".join(write(out_dir, rows)))
    return 0 if len(rows) == RUNS * len(SETS) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
