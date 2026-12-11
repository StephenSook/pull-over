"""The PREREG counted runs (docs/PREREG.md): 5 conditions x 5 runs, fixed clip order.

Run with `python3 -I tests/target/run.py host-py prereg [--tag T]`. Makes the stereo's song
for case 2 (the first 40 s of our song city-lights-siren_take1, where its siren effect is),
pushes it, then runs tests/target/prereg_run.sh for each condition and run, in a fixed
order, and writes evidence/prereg/runs.csv (one row per run) and evidence/prereg/summary.txt.
Counts only, labelled with the platform PREREG names; age_ms values are redacted from the
raw output (QNX licence 4.6(i)); no timing figure is printed.
"""
from __future__ import annotations

import csv
import hashlib
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import run as harness  # noqa: E402

CONDITIONS = ["normal", "FLAT", "flag-only", "REFGATE=0", "stereo-kill"]
RUNS = 5
SONG = harness.DATA / "clean" / "own-music" / "city-lights-siren_take1.wav"
LABEL_TAIL = ("under TCG, 4 vCPU, 4 GB, on a MacBook Pro M5 Pro; recorded audio (REPLAY, MIXED); "
              "counts only")
FIELDS = ["cond", "run", "c1_hit", "c1_early", "c1_lead", "c2_false_alarms", "c3_hit", "c3_early", "c3_lead",
          "c4_hit", "c4_early", "c4_lead", "c4_ref_lost", "blocks", "late", "dropped"]
SIREN = harness.CLIPS["siren.wav"]
LEAD_BLOCKS = 32  # silence before the siren: the labelled onset is block 32 of the replay


def main() -> int:
    out_dir = ROOT / "evidence" / "prereg"
    out_dir.mkdir(parents=True, exist_ok=True)
    qemu = subprocess.run(["qemu-system-x86_64", "--version"], capture_output=True, text=True).stdout.split("\n")[0]
    label = f"QNX 8.0 (our image on the 805r1 quickstart) in {qemu.replace('QEMU emulator version', 'QEMU')} {LABEL_TAIL}"
    seg = Path(tempfile.mkdtemp(prefix="po-prereg-")) / "song40.wav"
    with wave.open(str(SONG), "rb") as r:
        params = r.getparams()
        pcm = r.readframes(min(r.getnframes(), 40 * params.framerate))
    with wave.open(str(seg), "wb") as w:
        w.setparams(params)
        w.writeframes(pcm)
    print(f"song for case 2: first 40 s of {SONG.name} ({params.framerate} Hz), sha256 "
          f"{hashlib.sha256(seg.read_bytes()).hexdigest()}")
    lead = seg.with_name("siren-lead.wav")
    with wave.open(str(SIREN), "rb") as r:
        sp = r.getparams()
        spcm = r.readframes(r.getnframes())
    with wave.open(str(lead), "wb") as w:
        w.setparams(sp)
        w.writeframes(bytes(2 * LEAD_BLOCKS * 1024 * sp.nchannels) + spcm)
    print(f"siren for cases 1, 3 and 4: {LEAD_BLOCKS} blocks of silence, then {SIREN.name}, sha256 "
          f"{hashlib.sha256(lead.read_bytes()).hexdigest()}")
    rc, out = harness.guest("run", "mkdir -p /tmp/po/prereg; echo ok")
    for f, name in ((seg, "song40.wav"), (lead, "siren-lead.wav")):
        rc, out = harness.guest("push", str(f), f"/tmp/po/prereg/{name}")
        if rc != 0:
            print(out)
            return 2
    rows, raw = [], []
    for cond in CONDITIONS:
        for k in range(1, RUNS + 1):
            rc, out = harness.guest("run", "--timeout", "400", f"sh /tmp/po/tests/prereg_run.sh {cond} {k}",
                                    timeout=400)
            out = harness.redact(out)
            raw.append(f"===== {cond} run {k} rc={rc}\n{out}\n")
            m = re.search(r"^RESULT (.*)$", out, re.M)
            if not m:
                print(f"{cond} run {k}: no RESULT line (rc={rc})")
                rows.append({"cond": cond, "run": str(k)})
                continue
            row = dict(kv.split("=", 1) for kv in m.group(1).split())
            rows.append(row)
            print("RESULT " + m.group(1))
    with open(out_dir / "runs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})
    (out_dir / "raw.log").write_text("".join(raw))
    lines = [f"# {label}", "# per condition: totals over its runs (hits count runs with a warning within 8 blocks)"]
    bad = 0
    for cond in CONDITIONS:
        rs = [r for r in rows if r.get("cond") == cond and "blocks" in r]
        def total(key):
            return sum(int(r[key]) for r in rs if r.get(key, "n/a").lstrip("-").isdigit())
        lines.append(f"{cond}: runs={len(rs)} c1_hits={total('c1_hit')} c1_early={total('c1_early')} "
                     f"c2_false_alarms={total('c2_false_alarms')} c3_hits={total('c3_hit')} c3_early={total('c3_early')} "
                     f"c4_hits={total('c4_hit')} c4_early={total('c4_early')} c4_ref_lost={total('c4_ref_lost')} "
                     f"blocks={total('blocks')} late={total('late')} dropped={total('dropped')}")
        bad += len(rs) != RUNS
    (out_dir / "summary.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"PREREG runs complete: {sum(1 for r in rows if 'blocks' in r)} of {len(CONDITIONS) * RUNS}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
