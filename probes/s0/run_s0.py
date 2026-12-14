#!/usr/bin/env python3
"""Push the S0 probes to the QNX guest, run each scenario, pull the raw output.

Usage (from the repo root, after `make -C probes/s0` in the QNX container):
  python3 -I probes/s0/run_s0.py push
  python3 -I probes/s0/run_s0.py run p1 [p2 ...]     (or: run all)
  python3 -I probes/s0/run_s0.py clean               (remove /tmp/s0 from the guest)

Raw output lands in .private/spikes/S0-raw/ (gitignored), one file per run, plus
commands.log with every guest command and the rc guest.py returned.
"""
from __future__ import annotations

import datetime
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
GUEST = [sys.executable, "-I", str(REPO / "tools" / "guest.py")]
BIN = REPO / "build-qnx" / "s0"
RUN = REPO / "probes" / "s0" / "run"
RAW = REPO / ".private" / "spikes" / "S0-raw"
PROBES = ["p1_channel", "p2_timer", "p3_resmgr", "p4_prio", "p5_ability", "p6_death", "p7_shm", "p8_dummy",
          "p9_toolchain"]

# tag -> (guest command, timeout seconds)
SCENARIOS: dict[str, list[tuple[str, str, int]]] = {
    "p1": [("p1", "sh /tmp/s0/run_p1.sh", 300)],
    "p2": [("p2", "sh /tmp/s0/run_p2.sh", 180)],
    "p3": [("p3", "sh /tmp/s0/run_p3.sh", 300)],
    "p4": [("p4", "sh /tmp/s0/run_p4.sh", 120)],
    "p5": [("p5", "sh /tmp/s0/run_p5.sh", 180)],
    "p6": [("p6_user", "sh /tmp/s0/run_p6.sh", 180), ("p6_root", "sudo -n sh /tmp/s0/run_p6.sh", 180)],
    "p7": [("p7", "sh /tmp/s0/run_p7.sh", 180)],
    "p8": [("p8", "sh /tmp/s0/run_p8.sh", 240), ("p8b", "sh /tmp/s0/run_p8b.sh", 180)],
    "p9": [("p9", "sh /tmp/s0/run_p9.sh", 60)],
}


def log(line: str) -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(RAW / "commands.log", "a") as f:
        f.write(f"{stamp} {line}\n")


def guest(*args: str, timeout: int = 120) -> tuple[int, str]:
    p = subprocess.run([*GUEST, *args], capture_output=True, text=True, timeout=timeout + 60)
    return p.returncode, p.stdout + p.stderr


def push() -> int:
    rc, out = guest("run", "--timeout", "30", "--", "mkdir -p /tmp/s0; echo ok")
    if rc != 0:
        print(out)
        return rc
    for name in PROBES:
        rc, out = guest("push", str(BIN / name), f"/tmp/s0/{name}", "--exec")
        print(out.strip())
        log(f"push {name} rc={rc}")
        if rc != 0:
            return rc
    for script in sorted(RUN.glob("run_p*.sh")):
        rc, out = guest("push", str(script), f"/tmp/s0/{script.name}")
        print(out.strip())
        log(f"push {script.name} rc={rc}")
        if rc != 0:
            return rc
    return 0


def run(keys: list[str]) -> int:
    if not keys or any(key not in SCENARIOS for key in keys):
        print(__doc__)
        return 2
    worst = 0
    for key in keys:
        for tag, cmd, tmo in SCENARIOS[key]:
            guest_cmd = f"{cmd} > /tmp/s0/{tag}.out 2>&1"
            rc, out = guest("run", "--timeout", str(tmo), "--", guest_cmd, timeout=tmo)
            log(f"run [{tag}] guest.py rc={rc} cmd: {guest_cmd} :: {out.strip()[-200:]}")
            print(f"[{tag}] guest.py rc={rc} {out.strip()[-200:]}")
            prc, pout = guest("pull", f"/tmp/s0/{tag}.out", str(RAW / f"{tag}.out"))
            log(f"pull {tag}.out rc={prc}")
            print(f"[{tag}] pull rc={prc}")
            worst = max(worst, abs(rc), abs(prc))
    return worst


def clean() -> int:
    code = "import shutil; shutil.rmtree('/tmp/s0', ignore_errors=True); import os; print('gone', not os.path.exists('/tmp/s0'))"
    rc, out = guest("run", "--timeout", "60", "--", f"sudo -n python3 -c \"{code}\"; ls -d /tmp/s0 2>&1; echo")
    log(f"clean rc={rc} :: {out.strip()}")
    print(out.strip())
    return rc


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    if argv[0] == "push":
        return push()
    if argv[0] == "run":
        keys = list(SCENARIOS) if argv[1:] == ["all"] else argv[1:]
        return run(keys)
    if argv[0] == "clean":
        return clean()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
