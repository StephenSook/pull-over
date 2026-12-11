"""Cuts the stereo during a counted replay and records what the state did (runs on the QNX guest).

  python3 prereg2_cut.py <pullctl> blocks <K> <base> <clip_blocks>
  python3 prereg2_cut.py <pullctl> siren 0 <base> <clip_blocks>

<base> is the microphone block seq read just before the replay started; the clip's blocks
are base+1 .. base+clip_blocks (give or take the source change). The helper polls
`pullctl status` (not the replay's log, which pullctl writes only when it exits) and:
  blocks K   kills the stereo once the clip is K blocks in (source REPLAY or MIXED)
  siren      kills the stereo at the first SIREN with source MIXED inside the clip
It kills the exact pid that status names as the stereo (`kill -9`; with the stereo gate off
status names none, and the one tunes pid that pidin lists is used), then watches that pid
until it is gone. Printed, one per line, in order:
  S seq=.. state=.. ref=.. source=.. tunes=..   each change of those fields while it polls
  TRIGGER seq=..                                the block at which it decided to cut
  KILL pid=.. rc=..                             the kill command's exit code
  GONE seq=..                                   the first poll after which the pid is gone
  END seq=.. state=.. ref=..                    the last poll (past the clip's last block)
  NOTRIGGER                                     the condition never held inside the clip
Counts and states only; no times are printed.
"""
from __future__ import annotations

import re
import subprocess
import sys
import time

FIELD = re.compile(r"\b(state|mic_seq|ref|source|tunes)=(\S+)")


def status(pullctl: str) -> dict[str, str]:
    out = subprocess.run([pullctl, "status"], capture_output=True, text=True).stdout
    return {k: v for k, v in FIELD.findall(out.split("\n", 1)[0])}


def stereo_pid(s: dict[str, str]) -> str:
    """The stereo's pid: from status, or (with the stereo gate off, when the listener does not
    report it and status says 0) from pidin."""
    pid = s.get("tunes", "0")
    if pid not in ("0", ""):
        return pid
    out = subprocess.run(["sudo", "-n", "pidin", "-p", "tunes", "-F", "%a"], capture_output=True, text=True).stdout
    pids = [w for w in out.split() if w.isdigit()]
    return pids[0] if len(pids) == 1 else "0"


def alive(pid: str) -> bool:
    return subprocess.run(["sudo", "-n", "kill", "-0", pid], capture_output=True).returncode == 0


def main(argv: list[str]) -> int:
    pullctl, mode, k, base, clip = argv[0], argv[1], int(argv[2]), int(argv[3]), int(argv[4])
    last = base + clip
    end = time.monotonic() + 3 * clip * 0.064 + 20
    shown = None
    cut_pid = None
    gone = False
    s = {}
    while time.monotonic() < end:
        s = status(pullctl)
        if "mic_seq" not in s:
            time.sleep(0.05)
            continue
        seq = int(s["mic_seq"])
        key = (s.get("state"), s.get("ref"), s.get("source"), s.get("tunes"))
        if key != shown:
            print(f"S seq={seq} state={key[0]} ref={key[1]} source={key[2]} tunes={key[3]}", flush=True)
            shown = key
        if cut_pid is None and base < seq <= last:
            ready = (mode == "blocks" and seq - base >= k and s.get("source") in ("REPLAY", "MIXED")) or \
                    (mode == "siren" and s.get("state") == "SIREN" and s.get("source") == "MIXED")
            pid = stereo_pid(s) if ready else "0"
            if ready and pid not in ("0", ""):
                print(f"TRIGGER seq={seq}", flush=True)
                rc = subprocess.run(["sudo", "-n", "kill", "-9", pid], capture_output=True).returncode
                print(f"KILL pid={pid} rc={rc}", flush=True)
                cut_pid = pid
                continue
        if cut_pid is not None and not gone and not alive(cut_pid):
            print(f"GONE seq={seq}", flush=True)
            gone = True
        if seq > last + 4:
            break
        time.sleep(0.05)
    if cut_pid is None:
        print("NOTRIGGER", flush=True)
    print(f"END seq={s.get('mic_seq', '?')} state={s.get('state', '?')} ref={s.get('ref', '?')}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
