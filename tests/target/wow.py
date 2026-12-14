"""The stereo crashes and the warning still works: one uninterrupted run on a cold-booted guest.

Run with `python3 -I tests/target/run.py host-py wow [--tag T]` right after a cold boot of
ifs-po.bin (run.py push first, for the clip). It starts no process itself: every process it
checks was started by the boot image's own SLM (/dev/slm-po). It reads the dash stream from
the Mac through the QEMU forward 127.0.0.1:8090 -> guest 8080, the same way the dash does.

Inputs, all recorded, labelled where shown:
  - the stereo: tunes plays the media disk's songs (tools/build_media_po.py: our own songs
    late-drive_take1 and windows-down_take1, looping). It has played since the boot, so each
    run meets them at a different place. The first runs had no media disk and played
    /tmp/po/tunes (city-lights-siren_take1, then late-drive_take1);
  - the cabin with only the stereo: `pullctl source none --mix`, the microphone hears what
    tunes plays through the stand-in speaker path (source MIXED);
  - the siren under music: under-music.wav, the held-out ML mix
    siren+song__sound_100__late-drive_take1_seg02__-6dB.wav (an ambulance siren 6 dB under
    a late-drive segment). It was picked before the first run and is not tuned. It is
    replayed alone (source REPLAY), so the cabin hears the clip's music and siren and not
    tunes' own output; the clip's music is not time-aligned with what tunes plays, so the
    listener's stereo gate cannot take it out. The result can change from boot to boot
    (evidence/target/wow-build3-20261214/README.md); tests/target/stereo_kill.py is the run
    of a counted case.

In order, in one run:
  1. tunes is running and the cabin hears it: the stream shows LISTENING, ref OK and
     procs.tunes = tunes' pid (no warning for music alone);
  2. the siren-under-music clip raises SIREN on /dev/pullover (pullctl's event lines while
     the clip plays) and on the stream; the clip's siren ends before the clip does, so the
     state after its last block is reported, not checked (pullctl's --expect verdict);
  3. back to the stereo alone: the stream shows LISTENING again;
  4. tunes is killed with kill -9; it is gone and nothing restarts it;
  5. the same clip again raises SIREN on /dev/pullover and on the stream, with ref LOST and
     no stereo pid;
  6. pullctl doctor still passes.

The order is proved by the log and by the stream's seq numbers (one per state object from
this boot). The listener judges the reference with each microphone block, so `ref` and
procs.tunes change only while sound comes in.

The stream is also saved, every state object as received, to evidence/target/wow-stream.jsonl
in the dash's replay format (each object plus t_ms, ms since the first object, taken on the
Mac when it arrived, and recv_utc), with since_ms and age_ms as the bridge sent them: they
are our application's state, not QNX component timing. The steps' times go to
evidence/target/wow-stream.notes.json in the replay index's notes format.
"""
from __future__ import annotations

import datetime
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
CLIP = "under-music.wav"
REPLAY = f"sudo -n $P replay $C/{CLIP} --expect SIREN; echo replay_rc=$?"
STEREO_ONLY = "sudo -n $P source none --mix; echo source_rc=$?"
JSONL = ROOT / "evidence" / "target" / "wow-stream.jsonl"
NOTES = ROOT / "evidence" / "target" / "wow-stream.notes.json"


def redact(text: str) -> str:
    """For the log only (the JSONL keeps the bridge's values)."""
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
    """Reads the dash stream (GET /state) and keeps every state object with its arrival time."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.states: list[dict] = []
        self.arrivals: list[tuple[float, str]] = []  # (monotonic s, UTC ISO) per state object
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
                        obj = json.loads(data)
                        now = time.monotonic()
                        utc = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")
                        with self.lock:
                            self.states.append(obj)
                            self.arrivals.append((now, utc))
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
MARKS: list[tuple[float, str]] = []


def check(name: str, ok: bool, note: str = "") -> bool:
    global BAD
    print(f"{'PASS' if ok else 'FAIL'} {name}{': ' + note if note else ''}")
    BAD += 0 if ok else 1
    return ok


def mark(text: str) -> None:
    MARKS.append((time.monotonic(), text))
    print(f"-- mark: {text}")


def raised(out: str) -> int:
    """SIREN events pullctl replay read from /dev/pullover while the clip played."""
    return len(re.findall(r"^event seq=\d+ state=SIREN\b", out, re.M))


def field(text: str, key: str) -> str:
    m = re.findall(rf"\b{key}=(\S+)", text)
    return m[-1] if m else ""


def cleared(states: list[dict], ended: int) -> tuple[bool, str]:
    """Whether the warning was over after the clip: among the frames after stream seq `ended`
    (read once the replay had finished), the last one says LISTENING or NO_SOUND, and from the
    first such frame on no other state came: a warning that returns is not a clear. Nor is a
    service that died or does not answer. HELD can come just before NO_SOUND, when the clip's
    last block is three periods old (evidence/target/wow-final-stream.jsonl has one)."""
    after = [x["state"] for x in states if x["seq"] > ended]
    calm = [i for i, st in enumerate(after) if st in ("LISTENING", "NO_SOUND")]
    rest = after[calm[0]:] if calm else []
    ok = bool(rest) and all(st in ("LISTENING", "NO_SOUND") for st in rest) and not any(
        st in ("STATE_DOWN", "RESTARTING") for st in after)
    return ok, f"states after the clip={sorted(set(after))}, last={after[-1] if after else 'none'}"


def save(s: Stream) -> None:
    with s.lock:
        rows = list(zip(s.arrivals, s.states))
    if not rows:
        return
    t0 = rows[0][0][0]
    with JSONL.open("w") as f:
        for (t, utc), obj in rows:
            f.write(json.dumps({"t_ms": round((t - t0) * 1000), "recv_utc": utc, **obj}) + "\n")
    notes = [{"t_ms": max(0, round((t - t0) * 1000)), "text": text} for t, text in MARKS]
    NOTES.write_text(json.dumps(notes, indent=2) + "\n")
    print(f"saved {len(rows)} state objects to {JSONL.relative_to(ROOT)} and {len(notes)} notes to "
          f"{NOTES.relative_to(ROOT)}")


def main() -> int:
    print("== the guest as the boot image started it (no process started by this test)")
    print(guest("uname -v; echo '-- our files in the boot image'; "
                "ls /proc/boot | grep -E '^(po_shm_init|pullover|listener|mic|classifier|tunes|bridge|pullctl|pullover\\.xml)$'; "
                "echo '-- SLM instances'; sudo -n pidin -p slm arguments; "
                "echo '-- the stack (pid, tid, name, uid, priority)'; "
                "for n in mic listener pullover bridge classifier tunes; do sudo -n pidin -p $n -F '%a %b %N %U %p'; done; "
                f"echo '-- the clip'; ls -l $C/{CLIP}"))

    order: list[str] = []
    s = Stream()
    s.start()
    time.sleep(2)
    check("the dash stream answers from a cold boot (GET /state on the bridge)", not s.error and s.last_seq() >= 0,
          s.error or f"{len(s.states)} state objects so far")

    print("\n== 1. the stereo is playing and the cabin hears it (source MIXED)")
    out = guest("t=$(sudo -n pidin -p tunes -F '%a' | grep -v pid | head -1 | tr -d ' '); echo tunes_pid=$t; "
                "[ -n \"$t\" ] && sudo -n kill -0 $t && echo tunes_alive=1; " + STEREO_ONLY)
    mark("The stereo plays our own music. The cabin microphone hears it.")
    print(out)
    tpid = field(out, "tunes_pid")
    alive = field(out, "tunes_alive") == "1"
    check("tunes runs (pid found, kill -0 succeeds)", bool(tpid) and alive, f"pid={tpid or 'none'}")
    seqa = s.last_seq()
    music = s.wait_for(lambda x: x["state"] == "LISTENING" and x.get("ref") == "OK"
                       and str(x.get("procs", {}).get("tunes")) == tpid, seqa, 30)
    print("stream:", show(music))
    if check("the stream: LISTENING with the stereo's reference (ref OK, procs.tunes is its pid)", music is not None):
        order.append(f"tunes alive pid={tpid} seq={music['seq']}")
    time.sleep(8)
    seqb = s.last_seq()
    with s.lock:
        warned = [x["state"] for x in s.states if music and music["seq"] <= x["seq"] <= seqb
                  and x["state"] in ("SIREN", "CLEARING")]
    check("no warning for the music alone", music is not None and not warned, f"warning states={len(warned)}")

    print(f"\n== 2. the siren under music ({CLIP}, REPLAY), the stereo playing")
    seq0 = s.last_seq()
    mark("A siren 6 dB under the music (recorded clip, REPLAY).")
    out = guest(REPLAY)
    print(out)
    ok_dev = raised(out) >= 1
    check("/dev/pullover: SIREN while the clip played (pullctl's event lines)", ok_dev,
          f"siren_events={raised(out)} (reported: state after the clip's last block={field(out, 'final')}, "
          f"replay_rc={field(out, 'replay_rc')})")
    siren1 = s.wait_for(lambda x: x["state"] == "SIREN", seq0, 20)
    print("stream:", show(siren1))
    ok_stream = check("the stream: SIREN", siren1 is not None)
    if siren1:
        check("that SIREN is labelled as recorded (source REPLAY)", siren1.get("source") == "REPLAY",
              f"source={siren1.get('source')}")
        check("that SIREN has the stereo running (procs.tunes is its pid, ref OK)",
              str(siren1.get("procs", {}).get("tunes")) == tpid and siren1.get("ref") == "OK",
              f"procs.tunes={siren1.get('procs', {}).get('tunes')} ref={siren1.get('ref')}")
    if ok_dev and ok_stream:
        order.append(f"alert 1 seq={siren1['seq']}")

    print("\n== 3. back to the stereo alone")
    switched = s.last_seq()  # the replay's own LISTENING frames are before this one
    out = guest(STEREO_ONLY)
    mark("The siren has passed. Only the music again.")
    print(out)
    check("the source is the stereo alone again (pullctl source none --mix)", field(out, "source_rc") == "0",
          f"source_rc={field(out, 'source_rc')}")
    calm = s.wait_for(lambda x: x["state"] == "LISTENING" and x.get("ref") == "OK" and x.get("source") == "MIXED",
                      switched, 60)
    print("stream:", show(calm))
    check("the stream: LISTENING again with the stereo (source MIXED, ref OK)", calm is not None,
          calm["state"] if calm else "not seen")
    time.sleep(4)

    print("\n== 4. the stereo crashes: kill -9 tunes")
    count = "n=$(sudo -n pidin -p tunes -F '%a' | grep -v pid | wc -l | tr -d ' '); echo tunes_procs=$n; $P status"
    mark("The stereo crashes (kill -9).")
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
    with s.lock:
        after = [x for x in s.states if x["seq"] > (calm["seq"] if calm else seq0)]
    print(f"stream seq when tunes was seen gone: {dead_seq}; since step 3 the stream showed "
          f"ref={sorted({x.get('ref') for x in after})} states={sorted({x['state'] for x in after})} (reported)")
    if gone:
        order.append(f"tunes dead seq={dead_seq}")
    time.sleep(3)

    print(f"\n== 5. the same siren under music again ({CLIP}, REPLAY), the stereo gone")
    seq1 = s.last_seq()
    mark("The same siren again. The stereo is gone.")
    out = guest(REPLAY + "; sudo -n pidin -p tunes -F '%a' | grep -v pid | wc -l | tr -d ' ' | sed 's/^/tunes_procs=/'")
    ended = s.last_seq()
    print(out)
    ok_dev = raised(out) >= 1
    check("/dev/pullover: SIREN again while the clip played (pullctl's event lines)", ok_dev,
          f"siren_events={raised(out)} (reported: state after the clip's last block={field(out, 'final')}, "
          f"replay_rc={field(out, 'replay_rc')})")
    check("the stereo is still gone", field(out, "tunes_procs") == "0", f"tunes_procs={field(out, 'tunes_procs')}")
    siren2 = s.wait_for(lambda x: x["state"] == "SIREN", seq1, 20)
    print("stream:", show(siren2))
    ok_stream = check("the stream: SIREN again", siren2 is not None)
    if siren2:
        check("that SIREN ran on the raw microphone (ref LOST, no stereo pid)",
              siren2.get("ref") == "LOST" and not siren2.get("procs", {}).get("tunes"),
              f"ref={siren2.get('ref')} procs.tunes={siren2.get('procs', {}).get('tunes')}")
    if ok_dev and ok_stream:
        order.append(f"alert 2 seq={siren2['seq']}")
    if s.wait_for(lambda x: x["state"] in ("LISTENING", "NO_SOUND"), ended, 60):
        mark("The warning clears.")
    time.sleep(3)  # the bridge sends a state at least once a second, so a warning that returns shows
    with s.lock:
        ok, note = cleared(s.states, ended)
    check("the stream: the second warning clears and stays clear", siren2 is not None and ok, note)

    print("\n== 6. doctor")
    out = guest("sudo -n $P source none > /dev/null; $P doctor; echo doctor_rc=$?")
    print(out)
    check("pullctl doctor passes with the stereo gone", field(out, "doctor_rc") == "0")

    save(s)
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
