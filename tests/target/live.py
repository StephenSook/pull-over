#!/usr/bin/env python3
"""Live sound: the Mac's own microphone, through the Rust gate, into QNX, labelled LIVE.

  python3 -I tests/target/live.py --tag T [--music SONG | --music none] [--siren-plays N]
                                  [--listen-seconds S]

One run on the running po guest, as its boot image started it (the alert stack and the
Rust gate under our SLM instance /dev/slm-po). Writes evidence/live/live-<T>.log and
evidence/live/live-<T>-stream.jsonl. Nothing here is recorded into the microphone in
software: the sound goes from the Mac's speaker, through the air, into the Mac's
microphone.

The cabin, on the Mac:
  - speaker: the CoreAudio device "MacBook Pro Speakers", by name (the Mac's default output
    can be a headset). Its mute flag is read, cleared for the run and put back after.
  - microphone: "MacBook Pro Microphone", by name, captured by host/mic16k.swift (AVAudioEngine).
  - the stereo: host/sink.py --play --device <speaker> plays what the guest's tunes plays.
  - the siren: a recorded siren clip (held-out sireNNet police recording, CC BY 4.0), played
    from the same speaker with ffmpeg.
  - host/framed_send.py --mic <microphone> --serve 7071 sends the microphone to the gate as
    frames whose source byte is 1 (LIVE). It writes a local copy (gitignored .private/live/).

In the guest:
  - tunes: with --music SONG our SLM instance stops its own (slmctl stop po-tunes, so it does
    not bring a second one back beside this run's) and tunes is started by hand with
    PO_SINK=10.0.2.2:7073 playing /tmp/po/tunes/SONG. With --music none it is left as it runs
    (it plays into the reference ring only, so the cabin hears no music).
  - pogate, started by SLM, dials 10.0.2.2:7071, checks each frame and forwards the PCM to
    127.0.0.1:7072.
  - `pullctl source gate --live`: mic reads the gate. The word LIVE on the stream comes from
    this flag; the gate checks that each frame's source byte is 1 or 2 but does not pass it on.

In order:
  1. pullctl doctor (exit 0 wanted): the stack is up under our SLM instance.
  2. the cabin speaker, the stereo (if any), the microphone sender, then the gate source.
  3. listen for S seconds with no siren played: every SIREN raised is a false alarm.
  4. the siren clip played N times from the speaker (N = 0 for a no-siren run): a SIREN with
     source LIVE must be raised while it plays or within 2 s after.
  5. the microphone sender stops: the stream must show NO_SOUND (the warning for no input).
  6. put back: pullctl source none, SLM's own tunes (when this run stopped it), the speaker's
     mute flag.

Also checked: the stream kept coming, every siren play ran, this run's own sender was the
connected one and sent frames, and (with a stereo) the speaker's player exited 0. An error
or a SIGTERM is recorded as a failed check, and the put-back still runs, speaker first.

Counts only: our own processes' block counters (pullctl status) and the state stream's
objects in order. Ages are redacted, and the saved stream keeps no arrival times (QNX
licence 4.6(i)). Exit 0 only when every check passes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
sys.path.insert(0, str(ROOT / "host"))
import macaudio  # noqa: E402
import run as harness  # noqa: E402

HOST, PORT = "127.0.0.1", 8090
SPEAKER = "MacBook Pro Speakers"
MIC = "MacBook Pro Microphone"
SENDER_PORT = 7071
SINK_PORT = 7073
SIREN = harness.DATA / "mixes" / "heldout" / "siren_alone__sound_668.wav"
PRIV = ROOT / ".private" / "live"
OUT = ROOT / "evidence" / "live"
P = "/proc/boot/pullctl"
SLM = "sudo -n slmctl -n /dev/slm-po"
KEEP = ("seq", "boot_id", "state", "pattern", "ref", "ai", "source", "procs")
# The programs the alert stack runs (config/slm/pullover.xml), each logged with its path and SHA-256.
STACK = ("listener", "classifier", "mic", "pullover", "bridge", "pogate", "tunes")
SOUND_DBFS = -50  # a second of the sink's recording counts as sound when its level is above this

LINES: list[str] = []
BAD = 0


def say(text: str = "") -> None:
    text = harness.redact(text)
    LINES.append(text)
    print(text, flush=True)


def check(name: str, ok: bool, note: str = "") -> bool:
    global BAD
    say(f"{'PASS' if ok else 'FAIL'} {name}{': ' + note if note else ''}")
    BAD += 0 if ok else 1
    return ok


def guest(cmd: str, timeout: int = 90) -> tuple[int, str]:
    p = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "guest.py"), "run", "--timeout", str(timeout), cmd],
                       cwd=ROOT, capture_output=True, text=True, timeout=timeout + 60)
    return p.returncode, (p.stdout + p.stderr).strip()


TUNES_PROCS = ("echo tunes_procs=$(sudo -n pidin -p tunes -F '%a' | "
               "awk '$1 ~ /^[0-9]+$/ {p[$1] = 1} END {n = 0; for (i in p) n++; print n}')")


def stop_slm_stereo() -> tuple[bool, str]:
    """Stops SLM's own stereo. True only when SLM took the command and lists po-tunes no more, and
    no tunes process is left: otherwise SLM could start its own again beside this run's."""
    rc, out = guest(f'{SLM} "stop po-tunes"; echo stop_rc=$?; sleep 1; '
                    f'echo slm_lists=$({SLM} "active -v" | grep -c po-tunes); '
                    f"sudo -n slay -f -Q tunes > /dev/null 2>&1; sleep 1; {TUNES_PROCS}")
    return rc == 0 and all(re.search(rf"^{want}$", out, re.M) for want in
                           ("stop_rc=0", "slm_lists=0", "tunes_procs=0")), out


def qemu_pid() -> int:
    """The po guest's QEMU pid (qemu.pid in the guest's folder)."""
    return int((harness.guest_dir() / "qemu.pid").read_text().strip())


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sound_seconds(path: Path) -> list[bool]:
    """For each whole second of a 16-bit mono WAV the sink wrote, whether its level is above
    SOUND_DBFS; [] if there is none."""
    import math
    import struct
    import wave

    try:
        with wave.open(str(path), "rb") as w:
            rate, n = w.getframerate(), w.getnframes()
            x = struct.unpack(f"<{n}h", w.readframes(n))
    except (OSError, EOFError, wave.Error, struct.error):
        return []
    out = []
    for s in range(n // rate):
        part = x[s * rate:(s + 1) * rate]
        out.append(math.sqrt(sum(v * v for v in part) / len(part)) / 32768 > 10 ** (SOUND_DBFS / 20))
    return out


def song_played(seconds: list[bool], listen_seconds: int, start_within: int = 10,
                lasted: int = 0) -> tuple[bool, str]:
    """The sink's recording holds what the stereo sent from its connection to its stop: the
    song must start within `start_within` s and then sound in every second to the end, for at
    least `listen_seconds` s, and the recording must last at least `lasted` s (the time the
    run needed the song, from the stereo's start to the last siren play: a stereo that stopped
    sending early leaves a shorter recording)."""
    first = seconds.index(True) if True in seconds else -1
    gaps = sum(1 for v in seconds[first:] if not v) if first >= 0 else 0
    heard = sum(seconds)
    ok = 0 <= first <= start_within and gaps == 0 and heard >= listen_seconds and len(seconds) >= lasted
    return ok, (f"sound in {heard} of {len(seconds)} s (needed {lasted} s), first at {first} s, "
                f"silent seconds after it {gaps}")


def counters(text: str) -> tuple[int, int, int] | None:
    m = re.search(r"\bblocks=(\d+) late=(\d+) dropped=(\d+)", text)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


class Stream(threading.Thread):
    """The dash's state stream (GET /state through the QEMU forward), every object in order."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.states: list[dict] = []
        self.error = ""
        self.lock = threading.Lock()

    def run(self) -> None:
        try:
            s = socket.create_connection((HOST, PORT), timeout=10)
            s.sendall(f"GET /state HTTP/1.1\r\nHost: {HOST}\r\nAccept: text/event-stream\r\n\r\n".encode())
            f = s.makefile("rb")
            if not f.readline().decode().startswith("HTTP/1.1 200"):
                self.error = "no 200 from /state"
                return
            while f.readline() not in (b"\r\n", b""):
                pass
            s.settimeout(None)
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
        except (OSError, ValueError) as e:
            self.error = f"{type(e).__name__}: {e}"

    def last_seq(self) -> int:
        with self.lock:
            return self.states[-1]["seq"] if self.states else -1

    def between(self, a: int, b: int | None = None) -> list[dict]:
        with self.lock:
            return [s for s in self.states if s["seq"] > a and (b is None or s["seq"] <= b)]

    def wait_for(self, pred, after: int, timeout: float) -> dict | None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for st in self.between(after):
                if pred(st):
                    return st
            time.sleep(0.2)
        return None


def raises(states: list[dict], before: dict | None) -> list[dict]:
    """State objects where SIREN starts (the previous object was not SIREN)."""
    out, prev = [], (before or {}).get("state")
    for st in states:
        if st["state"] == "SIREN" and prev != "SIREN":
            out.append(st)
        prev = st["state"]
    return out


def play_siren(index: int, times: int) -> int:
    rc = 0
    for _ in range(times):
        rc |= subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-re", "-i", str(SIREN),
                              "-f", "audiotoolbox", "-audio_device_index", str(index), "-"]).returncode
    return rc


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--music", default="late-drive_take1.wav", help="a song in the guest's /tmp/po/tunes, or none")
    ap.add_argument("--siren-plays", type=int, default=3)
    ap.add_argument("--listen-seconds", type=int, default=30)
    ap.add_argument("--trial", action="store_true", help="write the log to .private/live/ (not evidence)")
    ap.add_argument("--outdir", help="a folder under evidence/ for the log (default evidence/live)")
    a = ap.parse_args(argv)
    if a.outdir and not re.fullmatch(r"evidence(/[a-z0-9.-]+)+", a.outdir):
        ap.error("--outdir must be a folder under evidence/")
    if not re.fullmatch(r"[a-z0-9-]+", a.tag) or (a.music != "none" and not re.fullmatch(r"[A-Za-z0-9_.-]+\.wav", a.music)):
        ap.error("bad --tag or --music")
    PRIV.mkdir(parents=True, exist_ok=True)
    out_dir = PRIV if a.trial else (ROOT / a.outdir if a.outdir else OUT)
    out_dir.mkdir(parents=True, exist_ok=True)
    log = out_dir / f"live-{a.tag}.log"
    jsonl = out_dir / f"live-{a.tag}-stream.jsonl"
    music = a.music != "none"

    say(f"# test: tests/target/live.py on the host (Mac)  tag: {a.tag}")
    say(f"# started: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    say(f"# commit: {harness.git('rev-parse', '--short', 'HEAD')} (code under test {harness.code_state()})")
    for line in harness.qemu_header().splitlines():
        say(line)
    say(f"# run: python3 -I tests/target/live.py {' '.join(argv)}")
    rc_line = len(LINES)
    load = subprocess.run(["sysctl", "-n", "vm.loadavg"], capture_output=True, text=True).stdout.strip()
    say(f"# Mac load average at start (other work shares this Mac): {load}")
    say("# input: LIVE, the Mac's own microphone through the air; no sound is mixed in software")
    say(f"# microphone: {MIC!r} (by name, captured by host/mic16k.swift); speaker: {SPEAKER!r} (CoreAudio, by name)")
    say(f"# siren clip: {SIREN.name} (held-out sireNNet police recording, CC BY 4.0) sha256 {sha(SIREN)}; "
        f"played {a.siren_plays} times from the speaker")
    say(f"# stereo: {('/tmp/po/tunes/' + a.music + ' through host/sink.py to the speaker') if music else 'none in the cabin'}")
    for f in ("host/framed_send.py", "host/mic16k.swift", "host/sink.py", "host/macaudio.py"):
        say(f"# {f} sha256 {sha(ROOT / f)}")
    say()

    spk = macaudio.coreaudio_device(SPEAKER)
    macaudio.output_index(SPEAKER)  # refuses a missing speaker before anything starts
    macaudio.input_spec(MIC)  # refuses a missing microphone before anything starts
    was_muted = macaudio.output_mute(spk)
    say(f"speaker before the run: mute={int(was_muted)} volume_scalar={macaudio.output_volume(spk):.3f}")
    # The local microphone copy is room audio: owner-only folder, a new owner-only file per run.
    PRIV.chmod(0o700)
    tee = PRIV / f"mic-{a.tag}.wav"
    if tee.exists() or tee.is_symlink():
        tee.unlink()
    # A SIGTERM still runs the put-back below.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))

    stream = Stream()
    stream.start()
    procs: dict[str, subprocess.Popen] = {}
    restarted_tunes = False
    song_from = song_until = None  # monotonic times: the stereo connected, the last siren play ended
    completed = False
    try:
        say("\n== 1. the stack, as the boot image's SLM started it")
        rc, out = guest(f"{P} doctor")
        say(out)
        check("pullctl doctor exits 0 (the alert stack is up under our SLM instance)", rc == 0, f"rc={rc}")
        # Which binaries the stack runs: the boot image's (/proc/boot) or a pushed build (/tmp/po/bin),
        # for every program it starts, and the song the stereo will play.
        files = " ".join(f"/proc/boot/{n} /tmp/po/bin/{n}" for n in STACK)
        rc, out = guest("sudo -n pidin -p listener arguments; sudo -n pidin -p classifier arguments; "
                        f"for n in {' '.join(STACK)}; do for p in $(sudo -n pidin -p $n -f a 2>/dev/null | tail -n +2); "
                        "do echo \"running $n $(sudo -n cat /proc/$p/exefile 2>/dev/null | tr -d '\\000')\"; done; done; "
                        "python3 -c 'import hashlib,sys,os;[print(f, hashlib.sha256(open(f,\"rb\").read()).hexdigest()) "
                        f"for f in sys.argv[1:] if os.path.exists(f)]' {files}" + (f" /tmp/po/tunes/{a.music}" if music else ""))
        say(out)
        rc, out = guest(f"{P} status")
        say(out)
        c0 = counters(out)
        time.sleep(2)
        check("the state stream answers (GET /state on the bridge)", not stream.error and stream.last_seq() >= 0,
              stream.error or f"{len(stream.states)} objects")

        say("\n== 2. the cabin: speaker, stereo, microphone, then the gate source")
        macaudio.output_mute(spk, False)
        say(f"speaker unmuted for the run: mute={int(macaudio.output_mute(spk))}")
        if music:
            procs["sink"] = subprocess.Popen([sys.executable, "-I", str(ROOT / "host" / "sink.py"), "--wav",
                                              str(PRIV / f"sink-{a.tag}.wav"), "--play", "--device", SPEAKER,
                                              "--port", str(SINK_PORT),
                                              "--seconds", str(a.listen_seconds + 12 * a.siren_plays + 60)],
                                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            restarted_tunes = True  # set before the guest call: it stops tunes first
            stopped, out = stop_slm_stereo()
            say(out)
            if not check("SLM's own tunes is stopped (slmctl exit 0, not listed, no process left)", stopped):
                raise RuntimeError("SLM could start a second stereo beside this run's")
            rc, out = guest(f"nohup sudo -n env PO_SINK=10.0.2.2:{SINK_PORT} /proc/boot/tunes /tmp/po/tunes/{a.music} "
                            "> /tmp/po/log/tunes-live.log 2>&1 & sleep 4; cat /tmp/po/log/tunes-live.log; "
                            "echo tunes_pid=$(sudo -n pidin -p tunes -F '%a' | grep -v pid | head -1 | tr -d ' '); "
                            + TUNES_PROCS)
            say(out)
            check("one tunes runs, this run's", re.search(r"^tunes_procs=1$", out, re.M) is not None)
            song_from = time.monotonic()  # the sink connected before this (the command waits 4 s after the start)
            check("tunes plays the song to the Mac speaker (sink connected)", "sink 10.0.2.2" in out and "connected" in out)
            check("tunes loaded the song (songs=1)", re.search(r"^tunes pid=\d+ .*\bsongs=1 ", out, re.M) is not None)
        # Every Pull Over guest's gate dials the same host port: accept only this guest's QEMU.
        procs["sender"] = subprocess.Popen([sys.executable, "-I", str(ROOT / "host" / "framed_send.py"), "--mic", MIC,
                                            "--serve", str(SENDER_PORT), "--peer-pid", str(qemu_pid()),
                                            "--tee", str(tee)],
                                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        time.sleep(4)
        rc, out = guest(f"sudo -n {P} source gate --live")
        say(out)
        check("pullctl source gate --live is accepted (rc=0)", rc == 0 and " rc=0 " in out, f"rc={rc}")
        start = stream.last_seq()
        live = stream.wait_for(lambda s: s["source"] == "LIVE" and s["state"] in ("LISTENING", "SIREN"), start, 30)
        check("the stream shows source LIVE and a live judgment", live is not None,
              f"seq={live['seq']} state={live['state']}" if live else "none within 30 s")

        say(f"\n== 3. listen {a.listen_seconds} s, no siren played")
        q0 = stream.last_seq()
        prev = stream.between(q0 - 1, q0)
        time.sleep(a.listen_seconds)
        q1 = stream.last_seq()
        quiet = stream.between(q0, q1)
        fa = raises(quiet, prev[-1] if prev else None)
        gaps = sum(1 for s in quiet if s["state"] == "NO_SOUND")
        say(f"stream objects {q0 + 1}..{q1}: {len(quiet)}; sources {sorted({s['source'] for s in quiet})}; "
            f"states {sorted({s['state'] for s in quiet})}; refs {sorted({s['ref'] for s in quiet})}; "
            f"NO_SOUND objects while the microphone ran (input gaps) {gaps}")
        # The bridge sends a state object about once a second while nothing changes.
        check("the stream kept coming while listening (at least one object every 2 s)",
              len(quiet) >= a.listen_seconds // 2 and not stream.error, f"{len(quiet)} objects")
        check("no SIREN raised while no siren was played (false alarms)", not fa,
              f"{len(fa)} raised" + (f" at seq {[s['seq'] for s in fa]}" if fa else ""))

        if a.siren_plays:
            say(f"\n== 4. the siren clip from the speaker, {a.siren_plays} times")
            s0 = stream.last_seq()
            before = stream.between(s0 - 1, s0)
            prc = play_siren(macaudio.output_index(SPEAKER), a.siren_plays)
            time.sleep(2)
            s1 = stream.last_seq()
            during = stream.between(s0, s1)
            hit = [s for s in raises(during, before[-1] if before else None) if s["source"] == "LIVE"]
            sirens = [s for s in during if s["state"] == "SIREN"]
            say(f"siren played (ffmpeg rc={prc}) between stream seq {s0} and {s1}; "
                f"SIREN objects {len(sirens)}; raises {len(hit)}")
            check("every siren play ran (ffmpeg rc=0)", prc == 0, f"rc={prc}")
            check("SIREN raised with source LIVE while the siren played", bool(hit),
                  f"first at seq {hit[0]['seq']}" if hit else "none")
        else:
            say("\n== 4. no siren in this run")

        say("\n== 5. the microphone sender stops")
        song_until = time.monotonic()
        n0 = stream.last_seq()
        before_stop = stream.between(n0 - 1, n0)
        check("the input was live just before the stop (source LIVE, not NO_SOUND)",
              bool(before_stop) and before_stop[-1]["source"] == "LIVE" and before_stop[-1]["state"] != "NO_SOUND",
              f"seq={before_stop[-1]['seq']} state={before_stop[-1]['state']}" if before_stop else "no object")
        procs["sender"].terminate()
        procs["sender"].wait(timeout=15)
        nos = stream.wait_for(lambda s: s["state"] == "NO_SOUND", n0, 15)
        time.sleep(6)
        after = stream.between(nos["seq"] - 1) if nos else []
        held = bool(after) and all(s["state"] == "NO_SOUND" for s in after) and not stream.error
        check("the stream shows NO_SOUND when the live input stops, and stays there", nos is not None and held,
              (f"first seq={nos['seq']}; {len(after)} objects after it, states "
               f"{sorted({s['state'] for s in after})}" if nos else "none within 15 s") +
              (f"; stream error {stream.error}" if stream.error else ""))
        rc, out = guest(f"{P} status")
        say(out)
        c1 = counters(out)
        if c0 and c1:
            say(f"our counters over the run (listener): blocks={c1[0] - c0[0]} late={c1[1] - c0[1]} "
                f"dropped={c1[2] - c0[2]}")
        check("blocks advanced on the live input (counters read before and after)", bool(c0 and c1 and c1[0] > c0[0]))
        completed = True
    except BaseException as e:  # noqa: BLE001 - recorded as a failure; the put-back below still runs
        check("the run completed", False, f"{type(e).__name__}: {e}")
    finally:
        say("\n== 6. put back")
        # The speaker first: nothing below may leave it unmuted.
        try:
            macaudio.output_mute(spk, was_muted)
            say(f"speaker mute put back: mute={int(macaudio.output_mute(spk))}")
        except OSError as e:
            check("speaker mute put back", False, str(e))
        texts = {}
        for name, p in procs.items():
            if p.poll() is None:
                p.terminate()
            try:
                p.wait(timeout=15)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            texts[name] = (p.stdout.read() if p.stdout else "").strip().splitlines()
            refused = sum(1 for line in texts[name] if "refused a connection" in line)
            for line in texts[name]:
                if line.startswith(("framed_send: LIVE", "framed_send: connection", "framed_send: gate",
                                    "framed_send: sent", "framed_send: the microphone", "sink:", "mic16k:")):
                    say(f"host: {line}")
            if refused:
                say(f"host: framed_send closed {refused} connections from other guests' gates (same host port)")
        sent = " ".join(texts.get("sender", []))
        m = re.search(r"framed_send: sent (\d+) LIVE frames", sent)
        check("this run's sender was the one connected (accepted the guest's QEMU) and sent frames",
              f"connection from pid {qemu_pid()} accepted" in sent and bool(m) and int(m.group(1)) > 0,
              f"frames={m.group(1) if m else 'none'}")
        if music:
            check("the stereo reached the speaker (sink player exit status 0)",
                  "sink: player exit status 0" in " ".join(texts.get("sink", [])))
            lasted = int((song_until or time.monotonic()) - song_from) if song_from is not None else 0
            ok, note = song_played(sound_seconds(PRIV / f"sink-{a.tag}.wav"), a.listen_seconds, lasted=lasted)
            check(f"the sink received the song (above {SOUND_DBFS} dBFS from its first 10 s to the stereo's stop, "
                  f"no silent second, at least the listening time, recorded to the end of the siren plays)",
                  ok and song_from is not None, note)
        for cmd, what in ((f"sudo -n {P} source none", "source none"),):
            try:
                rc, out = guest(cmd)
                say(out)
                check(f"put back: {what} (rc=0)", rc == 0, f"rc={rc}")
            except (OSError, subprocess.SubprocessError) as e:
                check(f"put back: {what}", False, f"{type(e).__name__}")
        if restarted_tunes:
            try:
                rc, out = guest(f"sudo -n slay -f -Q tunes > /dev/null 2>&1; sleep 1; {SLM} \"start po-tunes\"; "
                                f'sleep 3; {SLM} "active -v" | grep po-tunes')
                last = out.splitlines()[-1] if out else ""
                check("put back: SLM's own tunes (po-tunes ACTIVE)", re.search(r"po-tunes\s+\S+\s+ACTIVE", last) is not None, last)
            except (OSError, subprocess.SubprocessError) as e:
                check("put back: tunes", False, f"{type(e).__name__}")
        with stream.lock:
            rows = list(stream.states)
        with jsonl.open("w") as f:
            for st in rows:
                f.write(json.dumps({k: st[k] for k in KEEP if k in st}) + "\n")
        say(f"saved {len(rows)} state objects (order only, no times) to {jsonl.relative_to(ROOT)}")
        ok = BAD == 0 and completed
        say(f"\nVERDICT {'PASS' if ok else 'FAIL'} ({BAD} failed checks)")
        LINES.insert(rc_line, f"# rc: {0 if ok else 1}")
        log.write_text("\n".join(LINES) + "\n")
        print(f"log: {log.relative_to(ROOT)}")
    return 0 if BAD == 0 and completed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
