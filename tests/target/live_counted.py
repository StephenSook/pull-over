#!/usr/bin/env python3
"""The live condition of the PREREG amendment of 2026-12-11: 5 room runs, then 5 music runs.

  python3 -I tests/target/live_counted.py [--out evidence/prereg-2026-12-11/live]
  python3 -I tests/target/live_counted.py --amendment docs/PREREG-AMENDMENT-....md --out <folder>
  python3 -I tests/target/live_counted.py rescore <folder>    parse that batch's logs again

Each run is tests/target/live.py (the Mac's speaker and microphone, through the Rust gate,
labelled LIVE) with --listen-seconds 20 and --siren-plays 3:
  room-<k>    no stereo in the cabin
  music-<k>   our song late-drive_take1 from the same speaker (host/sink.py)
It refuses unless the amendment and the clip pins are committed and unchanged, the code under
test is clean (the same preflight as tests/target/prereg2.py) and the output folder is new.
Under a later --amendment it also refuses unless the code is the same as when that amendment
was committed; it then builds the QNX binaries from this checkout (tests/target/prereg2.py
build()), pushes them to /tmp/po/bin, restarts the stack from them (stack.sh build) and refuses
unless the running listener and classifier are those files (path and SHA-256, live-header.txt).
Each run is then valid only if its log shows the same two binaries running.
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


def parse(text: str, cabin: str, want: dict[str, str] | None = None) -> dict[str, str]:
    """`want`: binary name -> SHA-256 the run must show running from /tmp/po/bin (or None)."""
    def has(pattern: str) -> bool:
        return re.search(pattern, text, re.M) is not None

    row: dict[str, str] = {}
    m = re.search(r"^# rc: (\d+)", text, re.M)
    row["log_rc"] = m.group(1) if m else "err"
    why = [name for name, pattern in PREREQ if not has(pattern)]
    for name, digest in (want or {}).items():
        if not (has(rf"^running {name} /tmp/po/bin/{name}$") and not has(rf"^running {name} (?!/tmp/po/bin/{name}$)")
                and has(rf"^/tmp/po/bin/{name} {digest}$")):
            why.append(f"{name}-binary")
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


def wanted(out_dir: Path) -> dict[str, str] | None:
    """The binaries a batch under a later amendment must show running (from live-header.txt)."""
    head = out_dir / "live-header.txt"
    if not head.exists():
        return None
    return dict(re.findall(r"^# running (listener|classifier) /tmp/po/bin/\1 sha256 ([0-9a-f]{64})$", head.read_text(), re.M))


def stack_from_build(out_dir: Path) -> list[str] | str:
    """Build from this checkout, push, restart the stack from /tmp/po/bin and check what runs.
    Returns the header lines, or why the batch may not start."""
    import hashlib

    head = prereg2.git("rev-parse", "--short", "HEAD")
    brc, bout = prereg2.build()
    if brc != 0:
        print(bout[-2000:])
        return f"the QNX build at {head} failed rc={brc}"
    bins = ROOT / "build-qnx" / "po"
    items = [(bins / b, f"/tmp/po/bin/{b}", True) for b in prereg2.BINS]
    items += [(ROOT / "tests" / "target" / n, f"/tmp/po/tests/{n}", False) for n in ("lib.sh", "stack.sh")]
    items += [(ROOT / "config" / "slm" / "pullover.xml", "/tmp/po/cfg/pullover.xml", False),
              (ROOT / "config" / "secpol" / "slm-types.txt", "/tmp/po/cfg/slm-types.txt", False)]
    prereg2.harness.guest("run", "mkdir -p /tmp/po/bin /tmp/po/tests /tmp/po/cfg /tmp/po/log; echo ok")
    for src, dst, exe in items:
        rc, out = prereg2.harness.guest("push", str(src), dst, *(["--exec"] if exe else []))
        if rc != 0:
            print(out)
            return f"push of {src.name} failed rc={rc}"
    rc, out = prereg2.harness.guest("run", "--timeout", "120", "sh /tmp/po/tests/stack.sh build", timeout=180)
    print(out[-1500:])
    if rc != 0:
        return f"stack.sh build exited {rc}"
    rc, out = prereg2.harness.guest(
        "run", "for n in listener classifier; do for p in $(sudo -n pidin -p $n -f a 2>/dev/null | tail -n +2); do "
        "echo \"running $n $(sudo -n cat /proc/$p/exefile 2>/dev/null | tr -d '\\000')\"; done; done; "
        "python3 -c 'import hashlib,sys;[print(f, hashlib.sha256(open(f,\"rb\").read()).hexdigest()) "
        "for f in sys.argv[1:]]' /tmp/po/bin/listener /tmp/po/bin/classifier")
    hdr = [f"# live counted runs under {prereg2.AMENDMENT} (committed {prereg2.git('log', '--format=%h', '-1', '--', prereg2.AMENDMENT)})",
           f"# commit: {head}; QNX binaries built from it, pushed to /tmp/po/bin, stack restarted from them"]
    hdr += [f"# binary {b} sha256 {hashlib.sha256((bins / b).read_bytes()).hexdigest()}" for b in prereg2.BINS]
    for name in ("listener", "classifier"):
        local = hashlib.sha256((bins / name).read_bytes()).hexdigest()
        paths = re.findall(rf"^running {name} (\S*)\s*$", out, re.M)
        if rc != 0 or paths != [f"/tmp/po/bin/{name}"] or not re.search(rf"^/tmp/po/bin/{name} {local}$", out, re.M):
            print(out)
            return f"the running {name} is not this build's /tmp/po/bin/{name}"
        hdr.append(f"# running {name} /tmp/po/bin/{name} sha256 {local}")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "live-header.txt").write_text("\n".join(hdr) + "\n")
    return hdr


def rescore(out: str) -> int:
    """Parse the batch's logs again (the logs are the record; the CSV and summary come from them)."""
    out_dir = ROOT / out
    want = wanted(out_dir)
    old = {r["tag"]: r for r in csv.DictReader(open(out_dir / "live-runs.csv"))}
    rows = []
    for cabin, _ in SETS:
        for k in range(1, RUNS + 1):
            tag = f"{cabin}-{k}"
            log = out_dir / f"live-{tag}.log"
            row = {"tag": tag, "cabin": cabin, "child_rc": old.get(tag, {}).get("child_rc", "err")}
            row.update(parse(log.read_text(), cabin, want) if log.exists() else
                       {"valid": "0", "invalid_why": "no log", "log_rc": "err"})
            rows.append(row)
            print(" ".join(f"{k}={row.get(k, 'err')}" for k in FIELDS))
    print("\n".join(write(out_dir, rows)))
    return 0


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "rescore":
        return rescore(argv[1])
    opts = argv
    if len(opts) % 2 or any(k not in ("--out", "--amendment") for k in opts[::2]):
        print(__doc__)
        return 2
    args = dict(zip(opts[::2], opts[1::2]))
    out = args.get("--out", "evidence/prereg-2026-12-11/live")
    if "--amendment" in args:
        prereg2.set_amendment(args["--amendment"])
    why = prereg2.preflight()
    if why:
        print(f"live_counted: refused: {why}")
        return 2
    out_dir = ROOT / out
    if out_dir.exists() and any(out_dir.iterdir()):
        print(f"live_counted: refused: {out} already holds files; counted runs go to a new folder")
        return 2
    want = None
    if "--amendment" in args:
        hdr = stack_from_build(out_dir)
        if isinstance(hdr, str):
            print(f"live_counted: refused: {hdr}")
            return 2
        print("\n".join(hdr), flush=True)
        want = wanted(out_dir)
    rows = []
    for cabin, music in SETS:
        for k in range(1, RUNS + 1):
            tag = f"{cabin}-{k}"
            p = subprocess.run([sys.executable, "-I", str(ROOT / "tests" / "target" / "live.py"), "--tag", tag,
                                "--music", music, "--siren-plays", "3", "--listen-seconds", "20", "--outdir", out],
                               cwd=ROOT, capture_output=True, text=True)
            log = out_dir / f"live-{tag}.log"
            row = {"tag": tag, "cabin": cabin, "child_rc": str(p.returncode)}
            row.update(parse(log.read_text(), cabin, want) if log.exists() else
                       {"valid": "0", "invalid_why": "no log", "log_rc": "err"})
            rows.append(row)
            print(" ".join(f"{k}={row.get(k, 'err')}" for k in FIELDS), flush=True)
    print("\n".join(write(out_dir, rows)))
    return 0 if len(rows) == RUNS * len(SETS) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
