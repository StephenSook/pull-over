#!/usr/bin/env python3
"""Loss and refusal checks for mic's io-snd source, in the sound guest. No speaker, no microphone.

  python3 -I tests/target/snd_loss.py peer-loss  --tag T
  python3 -I tests/target/snd_loss.py iosnd-loss --tag T
  python3 -I tests/target/snd_loss.py refuse     --tag T [--device hw:0,N]

The guest is the one .private/guest.env names (see tests/target/snd_check.py). Writes
evidence/io-snd/loss-<mode>-<T>.log as a new file. Exit 0 only when every check passes. The
Mac side (host/qemu_dbus_audio.py --in-wav) feeds the card the held-out siren clip, looped
to 180 s (a recorded clip, so it never repeats itself within mic's 256 ms history); no
speaker and no microphone are used, so the Mac audio lock is not needed.

peer-loss   The Mac side dies (SIGKILL) while mic captures from the card. QEMU v11.1.4
            audio/dbusaudio.c dbus_read then hands the guest its last input buffer again and
            again. Wanted: the stream shows NO_SOUND within 8 s of the kill and nothing else
            for the next 12 s, and no SIREN is raised after the first NO_SOUND. Red: a mic
            without the repeat check keeps judging the looped buffer.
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


def peer_loss(stream: live.Stream, clip: Path) -> None:
    peer = snd_check.Peer(["--in-wav", str(clip)])
    try:
        check("the Mac side connected to QEMU's sound card", peer.ready.wait(30) and peer.proc.poll() is None)
        s0 = stream.last_seq()
        rc, out = source("snd")
        check("pullctl source snd is accepted", rc == 0 and " rc=0 " in out, f"rc={rc}")
        first = live_input(stream, s0, ("REPLAY",))
        check("the stream judges the card's input (source REPLAY, LISTENING or SIREN)", first is not None,
              f"seq={first['seq']} state={first['state']}" if first else "none within 30 s")
        time.sleep(6)
        k0 = stream.last_seq()
        before = stream.between(k0 - 1, k0)
        say(f"\n== the Mac side is killed (SIGKILL) at stream seq {k0}; state then "
            f"{before[-1]['state'] if before else '?'} source {before[-1]['source'] if before else '?'}")
        peer.proc.kill()
        peer.proc.wait()
        nos = stream.wait_for(lambda s: s["state"] == "NO_SOUND", k0, 8)
        check("the stream shows NO_SOUND within 8 s of the kill", nos is not None,
              f"seq={nos['seq']} source={nos['source']}" if nos else "none")
        time.sleep(12)
        k1 = stream.last_seq()
        after = stream.between(nos["seq"] if nos else k0, k1)
        other = [s for s in after if s["state"] != "NO_SOUND"]
        say(f"stream objects after {'the first NO_SOUND' if nos else 'the kill'}: {len(after)}; states "
            f"{sorted({s['state'] for s in after})}; sources {sorted({s['source'] for s in after})}")
        check("it stays NO_SOUND for the next 12 s (no judgment of the looped buffer)", nos is not None and not other,
              f"{len(other)} other objects" + (f", first seq {other[0]['seq']} {other[0]['state']}" if other else ""))
        all_after = stream.between(k0, k1)
        r = live.raises(all_after, before[-1] if before else None)
        late = [s for s in r if nos is None or s["seq"] > nos["seq"]]
        check("no SIREN raised after the input was lost", not late,
              f"{len(late)} raised" + (f" at seq {[s['seq'] for s in late]}" if late else ""))
        mic_lines()
    finally:
        peer.stop()
        peer.report()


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
        peer.stop()
        peer.report()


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


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("peer-loss", "iosnd-loss", "refuse"))
    ap.add_argument("--tag", required=True)
    ap.add_argument("--device", help="refuse: a valid name of a device that does not exist (hw:0,7)")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[a-z0-9-]+", a.tag):
        ap.error("bad --tag")
    if a.device and not re.fullmatch(r"(plug)?hw:0,[0-9]", a.device):
        ap.error("bad --device")
    log = OUT / f"loss-{a.mode}-{a.tag}.log"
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
    if a.mode != "refuse":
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
        {"peer-loss": lambda: peer_loss(stream, clip), "iosnd-loss": lambda: iosnd_loss(stream, clip),
         "refuse": lambda: refuse(stream, a.device)}[a.mode]()
        completed = True
    except BaseException as e:  # noqa: BLE001 - recorded as a failure
        check("the run completed", False, f"{type(e).__name__}: {e}")
    finally:
        say("\n== put back")
        try:
            source("none")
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
