#!/usr/bin/env python3
"""Counted runs under the PREREG amendment of 2026-12-11 (docs/PREREG-AMENDMENT-2026-12-11.md).

  python3 -I tests/target/prereg2.py make           build the clips into .private/prereg2/, print SHA-256
  python3 -I tests/target/prereg2.py pin            write tests/target/prereg2_clips.sha256 (once, then commit)
  python3 -I tests/target/prereg2.py run [--out D]  the counted runs: 4 conditions x 5 runs, fixed order

`run` refuses unless the amendment and the pins are committed, the code under test is clean,
every clip matches its pin, and build-qnx/po holds the QNX binaries (built from HEAD with
`make -f Makefile.qnx` in the qnx-dev container). It pushes the binaries, the scripts and the
clips, runs tests/target/prereg2_run.sh for each condition and run, and writes runs.csv,
summary.txt, raw.log and harness.log to evidence/prereg-2026-12-11/ (or --out). Counts only;
ages are redacted (QNX licence 4.6(i)).

Clips (all 16 kHz mono PCM16, made from gitignored data in ml/data/; never committed):
  song40.wav        first 40 s of our song city-lights-siren_take1 (as in the first counted runs)
  siren-lead.wav    32 blocks of silence, then siren_alone__sound_668 (as in the first counted runs)
  siren-long.wav    32 blocks of silence, then siren_alone__sound_668 three times
  baked.wav         siren-lead.wav plus the same length of our song late-drive_take1 from 0 s,
                    added sample by sample (unity gain, clipped to 16 bits)
  car-alarm-a.wav   Freesound 733086 (itinerantmonk108, "a car alarm changing pitch", CC0)
  car-alarm-b.wav   Freesound 523685 (vero.marengere, "car alarm system during rainfall", CC0)
"""
from __future__ import annotations

import csv
import hashlib
import re
import subprocess
import sys
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import run as harness  # noqa: E402

DATA = harness.DATA
CLIPDIR = ROOT / ".private" / "prereg2"
PINS = ROOT / "tests" / "target" / "prereg2_clips.sha256"
AMENDMENT = "docs/PREREG-AMENDMENT-2026-12-11.md"
CONDITIONS = ["normal", "AI-off", "REFGATE=0", "AI-off+REFGATE=0"]
RUNS = 5
LEAD_BLOCKS = 32
BLOCK = 1024
SIREN = DATA / "mixes" / "heldout" / "siren_alone__sound_668.wav"
CITY = DATA / "clean" / "own-music" / "city-lights-siren_take1.wav"
LATE = DATA / "clean" / "own-music" / "late-drive_take1.wav"
CAR_A = DATA / "raw" / "car-alarm" / "freesound-733086-hq.mp3"
CAR_B = DATA / "raw" / "car-alarm" / "freesound-523685-hq.mp3"
BINS = ["po_shm_init", "pullover", "listener", "mic", "classifier", "tunes", "pullctl", "po_floodgen"]
FIELDS = ["cond", "run", "c1_hit", "c1_early", "c1_lead", "c2_false_alarms", "c3_hit", "c3_early", "c3_lead",
          "r1_hit", "r1_early", "r1_lead", "r1_ref_lost", "r2_up", "r2_kill_at", "r2_ref_lost", "r2_dropped",
          "r2_final", "ca_false_alarms", "cb_false_alarms", "blocks", "late", "dropped"]
LABEL = ("QNX 8.0 (our image on the 805r1 quickstart) in QEMU under TCG, 4 vCPU, 4 GB, on a MacBook Pro M5 Pro "
         "shared with other work; recorded audio (REPLAY, MIXED); counts only")


def pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as r:
        if (r.getnchannels(), r.getsampwidth(), r.getframerate()) != (1, 2, 16000):
            raise SystemExit(f"{path.name}: need 16 kHz mono PCM16")
        return r.readframes(r.getnframes())


def write(path: Path, data: bytes) -> None:
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(data)


def add(a: bytes, b: bytes) -> bytes:
    import array

    x, y = array.array("h", a), array.array("h", b[: len(a)])
    if sys.byteorder == "big":
        x.byteswap()
        y.byteswap()
    out = array.array("h", (max(-32768, min(32767, p + q)) for p, q in zip(x, y)))
    out.extend(x[len(y):])
    if sys.byteorder == "big":
        out.byteswap()
    return out.tobytes()


def decode(src: Path) -> bytes:
    """An MP3 to 16 kHz mono PCM16 with ffmpeg (deterministic for one ffmpeg build)."""
    p = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", "16000",
                        "-f", "s16le", "-"], capture_output=True, check=True)
    return p.stdout


def make() -> dict[str, str]:
    CLIPDIR.mkdir(parents=True, exist_ok=True)
    silence = bytes(2 * LEAD_BLOCKS * BLOCK)
    siren = pcm(SIREN)
    lead = silence + siren
    clips = {
        "song40.wav": pcm(CITY)[: 2 * 40 * 16000],
        "siren-lead.wav": lead,
        "siren-long.wav": silence + siren * 3,
        "baked.wav": add(lead, pcm(LATE)),
        "car-alarm-a.wav": decode(CAR_A),
        "car-alarm-b.wav": decode(CAR_B),
    }
    out = {}
    for name, data in clips.items():
        write(CLIPDIR / name, data)
        out[name] = hashlib.sha256((CLIPDIR / name).read_bytes()).hexdigest()
    return out


def pins() -> dict[str, str]:
    return {name: digest for digest, name in (line.split() for line in PINS.read_text().splitlines() if line.strip())}


def git(*args: str) -> str:
    return harness.git(*args)


def refuse(why: str) -> int:
    print(f"prereg2: refused: {why}")
    return 2


def run(out_dir: Path) -> int:
    if not git("log", "--format=%h", "-1", "--", AMENDMENT):
        return refuse(f"{AMENDMENT} is not committed")
    if not git("log", "--format=%h", "-1", "--", str(PINS.relative_to(ROOT))) or git("status", "--porcelain", "--", str(PINS.relative_to(ROOT))):
        return refuse("the clip pins are not committed")
    if harness.code_state() != "clean" or git("status", "--porcelain", "--", "tests/target/prereg2.py", "tests/target/prereg2_run.sh"):
        return refuse("the code under test is not clean")
    made, pinned = make(), pins()
    if made != pinned:
        bad = sorted(n for n in set(made) | set(pinned) if made.get(n) != pinned.get(n))
        return refuse(f"clips differ from their pins: {bad}")
    bins = ROOT / "build-qnx" / "po"
    if any(not (bins / b).is_file() for b in BINS):
        return refuse("build-qnx/po lacks a binary; build it from HEAD first")
    out_dir.mkdir(parents=True, exist_ok=True)
    load = lambda: subprocess.run(["sysctl", "-n", "vm.loadavg"], capture_output=True, text=True).stdout.strip()  # noqa: E731
    head = [f"# counted runs under {AMENDMENT}", f"# started: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}",
            f"# commit: {git('rev-parse', '--short', 'HEAD')} (code under test {harness.code_state()})",
            *harness.qemu_header().splitlines(), f"# Mac load average at start (other work shares this Mac): {load()}",
            f"# label: {LABEL}"]
    head += [f"# binary {b} sha256 {hashlib.sha256((bins / b).read_bytes()).hexdigest()}" for b in BINS]
    head += [f"# clip {n} sha256 {d}" for n, d in sorted(made.items())]
    print("\n".join(head))
    rc, out = harness.guest("run", "mkdir -p /tmp/po/bin /tmp/po/tests /tmp/po/prereg2 /tmp/po/log; echo ok")
    items = [(bins / b, f"/tmp/po/bin/{b}", True) for b in BINS]
    items += [(ROOT / "tests" / "target" / s, f"/tmp/po/tests/{s}", False) for s in ("lib.sh", "prereg2_run.sh")]
    items += [(CLIPDIR / n, f"/tmp/po/prereg2/{n}", False) for n in sorted(made)]
    for src, dst, exe in items:
        rc, out = harness.guest("push", str(src), dst, *(["--exec"] if exe else []))
        if rc != 0:
            print(out)
            return refuse(f"push of {src.name} failed rc={rc}")
    print(f"pushed {len(items)} files (hashes checked by tools/guest.py)")
    rows, raw = [], []
    for cond in CONDITIONS:
        for k in range(1, RUNS + 1):
            rc, out = harness.guest("run", "--timeout", "600", f"sh /tmp/po/tests/prereg2_run.sh {cond} {k}", timeout=600)
            out = harness.redact(out)
            raw.append(f"===== {cond} run {k} rc={rc}\n{out}\n")
            m = re.search(r"^RESULT (.*)$", out, re.M)
            if not m:
                print(f"{cond} run {k}: no RESULT line (rc={rc})")
                rows.append({"cond": cond, "run": str(k)})
                continue
            rows.append(dict(kv.split("=", 1) for kv in m.group(1).split()))
            print("RESULT " + m.group(1), flush=True)
    with open(out_dir / "runs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})
    (out_dir / "raw.log").write_text("".join(raw))
    lines = [f"# {LABEL}", "# per condition: totals over its runs (hits count runs with a warning within 8 blocks)"]
    bad = 0
    for cond in CONDITIONS:
        rs = [r for r in rows if r.get("cond") == cond and "blocks" in r]

        def total(key: str) -> int:
            return sum(int(r[key]) for r in rs if r.get(key, "n/a").lstrip("-").isdigit())

        finals = {}
        for r in rs:
            finals[r.get("r2_final", "?")] = finals.get(r.get("r2_final", "?"), 0) + 1
        lines.append(
            f"{cond}: runs={len(rs)} c1_hits={total('c1_hit')} c1_early={total('c1_early')} "
            f"c2_false_alarms={total('c2_false_alarms')} c3_hits={total('c3_hit')} c3_early={total('c3_early')} "
            f"r1_hits={total('r1_hit')} r1_early={total('r1_early')} r1_ref_lost={total('r1_ref_lost')} "
            f"r2_up={total('r2_up')} r2_ref_lost={total('r2_ref_lost')} r2_dropped={total('r2_dropped')} "
            f"r2_final={','.join(f'{k}:{v}' for k, v in sorted(finals.items()))} "
            f"ca_false_alarms={total('ca_false_alarms')} cb_false_alarms={total('cb_false_alarms')} "
            f"blocks={total('blocks')} late={total('late')} dropped={total('dropped')} "
            f"replay_errors={sum(1 for r in rs for key in ('c1_hit', 'c3_hit', 'r1_hit', 'r2_up', 'ca_false_alarms', 'cb_false_alarms') if r.get(key) == 'err')}")
        bad += len(rs) != RUNS
    (out_dir / "summary.txt").write_text("\n".join(lines) + "\n")
    tail = [f"# ended: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}", f"# Mac load average at end: {load()}",
            f"# runs with a RESULT line: {sum(1 for r in rows if 'blocks' in r)} of {len(CONDITIONS) * RUNS}"]
    (out_dir / "harness.log").write_text("\n".join(head + [""] + lines + [""] + tail) + "\n")
    print("\n".join(lines + tail))
    return 0 if bad == 0 else 1


def main(argv: list[str]) -> int:
    if argv[:1] == ["make"]:
        for name, digest in sorted(make().items()):
            print(f"{digest}  {name}")
        return 0
    if argv[:1] == ["pin"]:
        PINS.write_text("".join(f"{d}  {n}\n" for n, d in sorted(make().items())))
        print(PINS.read_text(), end="")
        return 0
    if argv[:1] == ["run"]:
        out = ROOT / "evidence" / "prereg-2026-12-11"
        if len(argv) == 3 and argv[1] == "--out":
            out = ROOT / argv[2]
        return run(out)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
