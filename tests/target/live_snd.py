#!/usr/bin/env python3
"""Live sound through QNX's own sound stack: the Mac's microphone, through io-snd, labelled LIVE.

  python3 -I tests/target/live_snd.py --tag T --kind siren|quiet|music [--trial]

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

Counts only: our own processes' block counters and the state stream's objects in order. Ages
are redacted and the saved stream keeps no arrival times (QNX licence 4.6(i)). Exit 0 only
when every check passes.
"""
from __future__ import annotations

import argparse
import json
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
LINES: list[str] = []
BAD = 0


PLAYING = re.compile(r'pid (\d+)\(([^)]*)\):.*named: "Playing audio"')


def foreign_audio() -> set[str]:
    """Other apps playing audio right now, from macOS's own record (pmset -g assertions: an app
    that plays media holds a "Playing audio" assertion). The speaker is unmuted only for a run,
    so anything else playing then would be heard in the room and by the microphone."""
    out = subprocess.run(["pmset", "-g", "assertions"], capture_output=True, text=True, check=False).stdout
    return {f"{name} (pid {pid})" for pid, name in PLAYING.findall(out)}


class AudioWatch(threading.Thread):
    """foreign_audio() every 2 s while the speaker is unmuted."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.seen: set[str] = set()
        self.polls = 0
        self.halt = threading.Event()

    def run(self) -> None:
        while not self.halt.is_set():
            self.seen |= foreign_audio()
            self.polls += 1
            self.halt.wait(2)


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
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[a-z0-9-]+", a.tag):
        ap.error("bad --tag")
    PRIV.mkdir(parents=True, exist_ok=True)
    PRIV.chmod(0o700)
    out_dir = PRIV if a.trial else OUT
    out_dir.mkdir(parents=True, exist_ok=True)
    log = out_dir / f"live-{a.tag}.log"
    jsonl = out_dir / f"live-{a.tag}-stream.jsonl"
    out_wav = PRIV / f"live-{a.tag}-card-out.wav"  # what QNX played (private)
    fed_wav = PRIV / f"live-{a.tag}-mic-in.wav"  # the room audio QNX was handed (private)
    for f in (out_wav, fed_wav):
        f.unlink(missing_ok=True)  # the Mac side only writes a new file (mode 0600)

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

    busy = foreign_audio()
    if busy:
        print(f"live_snd: not started: another app is playing audio ({', '.join(sorted(busy))}); "
              "unmuting the speaker would play it in the room. Nothing was written; try again later.")
        return 3
    spk = macaudio.coreaudio_device(SPEAKER)
    index = macaudio.output_index(SPEAKER)
    macaudio.input_spec(MIC)
    was_muted = macaudio.output_mute(spk)
    say(f"speaker before the run: mute={int(was_muted)} volume_scalar={macaudio.output_volume(spk):.3f}")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    stream = live.Stream()
    stream.start()
    peer = None
    watch = AudioWatch()
    stopped_tunes = False
    completed = False
    locked = False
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
        say("no other app was playing audio when the run started (pmset assertions)")
        watch.start()
        macaudio.output_mute(spk, False)
        say(f"speaker unmuted for the run: mute={int(macaudio.output_mute(spk))}")
        peer = snd_check.Peer(["--mic", MIC, "--speaker", SPEAKER, "--out-wav", str(out_wav),
                               "--in-copy", str(fed_wav)])
        check("the Mac side connected to QEMU's sound card", peer.ready.wait(30) and peer.proc.poll() is None)
        if a.kind == "music":
            stopped_tunes = True  # set before the guest call: it stops SLM's stereo first
            rc, out = snd_check.guest(
                f'{SLM} "stop po-tunes"; sleep 1; nohup sudo -n env PO_SND=plughw:0,0 /proc/boot/tunes --stream '
                f"/media/tunes/{SONG} > /tmp/po-snd/tunes-snd.log 2>&1 & sleep 4; "
                "sudo -n slog2info 2>/dev/null | grep -E 'tunes.*(snd|tunes pid)' | tail -3 "
                "| sed -E 's/^[A-Z][a-z]{2} [0-9]+ [0-9:.]+ +//'")
            say(out)
            check("tunes plays the song through io-snd (snd plughw:0,0 open)", "snd plughw:0,0 open" in out)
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
        time.sleep(window)
        q1 = stream.last_seq()
        quiet = stream.between(q0, q1)
        fa = live.raises(quiet, prev[-1] if prev else None)
        gaps = sum(1 for s in quiet if s["state"] == "NO_SOUND")
        say(f"stream objects {q0 + 1}..{q1}: {len(quiet)}; sources {sorted({s['source'] for s in quiet})}; "
            f"states {sorted({s['state'] for s in quiet})}; refs {sorted({s['ref'] for s in quiet})}; "
            f"NO_SOUND objects while the microphone ran (input gaps) {gaps}")
        check("the stream kept coming while listening (at least one object every 2 s)",
              len(quiet) >= window // 2 and not stream.error, f"{len(quiet)} objects")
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
        rc, out = snd_check.guest(
            f'{SLM} "active -v" | grep po-io-snd; sudo -n slog2info 2>/dev/null '
            "| grep -E 'io-snd-run|po-io-snd|snd source' | tail -4 | sed -E 's/^[A-Z][a-z]{2} [0-9]+ [0-9:.]+ +//'")
        say(out)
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
        say("\n== 5. put back")
        try:
            macaudio.output_mute(spk, True)
            say(f"speaker muted: mute={int(macaudio.output_mute(spk))}")
        except OSError as e:
            check("speaker muted", False, str(e))
        if watch.is_alive():
            watch.halt.set()
            watch.join(5)
            check("no other app played audio while the speaker was unmuted (pmset, every 2 s)", not watch.seen,
                  f"{watch.polls} polls" + (f"; seen: {', '.join(sorted(watch.seen))}" if watch.seen else ""))
        try:
            rc, out = snd_check.guest(f"sudo -n {P} source none")
            say(out)
        except (OSError, subprocess.SubprocessError) as e:
            check("put back: source none", False, type(e).__name__)
        if peer:
            peer.stop()
            peer.report()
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
                check("SLM's stereo is back (po-tunes ACTIVE)", "ACTIVE" in out)
            except (OSError, subprocess.SubprocessError) as e:
                check("put back: SLM's stereo", False, type(e).__name__)
        for what, f in (("what QNX played through the card", out_wav), ("the room audio QNX was handed", fed_wav)):
            if f.exists():
                say(f"{what} (Mac side copy, private, .private/snd/): sha256 {snd_check.sha(f)} bytes {f.stat().st_size}")
        with stream.lock:
            rows = list(stream.states)
        with jsonl.open("w") as f:
            for st in rows:
                f.write(json.dumps({k: st[k] for k in live.KEEP if k in st}) + "\n")
        say(f"saved {len(rows)} state objects (order only, no times) to {jsonl.relative_to(ROOT)}")
        ok = BAD == 0 and completed
        say(f"\nVERDICT {'PASS' if ok else 'FAIL'} ({BAD} failed checks)")
        LINES.insert(rc_line, f"# rc: {0 if ok else 1}")
        log.write_text("\n".join(LINES) + "\n")
        print(f"log: {log.relative_to(ROOT)}")
    return 0 if BAD == 0 and completed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
