"""The stereo crashes and the warning still works: one uninterrupted run on a cold-booted guest.

Run with `python3 -I tests/target/run.py host-py wow [--tag T]` right after a cold boot of
ifs-po.bin. It starts nothing itself: every process it checks was started by the boot
image's own SLM (/dev/slm-po). It reads the dash stream from the Mac through the QEMU
forward 127.0.0.1:8090 -> guest 8080, the same way the dash does.

Input is the replayed siren clip mixed with what the stereo plays (pullctl replay --mix,
labelled REPLAY+MIXED where shown). In order, in one run:

  1. the stereo (tunes) is running;
  2. a siren replay raises SIREN on /dev/pullover (pullctl) and on the dash stream, with
     the listener using the stereo's reference (ref OK, procs.tunes is its pid);
  3. the warning clears;
  4. tunes is killed with kill -9; it is gone, and nothing restarts it;
  5. a second siren replay raises SIREN again, on /dev/pullover and on the dash stream,
     with the stereo gone (ref LOST: detection runs on the raw microphone);
The listener judges the reference with each microphone block, so `ref` and procs.tunes
only change while sound comes in: before the first replay they read NONE and 0.
  6. pullctl doctor still passes.

The order is proved by the log itself and by the dash stream's seq numbers (one per state
object, from this boot): seq(first SIREN) < seq(tunes seen gone) < seq(second SIREN).
Timing fields are redacted (QNX licence 4.6(i)).
"""
from __future__ import annotations

import json
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOST, PORT = "127.0.0.1", 8090
PRE = "P=/proc/boot/pullctl; [ -x $P ] || P=/tmp/po/bin/pullctl; C=/tmp/po/clips; "
REPLAY = "sudo -n $P replay $C/siren.wav --expect SIREN --mix; echo replay_rc=$?"


def redact(text: str) -> str:
    text = re.sub(r"\b(age_ms|since_ms)=\d+", r"\1=<redacted>", text)
    return re.sub(r"\b\d+(\.\d+)? ?ms\b", "<redacted> ms", text)


def guest(cmd: str, timeout: int = 120) -> str:
    p = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "guest.py"), "run", PRE + cmd], cwd=ROOT,
                       capture_output=True, text=True, timeout=timeout)
    return redact((p.stdout + p.stderr).strip())


def show(obj: dict | None) -> str:
    if not obj:
        return "none"
    o = {k: ("<redacted>" if k in ("age_ms", "since_ms") else v) for k, v in obj.items()}
    return json.dumps(o)


class Stream(threading.Thread):
    """Reads the dash stream (GET /state) and keeps every state object."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.states: list[dict] = []
        self.error = ""
        self.lock = threading.Lock()

    def run(self) -> None:
        try:
            s = socket.create_connection((HOST, PORT), timeout=5)
            s.sendall(f"GET /state HTTP/1.1\r\nHost: {HOST}\r\nAccept: text/event-stream\r\n\r\n".encode())
            f = s.makefile("rb")
            status = f.readline().decode().strip()
            if not status.startswith("HTTP/1.1 200"):
                self.error = f"status line {status!r}"
                return
            while f.readline() not in (b"\r\n", b""):
                pass
            event, data = "", ""
            while True:
                line = f.readline()
                if not line:
                    self.error = "stream closed"
                    return
                line = line.decode().rstrip("\r\n")
                if line == "":
                    if event == "state":
                        with self.lock:
                            self.states.append(json.loads(data))
                    event, data = "", ""
                elif line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    data += line[5:].strip()
        except OSError as e:
            self.error = f"{type(e).__name__}: {e}"

    def last_seq(self) -> int:
        with self.lock:
            return self.states[-1]["seq"] if self.states else -1

    def wait_for(self, pred, after_seq: int, timeout: float) -> dict | None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            with self.lock:
                for st in self.states:
                    if st["seq"] > after_seq and pred(st):
                        return st
            time.sleep(0.2)
        return None


BAD = 0


def check(name: str, ok: bool, note: str = "") -> bool:
    global BAD
    print(f"{'PASS' if ok else 'FAIL'} {name}{': ' + note if note else ''}")
    BAD += 0 if ok else 1
    return ok


def field(text: str, key: str) -> str:
    m = re.findall(rf"\b{key}=(\S+)", text)
    return m[-1] if m else ""


def main() -> int:
    print("== the guest as the boot image started it (nothing started by this test)")
    print(guest("uname -v; echo '-- our files in the boot image'; "
                "ls /proc/boot | grep -E '^(po_shm_init|pullover|listener|mic|classifier|tunes|bridge|pullctl|pullover\\.xml)$'; "
                "echo '-- SLM instances'; sudo -n pidin -p slm arguments; "
                "echo '-- the stack (pid, tid, name, uid, priority)'; "
                "for n in mic listener pullover bridge classifier tunes; do sudo -n pidin -p $n -F '%a %b %N %U %p'; done"))

    order: list[str] = []
    s = Stream()
    s.start()
    time.sleep(2)
    check("the dash stream answers from a cold boot (GET /state on the bridge)", not s.error and s.last_seq() >= 0,
          s.error or f"{len(s.states)} state objects so far")

    print("\n== 1. the stereo is playing")
    out = guest("t=$(sudo -n pidin -p tunes -F '%a' | grep -v pid | head -1 | tr -d ' '); echo tunes_pid=$t; "
                "[ -n \"$t\" ] && sudo -n kill -0 $t && echo tunes_alive=1; $P status")
    print(out)
    tpid = field(out, "tunes_pid")
    alive = field(out, "tunes_alive") == "1"
    if check("tunes runs (pid found, kill -0 succeeds)", bool(tpid) and alive, f"pid={tpid or 'none'}"):
        order.append(f"tunes alive pid={tpid} seq={s.last_seq()}")

    print("\n== 2. first siren replay, the stereo playing (REPLAY+MIXED)")
    seq0 = s.last_seq()
    out = guest(REPLAY)
    print(out)
    ok_dev = field(out, "replay_rc") == "0" and field(out, "final") == "SIREN"
    check("/dev/pullover: SIREN (pullctl replay --expect SIREN rc 0)", ok_dev, f"replay_rc={field(out, 'replay_rc')}")
    siren1 = s.wait_for(lambda x: x["state"] == "SIREN", seq0, 20)
    print("stream:", show(siren1))
    ok_stream = check("the dash stream: SIREN", siren1 is not None)
    if siren1:
        check("that SIREN is labelled as replayed and mixed (source not LIVE)", siren1.get("source") != "LIVE",
              f"source={siren1.get('source')}")
        check("that SIREN has the stereo running (procs.tunes is its pid, ref OK)",
              str(siren1.get("procs", {}).get("tunes")) == tpid and siren1.get("ref") == "OK",
              f"procs.tunes={siren1.get('procs', {}).get('tunes')} ref={siren1.get('ref')}")
    if ok_dev and ok_stream:
        order.append(f"alert 1 seq={siren1['seq']}")

    print("\n== 3. the warning clears")
    calm = s.wait_for(lambda x: x["state"] not in ("SIREN", "CLEARING"), siren1["seq"] if siren1 else seq0, 60)
    print("stream:", show(calm))
    check("the dash stream leaves SIREN and CLEARING", calm is not None, calm["state"] if calm else "still up")

    print("\n== 4. the stereo crashes: kill -9 tunes")
    count = "n=$(sudo -n pidin -p tunes -F '%a' | grep -v pid | wc -l | tr -d ' '); echo tunes_procs=$n; $P status"
    if tpid:
        out = guest(f"echo killing tunes pid={tpid}; sudo -n kill -9 {tpid}; sleep 5; "
                    f"sudo -n kill -0 {tpid} 2>/dev/null && echo tunes_alive=1 || echo tunes_alive=0; " + count)
    else:
        out = guest("echo no tunes pid: nothing to kill; " + count)
    print(out)
    gone = bool(tpid) and field(out, "tunes_alive") == "0" and field(out, "tunes_procs") == "0"
    check("tunes is gone and nothing restarted it (kill -0 fails, no tunes process)", gone,
          f"tunes_alive={field(out, 'tunes_alive')} tunes_procs={field(out, 'tunes_procs')}")
    time.sleep(1.5)
    dead_seq = s.last_seq()
    print(f"stream seq when tunes was seen gone: {dead_seq}")
    if gone:
        order.append(f"tunes dead seq={dead_seq}")

    print("\n== 5. second siren replay, the stereo gone (REPLAY+MIXED, nothing to mix in)")
    seq1 = s.last_seq()
    out = guest(REPLAY + "; sudo -n pidin -p tunes -F '%a' | grep -v pid | wc -l | tr -d ' ' | sed 's/^/tunes_procs=/'")
    print(out)
    ok_dev = field(out, "replay_rc") == "0" and field(out, "final") == "SIREN"
    check("/dev/pullover: SIREN again (pullctl replay --expect SIREN rc 0)", ok_dev, f"replay_rc={field(out, 'replay_rc')}")
    check("the stereo is still gone", field(out, "tunes_procs") == "0", f"tunes_procs={field(out, 'tunes_procs')}")
    siren2 = s.wait_for(lambda x: x["state"] == "SIREN", seq1, 20)
    print("stream:", show(siren2))
    ok_stream = check("the dash stream: SIREN again", siren2 is not None)
    if siren2:
        check("that SIREN ran on the raw microphone (ref LOST, no stereo pid)",
              siren2.get("ref") == "LOST" and not siren2.get("procs", {}).get("tunes"),
              f"ref={siren2.get('ref')} procs.tunes={siren2.get('procs', {}).get('tunes')}")
    if ok_dev and ok_stream:
        order.append(f"alert 2 seq={siren2['seq']}")

    print("\n== 6. doctor")
    out = guest("$P doctor; echo doctor_rc=$?")
    print(out)
    check("pullctl doctor passes with the stereo gone", field(out, "doctor_rc") == "0")

    print("\n== order")
    for i, o in enumerate(order, 1):
        print(f"ORDER {i} {o}")
    seqs = [int(field(o, "seq")) for o in order if field(o, "seq")]
    check("all four steps happened, in order (tunes alive, alert, tunes dead, alert again)",
          len(order) == 4 and order[0].startswith("tunes alive") and order[1].startswith("alert 1")
          and order[2].startswith("tunes dead") and order[3].startswith("alert 2") and seqs == sorted(seqs)
          and len(set(seqs)) == len(seqs), f"steps={len(order)} seqs={seqs}")
    print(f"WOW verdict failed_checks={BAD} rc={0 if BAD == 0 else 1}")
    return 0 if BAD == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
