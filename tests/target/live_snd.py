#!/usr/bin/env python3
"""Live sound through QNX's own sound stack: the Mac's microphone, through io-snd, labelled LIVE.

  python3 -I tests/target/live_snd.py --tag T --kind siren|quiet|music [--trial]
        [--allow-audio-pid PID --allow-audio-app NAME --allow-reason TEXT]

One run on the sound guest (.private/guest.env), as its boot image started it: an image built
with tools/build_ifs_po.py --sound, booted with QEMU's virtio sound card on QEMU's D-Bus
audio backend (docs/lanes/po-snd.md). Writes evidence/io-snd-live/live-<T>.log and
live-<T>-stream.jsonl (with --trial: .private/snd/). The protocol is
docs/PREREG-AMENDMENT-2026-12-11-snd.md.

The cabin, on the Mac (devices by name, never "default"):
  - host/qemu_dbus_audio.py --mic "MacBook Pro Microphone" --speaker "MacBook Pro Speakers":
    the microphone is the sound card's input and the card's output plays from the speaker.
  - the siren: the recorded siren clip (held-out sireNNet police recording, CC BY 4.0) from
    the same speaker with ffmpeg, as tests/target/live.py plays it.
  - Nothing is mixed in software: the siren and the song reach the microphone through the air.

In the guest:
  - io-snd, started by our SLM instance (po-io-snd), runs the virtio card.
  - `pullctl source snd --live`: mic captures hw:0,1 through libasound (src/qnx/snd.cpp).
    The stream says LIVE; pullctl and mic's log say LIVE (io-snd).
  - kind music: SLM's stereo is stopped (slmctl stop po-tunes) and tunes is started by hand
    with PO_SND=plughw:0,0, so the song plays through io-snd to the card, the Mac side and
    the speaker. Afterwards that tunes is stopped and SLM's is started again.

In order:
  1. pullctl doctor (exit 0 wanted), and SLM lists po-io-snd ACTIVE.
  2. the Mac audio lock (~/dev/_locks/mac-audio), the speaker unmuted, the Mac side, the
     stereo (music), then the io-snd source.
  3. kind siren: listen 20 s with no siren (every SIREN is a false alarm), then the siren clip
     3 times from the speaker: a SIREN with source LIVE must be raised while it plays or
     within 2 s. kinds quiet and music: listen 40 s with no siren: every SIREN is a false
     alarm (music: the song plays through io-snd for the whole window).
  4. io-snd is killed (slay io-snd) while the microphone still runs: the capture device goes
     away, mic has nothing to read and the stream must show NO_SOUND; then SLM restarts io-snd
     (po-io-snd, repair restart) and the stream must come back with source LIVE.
  5. put back: pullctl source none (before the Mac side stops), the Mac side, SLM's stereo,
     the speaker muted, the lock released.

Why step 4 kills io-snd and does not stop the Mac side: with no D-Bus listener answering, QEMU
v11.1.4 audio/dbusaudio.c dbus_read returns the requested size without filling the buffer, so
the guest goes on recording old audio from QEMU's input buffer (a trial run showed SIREN raised
again and again after the Mac side stopped). The Mac side therefore stops only after mic has
stopped capturing.

Safety and validity rules of the harness itself:
  - Another app playing audio (macOS "Playing audio" assertions, pmset -g assertions) stops the
    run before anything is written, and is checked every 2 s while the speaker is unmuted.
    The check fails closed: a pmset failure, an unreadable answer, a "Playing audio" row it
    cannot parse or a watcher that died counts as audio playing. It samples (at the start and
    every 2 s), so it reports what those samples saw. --allow-audio-pid PID with
    --allow-audio-app NAME (and --allow-reason) lets exactly one assertion through: that pid
    under that app name. Before anything runs, the pid must be running that app (ps), whether
    or not it plays audio then; otherwise the run does not start. Another app under that pid,
    the same app under a new pid, or any other app still stops the run. The override and its
    reason go in the log.
  - A log or stream file that already exists for the tag stops the run before anything runs
    (evidence is written once, as new files). The private recordings of an earlier run with
    the same tag are removed only after the audio check and the lock have passed.
  - If the Mac audio lock cannot be taken, the run stops and changes nothing: the speaker and
    mic's source are put back only by the run that changed them.
  - While listening, the stream must have no gap longer than 3 s (pass or fail only).
  - kind music: the tunes started for this run (a pid no earlier log line had) must log
    "snd plughw:0,0 open", still run at the end of the window, and the card's output must
    have grown during the window (the Mac side's out_bytes).
  - After io-snd is killed and SLM restarts it, the input must stay back (no NO_SOUND) for
    10 s, with new stream objects across the whole 10 s (no gap over 3 s), and SLM must list
    po-io-snd ACTIVE.
  - The Mac side must still run when the run stops it, and exit 0 (it exits 1 by itself when
    QEMU drops its listener).

Counts only: our own processes' block counters and the state stream's objects in order. Ages
are redacted and the saved stream keeps no arrival times (QNX licence 4.6(i)). Exit 0 only
when every check passes.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
sys.path.insert(0, str(ROOT / "host"))
import live  # noqa: E402  (Stream, raises, play_siren, counters, the siren clip)
import macaudio  # noqa: E402
import run as harness  # noqa: E402
import snd_check  # noqa: E402  (guest(), guest_dir(), sha(), the Mac side, the lock)

live.PORT = 8095  # the sound guest's dash stream (its QEMU forward of the guest's 8080)
SPEAKER, MIC = snd_check.SPEAKER, snd_check.MIC
SONG = "late-drive_take1.wav"
OUT = ROOT / "evidence" / "io-snd-live"
PRIV = ROOT / ".private" / "snd"
P = "/proc/boot/pullctl"
SLM = 'sudo -n slmctl -n /dev/slm-po'
QUIET_S, LEAD_S, PLAYS = 40, 20, 3
HOLD_S, MAX_GAP_S = 10, 3.0
LINES: list[str] = []
BAD = 0


# One "Playing audio" row: `pid 694(Google Chrome): [0x...] ... named: "Playing audio"`. The app
# name is everything up to the last "): [" (an app name may hold parentheses).
ROW = re.compile(r"^\s*pid (\d+)\((.*)\): \[")
UNREADABLE = "pmset gave no readable answer"


def playing_now() -> set[tuple[int, str]] | None:
    """Every (pid, app) holding a macOS "Playing audio" assertion now (pmset -g assertions: an
    app that plays media holds one), or None when pmset fails, its answer is not the one we know
    how to read, or a "Playing audio" row does not parse. The speaker is unmuted only for a run,
    so anything playing then would be heard in the room and by the microphone."""
    try:
        p = subprocess.run(["pmset", "-g", "assertions"], capture_output=True, text=True, check=False, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if p.returncode != 0 or "Assertion status system-wide:" not in p.stdout:
        return None
    out = set()
    for line in p.stdout.splitlines():
        if '"Playing audio"' not in line:
            continue
        m = ROW.match(line)
        if not m:
            return None  # a row we cannot read could be anything: fail closed
        out.add((int(m.group(1)), m.group(2)))
    return out


def app_of(pid: int) -> str | None:
    """The app a pid runs now (the last part of ps's command path), or None."""
    try:
        p = subprocess.run(["ps", "-p", str(pid), "-o", "comm="], capture_output=True, text=True, check=False, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    name = p.stdout.strip()
    return os.path.basename(name) if p.returncode == 0 and name else None


class Allow:
    """--allow-audio-pid with --allow-audio-app: that pid under that app name, nothing else."""

    def __init__(self, pid: int | None, reason: str | None, app: str | None = None) -> None:
        self.pid, self.reason, self.name = pid, reason, app

    def bind(self) -> str:
        """At the start, before anything runs: the pid must run the named app now (playing or
        not). '' when it does, else why not (the run then does not start)."""
        if self.pid is None:
            return ""
        if not self.name:
            return "no app name given"
        now = app_of(self.pid)
        return "" if now == self.name else f"pid {self.pid} runs {now or 'nothing'}, not {self.name}"

    def foreign(self, now: set[tuple[int, str]] | None) -> set[str]:
        """What stops the run: every other holder, by name and pid (fails closed on None)."""
        if now is None:
            return {UNREADABLE}
        return {f"{name} (pid {pid})" for pid, name in now
                if not (self.pid is not None and pid == self.pid and name == self.name)}


class AudioWatch(threading.Thread):
    """The audio check every 2 s while the speaker is unmuted. A watcher that dies counts as
    audio playing (`error`)."""

    def __init__(self, allow: Allow) -> None:
        super().__init__(daemon=True)
        self.allow = allow
        self.seen: set[str] = set()
        self.polls = 0
        self.error = ""
        self.halt = threading.Event()

    def run(self) -> None:
        try:
            while not self.halt.is_set():
                self.seen |= self.allow.foreign(playing_now())
                self.polls += 1
                self.halt.wait(2)
        except BaseException as e:  # noqa: BLE001 - reported by the final check
            self.error = f"{type(e).__name__}: {e}"


class GapWatch(threading.Thread):
    """The longest time with no new stream object, sampled every 0.25 s (only its pass or fail
    against MAX_GAP_S is written)."""

    def __init__(self, stream: live.Stream) -> None:
        super().__init__(daemon=True)
        self.stream, self.longest, self.halt = stream, 0.0, threading.Event()

    def run(self) -> None:
        last, since = self.stream.last_seq(), time.monotonic()
        while not self.halt.wait(0.25):
            seq, now = self.stream.last_seq(), time.monotonic()
            if seq != last:
                last, since = seq, now
            self.longest = max(self.longest, now - since)


def tunes_pids() -> set[str]:
    rc, out = snd_check.guest("sudo -n slog2info 2>/dev/null | grep -oE 'tunes\\.[0-9]+' | sort -u")
    return set(re.findall(r"tunes\.(\d+)", out))


def out_bytes(peer: snd_check.Peer) -> int:
    found = re.findall(r"\bout_bytes=(\d+)", " ".join(peer.lines))
    return int(found[-1]) if found else 0


def say(text: str = "") -> None:
    text = harness.redact(text).replace(str(ROOT) + "/", "").replace(str(snd_check.guest_dir()), "<guest>")
    LINES.append(text)
    print(text, flush=True)


def check(name: str, ok: bool, note: str = "") -> bool:
    global BAD
    say(f"{'PASS' if ok else 'FAIL'} {name}{': ' + note if note else ''}")
    BAD += 0 if ok else 1
    return ok


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--kind", required=True, choices=("siren", "quiet", "music"))
    ap.add_argument("--trial", action="store_true", help="write the log to .private/snd/ (not evidence)")
    ap.add_argument("--allow-audio-pid", type=int, help="the one pid whose 'Playing audio' assertion may stay "
                    "(an operator-muted tab); needs --allow-audio-app and --allow-reason")
    ap.add_argument("--allow-audio-app", help="the app that pid must run (ps), e.g. 'Google Chrome'")
    ap.add_argument("--allow-reason", help="why that pid is allowed, written in the log")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[a-z0-9-]+", a.tag):
        ap.error("bad --tag")
    given = (a.allow_audio_pid is not None, a.allow_audio_app is not None, a.allow_reason is not None)
    if any(given) and not all(given) or (a.allow_reason is not None and not a.allow_reason.strip()):
        ap.error("--allow-audio-pid, --allow-audio-app and --allow-reason go together")
    PRIV.mkdir(parents=True, exist_ok=True)
    PRIV.chmod(0o700)
    out_dir = PRIV if a.trial else OUT
    out_dir.mkdir(parents=True, exist_ok=True)
    log = out_dir / f"live-{a.tag}.log"
    jsonl = out_dir / f"live-{a.tag}-stream.jsonl"
    out_wav = PRIV / f"live-{a.tag}-card-out.wav"  # what QNX played (private)
    fed_wav = PRIV / f"live-{a.tag}-mic-in.wav"  # the room audio QNX was handed (private)
    for f in (log, jsonl):
        if os.path.lexists(f):
            print(f"live_snd: not started: {f.relative_to(ROOT)} exists; evidence is never overwritten. Nothing was "
                  "written.")
            return 2
    allow = Allow(a.allow_audio_pid, a.allow_reason, a.allow_audio_app)
    why = allow.bind()
    if why:
        print(f"live_snd: not started: the override does not match ({why}). Nothing was written.")
        return 3

    say(f"# test: tests/target/live_snd.py on the host (Mac)  tag: {a.tag}  kind: {a.kind}")
    say(f"# started: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    say(f"# commit: {harness.git('rev-parse', '--short', 'HEAD')} (code under test {harness.code_state()})")
    for line in harness.qemu_header().splitlines():
        say(line)
    say(f"# run: python3 -I tests/target/live_snd.py {' '.join(argv)}")
    rc_line = len(LINES)
    load = subprocess.run(["sysctl", "-n", "vm.loadavg"], capture_output=True, text=True).stdout.strip()
    say(f"# Mac load average at start (other work shares this Mac): {load}")
    say("# input: LIVE, the Mac's own microphone through the air, into QNX through io-snd; nothing mixed in software")
    say(f"# microphone: {MIC!r}; speaker: {SPEAKER!r} (both by name)")
    say(f"# siren clip: {live.SIREN.name} sha256 {snd_check.sha(live.SIREN)}"
        f"{f'; played {PLAYS} times from the speaker after {LEAD_S} s' if a.kind == 'siren' else '; not played'}")
    say(f"# stereo: {('/media/tunes/' + SONG + ' by tunes with PO_SND=plughw:0,0 (io-snd) to the speaker') if a.kind == 'music' else 'none in the cabin (SLM stereo plays into its reference ring only)'}")
    for f in ("host/qemu_dbus_audio.py", "host/mic16k.swift", "host/macaudio.py", "src/qnx/snd.cpp", "src/mic/main.cpp",
              "src/tunes/main.cpp"):
        say(f"# {f} sha256 {snd_check.sha(ROOT / f)}")
    say()

    now = playing_now()
    busy = allow.foreign(now)
    if busy:
        print(f"live_snd: not started: another app is playing audio, or the check could not tell "
              f"({', '.join(sorted(busy))}); unmuting the speaker would play it in the room. Nothing was written; "
              "try again later.")
        return 3
    if allow.pid is not None:
        held = sorted(name for pid, name in now or set() if pid == allow.pid)
        say(f"# operator override: --allow-audio-pid {allow.pid} --allow-audio-app {allow.name!r} (ps: pid {allow.pid} "
            f"runs {allow.name} at the start; {'playing audio' if held else 'not playing audio'} at the start); "
            f"reason: {allow.reason}")
    spk = macaudio.coreaudio_device(SPEAKER)
    index = macaudio.output_index(SPEAKER)
    macaudio.input_spec(MIC)
    was_muted = macaudio.output_mute(spk)
    say(f"speaker before the run: mute={int(was_muted)} volume_scalar={macaudio.output_volume(spk):.3f}")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    stream = live.Stream()
    stream.start()
    peer = None
    watch = AudioWatch(allow)
    watching = False
    stopped_tunes = False
    completed = False
    locked = False
    unmuted = False
    source_set = False
    try:
        say("\n== 1. the stack, as the boot image's SLM started it")
        rc, out = snd_check.guest(f"{P} doctor")
        say(out)
        check("pullctl doctor exits 0 (the alert stack is up under our SLM instance)", rc == 0, f"rc={rc}")
        rc, out = snd_check.guest(f'{SLM} "active -v" | grep -E "po-(io-snd|mic|tunes)"')
        say(out)
        check("SLM runs io-snd (po-io-snd ACTIVE)", re.search(r"po-io-snd\s+\S+\s+ACTIVE", out) is not None)
        rc, out = snd_check.guest(f"{P} status")
        say(out)
        c0 = live.counters(out)
        time.sleep(2)
        check("the state stream answers (GET /state on the bridge)", not stream.error and stream.last_seq() >= 0,
              stream.error or f"{len(stream.states)} objects")

        say("\n== 2. the cabin: lock, speaker, the Mac side, the stereo, then the io-snd source")
        snd_check.take_lock(f"tests/target/live_snd.py {a.kind} {a.tag}")
        locked = True
        say("Mac audio lock taken")
        say("the sampled assertion check at the start reported no other app playing audio (pmset"
            f"{'; one pid allowed by the operator override above' if allow.pid is not None else ''})")
        for f in (out_wav, fed_wav):
            f.unlink(missing_ok=True)  # an earlier run's private copies; the Mac side writes new files only
        watch.start()
        watching = True
        unmuted = True  # set first: a failure inside the call must still be put back
        macaudio.output_mute(spk, False)
        say(f"speaker unmuted for the run: mute={int(macaudio.output_mute(spk))}")
        peer = snd_check.Peer(["--mic", MIC, "--speaker", SPEAKER, "--out-wav", str(out_wav),
                               "--in-copy", str(fed_wav)])
        check("the Mac side connected to QEMU's sound card", peer.ready.wait(30) and peer.proc.poll() is None)
        tunes_pid = None
        if a.kind == "music":
            before = tunes_pids()
            stopped_tunes = True  # set before the guest call: it stops SLM's stereo first
            rc, out = snd_check.guest(
                f'{SLM} "stop po-tunes"; sleep 1; nohup sudo -n env PO_SND=plughw:0,0 /proc/boot/tunes --stream '
                f"/media/tunes/{SONG} > /dev/null 2>&1 & sleep 4; "
                "sudo -n slog2info 2>/dev/null | sed -E 's/^[A-Z][a-z]{2} [0-9]+ [0-9:.]+ +//' "
                "| grep -E '^tunes\\.[0-9]+ ' | tail -40")
            new = sorted(set(re.findall(r"^tunes\.(\d+) ", out, re.M)) - before)
            mine = [line for line in out.splitlines() if new and line.startswith(f"tunes.{new[-1]} ")]
            for line in mine:
                say(re.sub(r"^tunes\.\d+ +\S+ +\d+ +", "tunes (this run): ", line))
            tunes_pid = new[-1] if len(new) == 1 else None
            check("one new tunes was started for this run", len(new) == 1, f"new pids {len(new)}")
            check("this run's tunes plays the song through io-snd (snd plughw:0,0 open)",
                  any("snd plughw:0,0 open" in line for line in mine))
        source_set = True  # set first: whatever the answer, the put-back sets source none
        rc, out = snd_check.guest(f"sudo -n {P} source snd --live")
        say(out)
        check('pullctl source snd --live is accepted (rc=0, label "LIVE (io-snd)")',
              rc == 0 and " rc=0 " in out and 'label="LIVE (io-snd)"' in out, f"rc={rc}")
        start = stream.last_seq()
        first = stream.wait_for(lambda s: s["source"] == "LIVE" and s["state"] in ("LISTENING", "SIREN"), start, 30)
        check("the stream shows source LIVE and a live judgment", first is not None,
              f"seq={first['seq']} state={first['state']}" if first else "none within 30 s")
        rc, out = snd_check.guest(f"{P} status")
        say(out)
        check("mic reads io-snd (pullctl status input=io-snd)", "input=io-snd" in out)

        window = LEAD_S if a.kind == "siren" else QUIET_S
        say(f"\n== 3. listen {window} s, no siren played" + (" (the song playing through io-snd)" if a.kind == "music" else ""))
        q0 = stream.last_seq()
        prev = stream.between(q0 - 1, q0)
        ob0 = out_bytes(peer)
        gapw = GapWatch(stream)
        gapw.start()
        time.sleep(window)
        gapw.halt.set()
        gapw.join(2)
        q1 = stream.last_seq()
        quiet = stream.between(q0, q1)
        fa = live.raises(quiet, prev[-1] if prev else None)
        gaps = sum(1 for s in quiet if s["state"] == "NO_SOUND")
        say(f"stream objects {q0 + 1}..{q1}: {len(quiet)}; sources {sorted({s['source'] for s in quiet})}; "
            f"states {sorted({s['state'] for s in quiet})}; refs {sorted({s['ref'] for s in quiet})}; "
            f"NO_SOUND objects while the microphone ran (input gaps) {gaps}")
        check("the stream kept coming while listening (at least one object every 2 s)",
              len(quiet) >= window // 2 and not stream.error, f"{len(quiet)} objects")
        check(f"no gap in the stream longer than {MAX_GAP_S:.0f} s while listening", gapw.longest <= MAX_GAP_S)
        if a.kind == "music":
            # As root: pidin as the guest user cannot read other processes (introspection EPERM).
            rc, out = snd_check.guest(f"sudo -n pidin -p {tunes_pid} -f an" if tunes_pid else "true")
            alive = tunes_pid is not None and re.search(rf"^\s*{tunes_pid}\s+\S*tunes\s*$", out, re.M) is not None
            check("this run's tunes still runs at the end of the window", alive)
            check("the card's output grew during the window (the Mac side's out_bytes)", out_bytes(peer) > ob0)
        check("no SIREN raised while no siren was played (false alarms)", not fa,
              f"{len(fa)} raised" + (f" at seq {[s['seq'] for s in fa]}" if fa else ""))
        if a.kind == "siren":
            say(f"\n== 3b. the siren clip from the speaker, {PLAYS} times")
            s0 = stream.last_seq()
            before = stream.between(s0 - 1, s0)
            prc = live.play_siren(index, PLAYS)
            time.sleep(2)
            s1 = stream.last_seq()
            during = stream.between(s0, s1)
            hit = [s for s in live.raises(during, before[-1] if before else None) if s["source"] == "LIVE"]
            sirens = [s for s in during if s["state"] == "SIREN"]
            say(f"siren played (ffmpeg rc={prc}) between stream seq {s0} and {s1}; SIREN objects {len(sirens)}; "
                f"raises {len(hit)}")
            check("every siren play ran (ffmpeg rc=0)", prc == 0, f"rc={prc}")
            check("SIREN raised with source LIVE while the siren played", bool(hit),
                  f"first at seq {hit[0]['seq']}" if hit else "none")

        say("\n== 4. io-snd is killed while the microphone runs; SLM restarts it")
        n0 = stream.last_seq()
        before_stop = stream.between(n0 - 1, n0)
        check("the input was live just before the kill (source LIVE, not NO_SOUND)",
              bool(before_stop) and before_stop[-1]["source"] == "LIVE" and before_stop[-1]["state"] != "NO_SOUND",
              f"seq={before_stop[-1]['seq']} state={before_stop[-1]['state']}" if before_stop else "no object")
        rc, out = snd_check.guest("sudo -n slay -f io-snd; echo slayed=$?")  # slay exits with the count it killed
        say(out)
        check("io-snd was killed (slay killed one process)", "slayed=1" in out)
        nos = stream.wait_for(lambda s: s["state"] == "NO_SOUND", n0, 15)
        check("the stream shows NO_SOUND once io-snd is gone", nos is not None,
              f"seq={nos['seq']} source={nos['source']}" if nos else "none within 15 s")
        back = stream.wait_for(lambda s: s["source"] == "LIVE" and s["state"] != "NO_SOUND",
                               nos["seq"] if nos else n0, 90)
        check("SLM restarted io-snd and the stream came back LIVE", back is not None,
              f"seq={back['seq']} state={back['state']}" if back else "not within 90 s")
        if back:
            hold = GapWatch(stream)
            hold.start()
            time.sleep(HOLD_S)
            hold.halt.set()
            hold.join(2)
            held = stream.between(back["seq"], stream.last_seq())
            lost = [s for s in held if s["state"] == "NO_SOUND" or s["source"] != "LIVE"]
            check(f"the input stays back for {HOLD_S} s (LIVE, no NO_SOUND)", len(held) >= HOLD_S // 2 and not lost,
                  f"{len(held)} objects, {len(lost)} not LIVE or NO_SOUND")
            check(f"new stream objects across those {HOLD_S} s (no gap over {MAX_GAP_S:.0f} s)",
                  hold.longest <= MAX_GAP_S and not stream.error)
        rc, out = snd_check.guest(
            f'{SLM} "active -v" | grep po-io-snd; sudo -n slog2info 2>/dev/null '
            "| grep -E 'io-snd-run|po-io-snd|snd source' | tail -4 | sed -E 's/^[A-Z][a-z]{2} [0-9]+ [0-9:.]+ +//'")
        say(out)
        check("SLM lists po-io-snd ACTIVE after the restart", re.search(r"po-io-snd\s+\S+\s+ACTIVE", out) is not None)
        rc, out = snd_check.guest(f"{P} status")
        say(out)
        c1 = live.counters(out)
        if c0 and c1:
            say(f"our counters over the run (listener): blocks={c1[0] - c0[0]} late={c1[1] - c0[1]} "
                f"dropped={c1[2] - c0[2]}")
        check("blocks advanced on the live input (counters read before and after)", bool(c0 and c1 and c1[0] > c0[0]))
        completed = True
    except BaseException as e:  # noqa: BLE001 - recorded as a failure; the put-back below still runs
        check("the run completed", False, f"{type(e).__name__}: {e}")
    finally:
        say("\n== 5. put back (only what this run changed)")
        if unmuted:
            try:
                macaudio.output_mute(spk, True)
                say(f"speaker muted: mute={int(macaudio.output_mute(spk))}")
            except OSError as e:
                check("speaker muted", False, str(e))
        if watching:
            watch.halt.set()
            watch.join(5)
            ok_watch = not watch.seen and not watch.error and watch.polls > 0 and not watch.is_alive()
            check("the sampled assertion checks (pmset, every 2 s) reported no other app playing audio while the "
                  "speaker was unmuted", ok_watch,
                  f"{watch.polls} polls" + (f"; seen: {', '.join(sorted(watch.seen))}" if watch.seen else "")
                  + (f"; watcher failed: {watch.error}" if watch.error else ""))
        if source_set:
            try:
                rc, out = snd_check.guest(f"sudo -n {P} source none")
                say(out)
                check("put back: source none (rc=0)", rc == 0, f"rc={rc}")
            except (OSError, subprocess.SubprocessError) as e:
                check("put back: source none", False, type(e).__name__)
        if peer:
            alive = peer.proc.poll() is None
            prc = peer.stop()
            peer.report()
            check("the Mac side ran until the run stopped it, and exited 0", alive and prc == 0,
                  f"{'running' if alive else 'had exited by itself'}; exit {prc}")
            mic_bytes = re.findall(r"\bmic_bytes=(\d+)", " ".join(peer.lines))
            check("the Mac microphone delivered audio to the card", bool(mic_bytes) and int(mic_bytes[-1]) > 0,
                  f"mic_bytes={mic_bytes[-1] if mic_bytes else 0}")
        if locked:
            try:
                snd_check.drop_lock()
                say("Mac audio lock released")
            except OSError as e:
                check("Mac audio lock released", False, f"{type(e).__name__}: {e}")
        if stopped_tunes:
            try:
                rc, out = snd_check.guest(f"sudo -n slay -f -Q tunes > /dev/null 2>&1; sleep 1; {SLM} \"start po-tunes\"; "
                                          f'sleep 3; {SLM} "active -v" | grep po-tunes')
                say(f"SLM's stereo started again: {out.splitlines()[-1] if out else ''}")
                check("SLM's stereo is back (po-tunes ACTIVE)", re.search(r"po-tunes\s+\S+\s+ACTIVE", out) is not None)
            except (OSError, subprocess.SubprocessError) as e:
                check("put back: SLM's stereo", False, type(e).__name__)
        for what, f in (("what QNX played through the card", out_wav), ("the room audio QNX was handed", fed_wav)):
            if f.exists():
                say(f"{what} (Mac side copy, private, .private/snd/): sha256 {snd_check.sha(f)} bytes {f.stat().st_size}")
        with stream.lock:
            rows = list(stream.states)
        snd_check.write_new(jsonl, "".join(json.dumps({k: st[k] for k in live.KEEP if k in st}) + "\n" for st in rows))
        say(f"saved {len(rows)} state objects (order only, no times) to {jsonl.relative_to(ROOT)}")
        ok = BAD == 0 and completed
        say(f"\nVERDICT {'PASS' if ok else 'FAIL'} ({BAD} failed checks)")
        LINES.insert(rc_line, f"# rc: {0 if ok else 1}")
        snd_check.write_new(log, "\n".join(LINES) + "\n")
        print(f"log: {log.relative_to(ROOT)}")
    return 0 if BAD == 0 and completed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
