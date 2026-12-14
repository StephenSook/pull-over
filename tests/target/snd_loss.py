#!/usr/bin/env python3
"""Loss and refusal checks for mic's io-snd source, in the sound guest. No speaker, no microphone.

  python3 -I tests/target/snd_loss.py peer-loss  --tag T [--live]
  python3 -I tests/target/snd_loss.py iosnd-loss --tag T
  python3 -I tests/target/snd_loss.py refuse     --tag T [--device hw:0,N]
  python3 -I tests/target/snd_loss.py handoff    --tag T
  python3 -I tests/target/snd_loss.py replay-capture --tag T

The guest is the one .private/guest.env names (see tests/target/snd_check.py). Writes
evidence/io-snd/loss-<mode>-<T>.log as a new file. Exit 0 only when every check passes. The
Mac side (host/qemu_dbus_audio.py --in-wav) feeds the card the held-out siren clip, looped
to 180 s (a recorded clip, so it never repeats itself within mic's 256 ms history); no
speaker and no microphone are used, so the Mac audio lock is not needed.

peer-loss   The Mac side dies (SIGKILL) while mic captures from the card. QEMU v11.1.4
            audio/dbusaudio.c dbus_read then hands the guest its last input buffer again and
            again. The kill comes while the stream says SIREN (the looped buffer is then siren
            audio). Wanted: NO_SOUND within 8 s of the kill, then nothing but NO_SOUND for the
            next 12 s, with at least 8 objects and no stream gap over 3 s in that window, and no
            SIREN raised at any point after the kill. Red: a mic without the repeat check keeps
            judging the looped buffer.
            --live: the same with the Mac's microphone as the card's input (room sound, no
            speaker, labelled LIVE: `source snd --live`); it takes the Mac audio lock (the
            microphone is opened) and the kill comes while the stream judges the room.
iosnd-loss  With the stereo (SLM's po-tunes) running, `pullctl source snd --mix` must be
            refused and leave the current source as it was. Then `source snd`, and io-snd is
            killed (slay): the stream must show NO_SOUND within 15 s, then come back (SLM
            restarts io-snd) and stay off NO_SOUND for 10 s. Red: a mic that accepts --mix
            keeps making MIXED blocks from the stereo's reference after the capture stops,
            so NO_SOUND never shows.
refuse      A working source first (`source wav <song> --loop`), then `source snd [device]`:
            on the image without io-snd (it keeps libasound: ENODEV) or with a device name
            that does not exist (--device hw:0,7: ENOENT), mic must refuse (pullctl exit 1,
            the error named) and keep the WAV source. Red: a mic that answers before opening the device says rc=0
            and drops the working source.
handoff     The device mic checks is the device it captures from. A WAV source first, then
            `source snd`: mic's log must show the network thread taking the device the loader
            opened and checked, and no open of its own. `source snd` again (the same device):
            it must stay open (no close, no open), and the stream keeps judging the card. Then
            the device goes away during the check: io-snd stopped (SIGSTOP) so the open waits,
            `source snd` sent, io-snd killed: the request must be refused and the WAV source
            must keep running. Then trials that kill io-snd at several points after `source
            snd` is sent: each request is either refused with the WAV source kept, or accepted
            with the network thread taking the checked device (never accepted and then failing
            to open). SLM restarts io-snd after each kill. Red: a mic that closes the checked
            device and opens it again on the network thread.
replay-capture  What the guest's capture path does with QEMU's replay, without mic (source none):
            the Mac side feeds a generated noise clip (fixed seed, nothing private); QNX's
            po_snd (src/qnx/snd.cpp, mic's libasound code) captures through io-snd with reads
            of 256, 17, 64, 1, 200, 16, 100 and 255 frames in turn (`mixed`); 4 s in, the Mac
            side is killed (SIGKILL). The capture comes back to the Mac. Wanted: no overrun;
            reads of at least 4 sizes; a run of 4,800 samples each equal to the one 480 before
            it (QEMU's last 480-frame buffer, looped); from there to the end no skip: in every
            480-sample block the lag that matches most samples is 480 (a skipped or added
            sample would move it to 479 or 481); the samples that differ from the one 480
            before are off by 1 at most and under 1%. Negative control: in the noise before
            the loss, under 1% of samples equal the one 480 before. The first run of this check
            (tag r4) asked for a bit-exact loop and for the clip itself before the loss; the
            capture showed neither (see evidence/io-snd/loss-replay-capture-r4.log), so the
            check now asks for what mic's repeat check relies on: no skip. The capture is kept
            as evidence/io-snd/replay-capture-<T>.wav.

Counts and states only (QNX licence 4.6(i)); the saved log holds no stream arrival times.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import live  # noqa: E402  (Stream, raises, the siren clip)
import run as harness  # noqa: E402
import snd_check  # noqa: E402  (guest(), Peer, sha(), write_new())

live.PORT = 8095  # the sound guest's dash stream
OUT = ROOT / "evidence" / "io-snd"
PRIV = ROOT / ".private" / "snd"
P = "/proc/boot/pullctl"
SLM = "sudo -n slmctl -n /dev/slm-po"
SONG = "/media/tunes/late-drive_take1.wav"
LINES: list[str] = []
BAD = 0


def say(text: str = "") -> None:
    text = harness.redact(text).replace(str(ROOT) + "/", "").replace(str(snd_check.guest_dir()), "<guest>")
    LINES.append(text)
    print(text, flush=True)


def check(name: str, ok: bool, note: str = "") -> bool:
    global BAD
    say(f"{'PASS' if ok else 'FAIL'} {name}{': ' + note if note else ''}")
    BAD += 0 if ok else 1
    return ok


def siren_loop(path: Path) -> None:
    """The held-out siren clip, 60 times in a row (180 s), as a new private file."""
    if not path.exists():
        with wave.open(str(live.SIREN)) as w:
            frames = w.readframes(w.getnframes())
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f, wave.open(f, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(16000)
            out.writeframes(frames * 60)


def mic_lines(n: int = 6) -> None:
    rc, out = snd_check.guest("sudo -n slog2info 2>/dev/null | sed -E 's/^[A-Z][a-z]{2} [0-9]+ [0-9:.]+ +//' "
                              "| grep -E '^mic\\.[0-9]+ .*(snd source|source kind=4|refused)' "
                              f"| tail -{n} | sed -E 's/^mic\\.[0-9]+ +[a-z]+ +[0-9]+ +/mic: /'")
    say(out)


def status() -> str:
    rc, out = snd_check.guest(f"{P} status")
    say(out)
    return out


def source(args: str) -> tuple[int, str]:
    rc, out = snd_check.guest(f"sudo -n {P} source {args}; echo pullctl_rc=$?")
    say(out)
    m = re.search(r"pullctl_rc=(\d+)", out)
    return (int(m.group(1)) if m else -1), out


def live_input(stream: live.Stream, after: int, sources: tuple[str, ...]) -> dict | None:
    return stream.wait_for(lambda s: s["source"] in sources and s["state"] in ("LISTENING", "SIREN"), after, 30)


MIC_LOG = ("sudo -n slog2info 2>/dev/null | grep -E 'mic\\.[0-9]+ .*(snd source|source kind=4|refused)'")
TIME = re.compile(r"^[A-Z][a-z]{2} [0-9]+ [0-9:.]+ +")


def mic_log() -> list[str]:
    """mic's sound-source lines in slog2 (raw, with their times, only to tell new lines from old;
    the times are never written)."""
    rc, out = snd_check.guest(MIC_LOG)
    return [line for line in out.splitlines() if TIME.match(line)]


def new_lines(before: list[str]) -> list[str]:
    seen = set(before)
    return [line for line in mic_log() if line not in seen]


def show(lines: list[str]) -> None:
    for line in lines:
        say(re.sub(r"^mic\.[0-9]+ +[a-z]+ +[0-9]+ +", "mic: ", TIME.sub("", line)))


TOOK = "took the device the loader checked"
OWN_OPEN = re.compile(r"snd source \S+ (connected|opened again)")  # the network thread opened the device itself
SAME = "the same device chosen again"
OPEN_FAILED = "open failed"


def peer_loss(stream: live.Stream, clip: Path, live_mic: bool) -> None:
    from live_snd import GapWatch  # noqa: PLC0415  (the same gap check as the counted runs)

    locked = False
    if live_mic:
        snd_check.take_lock("tests/target/snd_loss.py peer-loss --live")
        locked = True
        say("Mac audio lock taken (the microphone is opened; no speaker is used)")
    peer = snd_check.Peer(["--mic", snd_check.MIC] if live_mic else ["--in-wav", str(clip)])
    label = "LIVE" if live_mic else "REPLAY"
    try:
        check("the Mac side connected to QEMU's sound card", peer.ready.wait(30) and peer.proc.poll() is None)
        s0 = stream.last_seq()
        rc, out = source("snd --live" if live_mic else "snd")
        check(f"pullctl source snd{' --live' if live_mic else ''} is accepted", rc == 0 and " rc=0 " in out, f"rc={rc}")
        first = live_input(stream, s0, (label,))
        check(f"the stream judges the card's input (source {label}, LISTENING or SIREN)", first is not None,
              f"seq={first['seq']} state={first['state']}" if first else "none within 30 s")
        time.sleep(4)
        if live_mic:
            want = stream.wait_for(lambda s: s["source"] == "LIVE" and s["state"] in ("LISTENING", "SIREN"),
                                   stream.last_seq() - 1, 10)
            check("the kill comes while the stream judges the room (source LIVE)", want is not None)
        else:
            want = stream.wait_for(lambda s: s["state"] == "SIREN", stream.last_seq() - 1, 30)
            check("the kill comes while the stream says SIREN (the looped buffer will be siren audio)", want is not None)
        k0 = stream.last_seq()
        before = stream.between(k0 - 1, k0)
        say(f"\n== the Mac side is killed (SIGKILL) at stream seq {k0}; state then "
            f"{before[-1]['state'] if before else '?'} source {before[-1]['source'] if before else '?'}")
        peer.proc.kill()
        peer.proc.wait()
        nos = stream.wait_for(lambda s: s["state"] == "NO_SOUND", k0, 8)
        check("the stream shows NO_SOUND within 8 s of the kill", nos is not None,
              f"seq={nos['seq']} source={nos['source']}" if nos else "none")
        gapw = GapWatch(stream)
        gapw.start()
        time.sleep(12)
        gapw.halt.set()
        gapw.join(2)
        k1 = stream.last_seq()
        after = stream.between(nos["seq"] if nos else k0, k1)
        other = [s for s in after if s["state"] != "NO_SOUND"]
        say(f"stream objects after {'the first NO_SOUND' if nos else 'the kill'}: {len(after)}; states "
            f"{sorted({s['state'] for s in after})}; sources {sorted({s['source'] for s in after})}")
        check("it stays NO_SOUND for the next 12 s (no judgment of the looped buffer)", nos is not None and not other,
              f"{len(other)} other objects" + (f", first seq {other[0]['seq']} {other[0]['state']}" if other else ""))
        check("the stream kept coming in that window (at least 8 objects, no gap over 3 s)",
              len(after) >= 8 and gapw.longest <= 3.0 and not stream.error, f"{len(after)} objects")
        r = live.raises(stream.between(k0, k1), before[-1] if before else None)
        check("no SIREN raised at any point after the kill", not r,
              f"{len(r)} raised" + (f" at seq {[s['seq'] for s in r]}" if r else ""))
        mic_lines()
    finally:
        peer.stop()
        peer.report()
        if locked:
            snd_check.drop_lock()
            say("Mac audio lock released")


def iosnd_loss(stream: live.Stream, clip: Path) -> None:
    rc, out = snd_check.guest(f'{SLM} "active -v" | grep -E "po-(io-snd|tunes)"')
    say(out)
    check("the stereo runs (po-tunes ACTIVE) and SLM runs io-snd (po-io-snd ACTIVE)",
          re.search(r"po-tunes\s+\S+\s+ACTIVE", out) is not None and re.search(r"po-io-snd\s+\S+\s+ACTIVE", out) is not None)
    peer = snd_check.Peer(["--in-wav", str(clip)])
    try:
        check("the Mac side connected to QEMU's sound card", peer.ready.wait(30) and peer.proc.poll() is None)
        say("\n== source snd --mix (must be refused; the current source, none, stays)")
        rc, out = source("snd --mix")
        mixed = rc == 0
        check("pullctl source snd --mix is refused (exit 1)", rc == 1 and "Invalid argument" in out, f"rc={rc}")
        out = status()
        check("the source did not change (input=none)", "input=none" in out)
        s0 = stream.last_seq()
        if not mixed:
            rc, out = source("snd")
            check("pullctl source snd is accepted", rc == 0 and " rc=0 " in out, f"rc={rc}")
        else:
            say("(the --mix source was accepted: the loss below runs with it, as a mic that accepts it would)")
        first = live_input(stream, s0, ("REPLAY", "MIXED"))
        check("the stream judges the card's input", first is not None,
              f"seq={first['seq']} state={first['state']} source={first['source']}" if first else "none within 30 s")
        time.sleep(4)
        n0 = stream.last_seq()
        say("\n== io-snd is killed with the stereo running")
        rc, out = snd_check.guest("sudo -n slay -f io-snd; echo slayed=$?")  # slay exits with the count it killed
        say(out)
        check("io-snd was killed (slay killed one process)", "slayed=1" in out)
        nos = stream.wait_for(lambda s: s["state"] == "NO_SOUND", n0, 15)
        check("the stream shows NO_SOUND once io-snd is gone", nos is not None,
              f"seq={nos['seq']} source={nos['source']}" if nos else "none within 15 s")
        back = stream.wait_for(lambda s: s["source"] in ("REPLAY", "MIXED") and s["state"] != "NO_SOUND",
                               nos["seq"] if nos else n0, 90)
        check("SLM restarted io-snd and the input came back", back is not None,
              f"seq={back['seq']} state={back['state']}" if back else "not within 90 s")
        if back:
            time.sleep(10)
            held = stream.between(back["seq"], stream.last_seq())
            gaps = [s for s in held if s["state"] == "NO_SOUND"]
            check("the input stays back for 10 s (no NO_SOUND)", len(held) >= 5 and not gaps,
                  f"{len(held)} objects, {len(gaps)} NO_SOUND")
        rc, out = snd_check.guest(f'{SLM} "active -v" | grep po-io-snd')
        say(out)
        check("SLM lists po-io-snd ACTIVE after the restart", re.search(r"po-io-snd\s+\S+\s+ACTIVE", out) is not None)
        mic_lines()
    finally:
        prc = peer.stop()
        peer.report()
        check("the Mac side exited cleanly when stopped (exit 0)", prc == 0, f"exit {prc}")


def refuse(stream: live.Stream, device: str | None) -> None:
    rc, out = source(f"wav {SONG} --loop")
    check("a working source first: source wav (the song, looped) is accepted", rc == 0 and " rc=0 " in out, f"rc={rc}")
    first = stream.wait_for(lambda s: s["source"] == "REPLAY", stream.last_seq() - 1, 20)
    check("the stream shows the WAV source (REPLAY)", first is not None)
    out = status()
    check("pullctl status input=wav", "input=wav" in out)
    say(f"\n== source snd{' ' + device if device else ''}")
    rc, out = source(f"snd {device}" if device else "snd")
    check("mic refuses the sound source (pullctl exit 1, rc not 0)", rc == 1 and " rc=0 " not in out, f"rc={rc}")
    if not device:
        # This image keeps libasound (part of the quickstart) but has no io-snd, so the open
        # fails with ENODEV; an image without libasound would give ENOENT.
        check("the error names the cause (ENODEV: io-snd is not in this image)", "No such device" in out)
    else:
        check("the error names the cause (ENOENT: no such device name)", "No such file or directory" in out)
    time.sleep(3)
    out = status()
    check("the WAV source keeps running (input=wav)", "input=wav" in out)
    s1 = stream.last_seq()
    later = stream.wait_for(lambda s: s["source"] == "REPLAY", s1 - 1, 10)
    check("the stream still shows REPLAY", later is not None)
    mic_lines()


def iosnd_pids() -> list[str]:
    rc, out = snd_check.guest("sudo -n pidin -f an | grep -E 'io-snd *$'")
    return re.findall(r"^\s*(\d+)\s", out, re.M) if rc == 0 else []


def iosnd_back(old: list[str], timeout: float = 90) -> bool:
    """True once one io-snd runs and it is not `old`, the one pid from before the kill (SLM's
    restart, not a kill that missed), plus 3 s for it to set up. With no one pid from before,
    nothing can be shown."""
    if len(old) != 1:
        return False
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        now = iosnd_pids()
        if len(now) == 1 and now[0] not in old:
            time.sleep(3)
            return True
        time.sleep(1)
    return False


def wav_first(stream: live.Stream) -> bool:
    rc, out = source(f"wav {SONG} --loop")
    s = stream.wait_for(lambda st: st["source"] == "REPLAY", stream.last_seq() - 1, 20)
    rc2, st = snd_check.guest(f"{P} status")
    return rc == 0 and s is not None and "input=wav" in st


# One trial in the guest: pullctl source snd, then io-snd killed after argv[1] seconds.
TRIAL = ("import subprocess,sys,time;"
         "p=subprocess.Popen(['sudo','-n','/proc/boot/pullctl','source','snd'],stdout=subprocess.PIPE,"
         "stderr=subprocess.STDOUT,text=True);"
         "time.sleep(float(sys.argv[1]));"
         "k=subprocess.run(['sudo','-n','slay','-f','io-snd']).returncode;"
         "o=p.communicate()[0];"
         "print(o.strip());print('pullctl_rc=%d slayed=%d'%(p.returncode,k))")
REFUSED, TAKEN, TRIAL_BAD = "refused, WAV kept", "accepted, checked device taken", "bad"


def trial_kind(out: str, status_text: str, worker: list[str]) -> str:
    """What one trial showed, from its output, the status after it and the network thread's new
    log lines. A trial whose kill did not end one io-snd shows nothing, so it is bad."""
    m = re.search(r"pullctl_rc=(\d+) slayed=(\d+)", out)
    if not m or m.group(2) != "1":
        return TRIAL_BAD
    if m.group(1) == "1" and "input=wav" in status_text:
        return REFUSED
    if m.group(1) == "0" and worker and TOOK in worker[0]:
        return TAKEN
    return TRIAL_BAD


DELAYS = (0.0, 0.02, 0.05, 0.1, 0.2, 0.35, 0.5, 0.8)


def handoff(stream: live.Stream, clip: Path) -> None:
    peer = snd_check.Peer(["--in-wav", str(clip)])
    try:
        check("the Mac side connected to QEMU's sound card", peer.ready.wait(30) and peer.proc.poll() is None)
        check("a working source first: source wav (the song, looped), stream REPLAY, input=wav", wav_first(stream))

        say("\n== 1. source snd: the network thread takes the device the loader checked")
        b = mic_log()
        rc, out = source("snd")
        check("pullctl source snd is accepted", rc == 0 and " rc=0 " in out, f"rc={rc}")
        time.sleep(3)
        new = new_lines(b)
        show(new)
        took = [line for line in new if TOOK in line]
        own = [line for line in new if OWN_OPEN.search(line)]
        check("mic's network thread took the checked device (one line)", len(took) == 1, f"{len(took)} lines")
        check("and did not open the device itself (no second open)", not own, f"{len(own)} lines")
        first = live_input(stream, stream.last_seq() - 1, ("REPLAY",))
        check("the stream judges the card's input", first is not None)

        say("\n== 2. source snd again (the same device): it stays open")
        b = mic_log()
        s0 = stream.last_seq()
        rc, out = source("snd")
        check("pullctl source snd (again) is accepted", rc == 0 and " rc=0 " in out, f"rc={rc}")
        time.sleep(3)
        new = new_lines(b)
        show(new)
        reopen = [line for line in new if TOOK in line or OWN_OPEN.search(line) or OPEN_FAILED in line]
        check("the device stayed open: no close and no open on the network thread", not reopen,
              f"{len(reopen)} lines")
        check("mic said the same device was chosen again", any(SAME in line for line in new))
        again = live_input(stream, s0, ("REPLAY",))
        check("the stream keeps judging the card's input", again is not None)

        say("\n== 3. the device goes away during the check: io-snd stopped, source snd sent, io-snd killed")
        check("a working source first: source wav, input=wav", wav_first(stream))
        b = mic_log()
        script = ("import subprocess,time;"
                  "subprocess.run(['sudo','-n','slay','-f','-s','SIGSTOP','io-snd']);"
                  "p=subprocess.Popen(['sudo','-n','/proc/boot/pullctl','source','snd'],stdout=subprocess.PIPE,"
                  "stderr=subprocess.STDOUT,text=True);"
                  "time.sleep(2);"
                  "k=subprocess.run(['sudo','-n','slay','-f','-s','SIGKILL','io-snd']).returncode;"
                  "o=p.communicate()[0];"
                  "print(o.strip());print('pullctl_rc=%d slayed=%d'%(p.returncode,k))")
        old = iosnd_pids()
        rc, out = snd_check.guest(f'python3 -c "{script}"', timeout=120)
        say(out)
        m = re.search(r"pullctl_rc=(\d+) slayed=(\d+)", out)
        check("io-snd was stopped and then killed (slay killed one process)", m is not None and m.group(2) == "1")
        check("the request was refused (pullctl exit 1)", m is not None and m.group(1) == "1",
              f"pullctl_rc={m.group(1) if m else '?'}")
        rc, st = snd_check.guest(f"{P} status")
        say(st)
        check("the WAV source kept running (input=wav)", "input=wav" in st)
        later = stream.wait_for(lambda s: s["source"] == "REPLAY", stream.last_seq() - 1, 10)
        check("the stream still shows REPLAY", later is not None)
        show(new_lines(b))
        check("SLM restarted io-snd (a new pid)", iosnd_back(old))

        say(f"\n== 4. io-snd killed at {len(DELAYS)} points after source snd is sent")
        outcomes = {REFUSED: 0, TAKEN: 0, TRIAL_BAD: 0}
        for d in DELAYS:
            if not wav_first(stream):
                check(f"delay {d}: a working WAV source first", False)
                outcomes[TRIAL_BAD] += 1
                continue
            b = mic_log()
            old = iosnd_pids()
            rc, out = snd_check.guest(f'python3 -c "{TRIAL}" {d}', timeout=120)
            m = re.search(r"pullctl_rc=(\d+) slayed=(\d+)", out)
            time.sleep(2)
            new = new_lines(b)
            rc_p = int(m.group(1)) if m else -1
            rc_st, st = snd_check.guest(f"{P} status")
            worker = [line for line in new if TOOK in line or OWN_OPEN.search(line) or OPEN_FAILED in line]
            kind = trial_kind(out, st, worker)
            outcomes[kind] += 1
            say(f"delay {d:.2f} s: pullctl rc={rc_p}, slay killed {m.group(2) if m else '?'}; "
                f"{'input=wav' if 'input=wav' in st else 'input not wav'}; {kind}")
            show(new)
            if not iosnd_back(old):
                check(f"delay {d}: SLM restarted io-snd (a new pid)", False)
                break
        say(f"outcomes: {outcomes}")
        check("io-snd was killed in every trial, and no request was accepted without the checked device (never "
              "accepted and then an open of its own or an open failure first)", outcomes[TRIAL_BAD] == 0,
              f"{outcomes[TRIAL_BAD]} bad")
        check("every trial ran", sum(outcomes.values()) == len(DELAYS))
    finally:
        prc = peer.stop()
        peer.report()
        check("the Mac side exited cleanly when stopped (exit 0)", prc == 0, f"exit {prc}")


def noise_clip(path: Path, seconds: int = 20) -> list[int]:
    """Uniform noise in [-8000, 8000], 16 kHz mono, from a fixed seed: the same clip every run."""
    import random  # noqa: PLC0415

    rnd = random.Random(20261212)
    v = [rnd.randint(-8000, 8000) for _ in range(seconds * 16000)]
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"".join(x.to_bytes(2, "little", signed=True) for x in v))
    return v


def replay_capture(tag: str) -> None:
    clip = PRIV / "noise-20s.wav"
    noise_clip(clip)
    say(f"# Mac side: host/qemu_dbus_audio.py --in-wav (generated noise, 20 s, peak 8000, sha256 "
        f"{snd_check.sha(clip)}); no speaker, no microphone")
    say(f"# QNX side: /proc/boot/po_snd sha256 {snd_check.po_snd_sha()}")
    gdir = snd_check.make_guest_dir()
    peer = snd_check.Peer(["--in-wav", str(clip)])
    local = PRIV / f"replay-capture-{tag}.wav"
    try:
        check("the Mac side connected to QEMU's sound card", peer.ready.wait(30) and peer.proc.poll() is None)
        rc, out = snd_check.guest(f"cd {gdir} && (/proc/boot/po_snd capture hw:0,1 10 replay.wav mixed > replay.txt "
                                  "2>&1 &); echo capture_started")
        check("po_snd capture started in the guest", rc == 0 and "capture_started" in out, f"rc={rc}")
        time.sleep(4)
        say("\n== the Mac side is killed (SIGKILL) while po_snd captures")
        peer.proc.kill()
        peer.proc.wait()
        text = ""
        for _ in range(30):
            time.sleep(1)
            rc, text = snd_check.guest(f"cat {gdir}/replay.txt")
            if "po_snd capture " in text:
                break
        say(text)
        m = re.search(r"overruns=(\d+) reads=(\d+) read_sizes=(\d+) .* rc=(\d+)", text)
        check("po_snd finished its capture with no read error (rc=0)", m is not None and m.group(4) == "0")
        check("no capture overrun", m is not None and m.group(1) == "0", f"overruns={m.group(1)}" if m else "no line")
        check("the reads came in at least 4 sizes", m is not None and int(m.group(3)) >= 4,
              f"reads={m.group(2)} read_sizes={m.group(3)}" if m else "")
        check("the capture came back to the Mac", snd_check.pull(f"{gdir}/replay.wav", local))
    finally:
        peer.stop()
        peer.report()
        snd_check.guest(f"rm -rf {gdir}")
    if not local.exists():
        return
    with wave.open(str(local), "rb") as w:
        raw = w.readframes(w.getnframes())
    x = [int.from_bytes(raw[i:i + 2], "little", signed=True) for i in range(0, len(raw), 2)]
    period, run = 480, 4800
    say(f"\n== the capture: {len(x)} samples, peak {max(abs(v) for v in x)} (the clip's peak is 8000), "
        f"sha256 {snd_check.sha(local)}")
    eq = [False] * period + [x[m] == x[m - period] for m in range(period, len(x))]
    start, streak = -1, 0
    for m in range(len(x)):
        streak = streak + 1 if eq[m] else 0
        if streak == run:
            start = m - run + 1
            break
    check(f"a run of {run} samples each equal to the one {period} before it", start >= 0,
          f"starts at sample {start}" if start >= 0 else "none")
    if start < 0:
        return
    blocks = moved = 0
    for b in range(start, len(x) - period + 1, period):
        best = max(range(period - 10, period + 11), key=lambda lag: (sum(1 for k in range(b, b + period)
                                                                         if x[k] == x[k - lag]), lag == period))
        blocks += 1
        moved += best != period
    check(f"no skip to the end: in every {period}-sample block the best-matching lag is {period}",
          blocks >= 10 and moved == 0, f"{blocks} blocks, {moved} with another lag")
    diffs = [x[m] - x[m - period] for m in range(start, len(x)) if not eq[m]]
    after = len(x) - start
    check(f"samples that differ from the one {period} before: off by 1 at most, under 1%",
          all(abs(d) <= 1 for d in diffs) and len(diffs) * 100 < after,
          f"{len(diffs)} of {after}, largest difference {max((abs(d) for d in diffs), default=0)}")
    first = x[start:start + period]
    drift = sum(1 for m in range(start, len(x)) if x[m] != first[(m - start) % period])
    say(f"for the record: {drift} of {after} samples differ from the loop's first cycle (by 1 at most: "
        f"{all(abs(x[m] - first[(m - start) % period]) <= 1 for m in range(start, len(x)))})")
    ctrl = sum(1 for m in range(period, start - period) if eq[m])
    span = max(0, start - 2 * period)
    check(f"negative control: before the loss, under 1% of samples equal the one {period} before",
          span > 0 and ctrl * 100 < span, f"{ctrl} of {span}")
    dest = OUT / f"replay-capture-{tag}.wav"
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "wb") as f:
        f.write(local.read_bytes())
    say(f"capture kept as {dest.relative_to(ROOT)}")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("peer-loss", "iosnd-loss", "refuse", "handoff", "replay-capture"))
    ap.add_argument("--tag", required=True)
    ap.add_argument("--device", help="refuse: a valid name of a device that does not exist (hw:0,7)")
    ap.add_argument("--live", action="store_true", help="peer-loss: the Mac's microphone as the input (takes the lock)")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[a-z0-9-]+", a.tag):
        ap.error("bad --tag")
    if a.device and not re.fullmatch(r"(plug)?hw:0,[0-9]", a.device):
        ap.error("bad --device")
    if a.live and a.mode != "peer-loss":
        ap.error("--live goes with peer-loss")
    log = OUT / f"loss-{a.mode}{'-live' if a.live else ''}-{a.tag}.log"
    if os.path.lexists(log):
        print(f"snd_loss: {log.relative_to(ROOT)} exists; evidence is never overwritten (use a new --tag)")
        return 2
    PRIV.mkdir(parents=True, exist_ok=True)
    PRIV.chmod(0o700)
    clip = PRIV / "siren-loop-180s.wav"
    siren_loop(clip)
    say(f"# test: tests/target/snd_loss.py on the host (Mac)  mode: {a.mode}  tag: {a.tag}")
    say(f"# started: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    say(f"# commit: {harness.git('rev-parse', '--short', 'HEAD')} (code under test {harness.code_state()})")
    for line in harness.qemu_header().splitlines():
        say(line.replace(str(snd_check.guest_dir()) + "/", ""))
    say(f"# run: python3 -I tests/target/snd_loss.py {' '.join(argv)}")
    rc_line = len(LINES)
    rc, out = snd_check.guest("python3 -c 'import hashlib;print(hashlib.sha256(open(\"/proc/boot/mic\",\"rb\").read())"
                              ".hexdigest())'")
    say(f"# guest /proc/boot/mic sha256 {out.strip().splitlines()[-1] if rc == 0 and out.strip() else 'unknown'}")
    if a.mode == "peer-loss" and a.live:
        say(f"# Mac side: host/qemu_dbus_audio.py --mic {snd_check.MIC!r} (room sound, LIVE); no speaker")
    elif a.mode not in ("refuse", "replay-capture"):
        say(f"# Mac side: host/qemu_dbus_audio.py --in-wav (the siren clip {live.SIREN.name} x60, sha256 "
            f"{snd_check.sha(clip)}); no speaker, no microphone")
    for f in ("src/mic/main.cpp", "src/common/repeat.h", "src/qnx/snd.cpp", "host/qemu_dbus_audio.py"):
        say(f"# {f} sha256 {snd_check.sha(ROOT / f)}")
    stream = live.Stream()
    stream.start()
    completed = False
    try:
        say("\n== the stack")
        rc, out = snd_check.guest(f"{P} doctor")
        say(out)
        check("pullctl doctor exits 0", rc == 0, f"rc={rc}")
        time.sleep(2)
        check("the state stream answers", not stream.error and stream.last_seq() >= 0, stream.error or "")
        source("none")
        {"peer-loss": lambda: peer_loss(stream, clip, a.live), "iosnd-loss": lambda: iosnd_loss(stream, clip),
         "refuse": lambda: refuse(stream, a.device), "handoff": lambda: handoff(stream, clip),
         "replay-capture": lambda: replay_capture(a.tag)}[a.mode]()
        completed = True
    except BaseException as e:  # noqa: BLE001 - recorded as a failure
        check("the run completed", False, f"{type(e).__name__}: {e}")
    finally:
        say("\n== put back")
        try:
            rc, out = source("none")
            check("put back: source none (rc=0)", rc == 0, f"rc={rc}")
        except Exception as e:  # noqa: BLE001
            check("put back: source none", False, type(e).__name__)
    ok = BAD == 0 and completed
    say(f"\nVERDICT {'PASS' if ok else 'FAIL'} ({BAD} failed checks)")
    LINES.insert(rc_line, f"# rc: {0 if ok else 1}")
    snd_check.write_new(log, "\n".join(LINES) + "\n")
    print(f"log: {log.relative_to(ROOT)}")
    return 0 if ok else 1


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main(sys.argv[1:]))
