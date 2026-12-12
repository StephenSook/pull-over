#!/usr/bin/env python3
"""QNX's own sound stack (io-snd) in the sound guest: its devices, a tone out, the microphone in.

  python3 -I tests/target/snd_check.py devices  --tag T
  python3 -I tests/target/snd_check.py digital  --tag T [--unpaced]
  python3 -I tests/target/snd_check.py acoustic --tag T [--muted]

The guest is the one .private/guest.env names, booted from an image built with
tools/build_ifs_po.py --sound, with QEMU's virtio sound card on QEMU's D-Bus audio backend
(docs/lanes/po-snd.md has the flags). host/qemu_dbus_audio.py connects that card to the Mac.
Writes evidence/io-snd/snd-<mode>-<T>.log. Exit 0 only when every check passes.

devices   SLM's po-io-snd component started io-snd from the boot image; the card's playback
          and capture devices are listed (/dev/snd, aplay -l, arecord -l); pullctl doctor
          passes. Red run: the same image booted without -device virtio-sound-pci.
digital   No speaker or microphone. The Mac side feeds the card a 700 Hz clip and saves what
          the card plays. In QNX, tests/target/po_snd (our own libasound code,
          src/qnx/snd.cpp) plays a 1000 Hz tone through io-snd and captures 10 s through
          io-snd. Checked: the saved playback holds 1000 Hz and not 700 Hz; the capture holds
          700 Hz and not 1000 Hz; the capture's 64 ms block count matches its 10 s window.
          --unpaced (red run): the Mac side hands the clip out as fast as QEMU asks, so the
          guest records more audio than the time that passed and the count check fails.
acoustic  The Mac's speaker and microphone, by name, through the air. Takes the Mac audio lock
          (~/dev/_locks/mac-audio) and unmutes the speaker only while it runs, then mutes it
          again. (a) QNX plays 1000 Hz through io-snd to the speaker while QNX captures from the
          microphone through io-snd: the capture must hold 1000 Hz. (b) The Mac plays 700 Hz
          from the same speaker while QNX captures: the capture must hold 700 Hz, with a block
          count that matches the window. Each capture is checked in the 1 s that starts 2.5 s
          in, while its tone plays. --muted (red run): the speaker stays muted, so neither tone
          reaches the microphone and both tone checks fail.

Counts and frequencies only. No io-snd timing figures (QNX licence 4.6(i)). The captured
room audio stays in .private/snd/ (gitignored); the log names its SHA-256. In the guest each
run works in a new private folder (tempfile.mkdtemp, mode 0700) and po_snd writes its captures
as new files, never through a symlink. A log is written as a new file: a tag that already has
a log is refused before anything runs.
"""
from __future__ import annotations

import argparse
import hashlib
import math
import os
import re
import struct
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
sys.path.insert(0, str(ROOT / "host"))
import run as harness  # noqa: E402

SPEAKER = "MacBook Pro Speakers"
MIC = "MacBook Pro Microphone"
PRIV = ROOT / ".private" / "snd"
OUT = ROOT / "evidence" / "io-snd"
LOCK = Path.home() / "dev" / "_locks" / "mac-audio"
GDIR = ""  # the run's private folder in the guest (make_guest_dir)
WINDOW_S = 10
TONE_AT = 2.5  # acoustic: the second of each capture that is checked for its tone
LINES: list[str] = []
BAD = 0


def say(text: str = "") -> None:
    # Local paths stay out of the log: the repo's and the guest folder's prefixes are cut.
    text = harness.redact(text).replace(str(ROOT) + "/", "").replace(str(guest_dir()), "<guest>")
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


def guest_dir() -> Path:
    env = (ROOT / ".private" / "guest.env").read_text()
    sock = next(line.split("=", 1)[1].strip().strip('"') for line in env.splitlines()
                if line.startswith("export QNX_GUEST_SOCK="))
    return Path(sock).parent


def make_guest_dir() -> str:
    """A new folder only this run uses, in the guest (mode 0700), so no file another user
    placed there (a symlink, say) can catch a capture."""
    rc, out = guest("python3 -c 'import tempfile; print(tempfile.mkdtemp(prefix=\"po-snd-\", dir=\"/tmp\"))'")
    d = out.strip().splitlines()[-1] if rc == 0 and out.strip() else ""
    if not re.fullmatch(r"/tmp/po-snd-[A-Za-z0-9_]+", d):
        raise RuntimeError(f"no private folder in the guest (rc={rc})")
    return d


def write_new(path: Path, text: str) -> None:
    """Evidence is written once: a new file, never through a symlink, never over an old log."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "w") as f:
        f.write(text)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tone(path: Path, freq: float, seconds: float, amp: float = 0.3) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        n = int(seconds * 16000)
        w.writeframes(b"".join(struct.pack("<h", int(amp * 32767 * math.sin(2 * math.pi * freq * i / 16000)))
                               for i in range(n)))


def tone_check(path: Path, freq: int, start: float | None = None) -> bool:
    """host/tone_check.py: the loudest 1 s window, or the 1 s that starts at `start` when given."""
    window = ["--start", str(start), "--seconds", "1", "--fixed"] if start is not None else []
    p = subprocess.run([sys.executable, "-I", str(ROOT / "host" / "tone_check.py"), str(path), "--freq", str(freq),
                        *window],
                       capture_output=True, text=True)
    say(p.stdout.strip().replace(str(ROOT) + "/", ""))
    return p.returncode == 0


class Peer:
    """host/qemu_dbus_audio.py: the virtio card's input and output on the Mac side."""

    def __init__(self, args: list[str]) -> None:
        qmp = guest_dir() / "qmp.sock"
        self.proc = subprocess.Popen([sys.executable, "-I", str(ROOT / "host" / "qemu_dbus_audio.py"),
                                      "--qmp", str(qmp), *args],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.lines: list[str] = []
        self.ready = threading.Event()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self.proc.stdout
        for line in self.proc.stdout:
            line = line.rstrip("\n")
            self.lines.append(line)
            if "RegisterOutListener ok" in line:
                self.ready.set()
        self.ready.set()

    def stop(self) -> int:
        if self.proc.poll() is None:
            self.proc.terminate()
        try:
            return self.proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            return self.proc.wait()

    def report(self) -> None:
        """Every line but the once-a-second count lines, then the last count line."""
        def is_count(line: str) -> bool:
            words = line.split()
            return len(words) > 1 and "=" in words[1]

        counts = [line for line in self.lines if line.startswith("dbus-audio: ") and is_count(line)]
        for line in self.lines:
            if not is_count(line):
                say(f"host: {line}")
        if counts:
            say(f"host: {counts[-1]}")


def po_snd_sha() -> str:
    """The boot image's /proc/boot/po_snd, by its SHA-256 (python3 in the guest)."""
    rc, out = guest("python3 -c 'import hashlib;print(hashlib.sha256(open(\"/proc/boot/po_snd\",\"rb\").read()).hexdigest())'")
    if rc != 0:
        raise RuntimeError("no /proc/boot/po_snd: boot an image built with tools/build_ifs_po.py --sound")
    return out.strip().splitlines()[-1]


def pull(remote: str, local: Path) -> bool:
    if local.exists():
        local.unlink()
    p = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "guest.py"), "pull", remote, str(local)],
                       cwd=ROOT, capture_output=True, text=True, timeout=300)
    return p.returncode == 0 and local.exists()


def capture_counts(text: str) -> tuple[int, int] | None:
    m = re.search(r"po_snd capture .*\bblocks=(\d+) window_blocks=(\d+)", text)
    return (int(m.group(1)), int(m.group(2))) if m else None


def devices() -> None:
    say("\n== the sound stack, as the boot image's SLM started it")
    rc, out = guest("/proc/boot/pullctl doctor")
    say(out)
    check("pullctl doctor exits 0 (the warning path is up)", rc == 0, f"rc={rc}")
    rc, out = guest("ls /proc/boot | grep -E '^(io-snd|io-snd-run.sh|io-snd-virtio.conf|libasound.so.5|libpci.so|"
                    "snd-swmix.so|sndrv-ctrl-virtio_snd.so|virtio-snd-LICENSE|virtio-snd-NOTICE|aplay|arecord)$'")
    say(out)
    rc, out = guest("sudo -n pidin arg | grep -E 'io-snd' | grep -v grep")
    say(out)
    snd = [line for line in out.splitlines() if "/proc/boot/io-snd -c /proc/boot/io-snd-virtio.conf" in line]
    run = [line for line in out.splitlines() if "/proc/boot/io-snd-run.sh" in line]
    check("io-snd runs from the boot image with our config, under SLM's wrapper (io-snd-run.sh)",
          bool(snd) and bool(run), f"io-snd {len(snd)}, wrapper {len(run)}")
    rc, out = guest("sudo -n slog2info 2>/dev/null | grep -E \"Component 'po-io-snd'|io-snd-run\" "
                    "| sed -E 's/^[A-Z][a-z]{2} [0-9]+ [0-9:.]+ +//' | sort | uniq -c")
    say("SLM's log lines for po-io-snd, counted (time stamps removed):")
    say(out)
    check("SLM did not give up on po-io-snd (no 'Mark inactive')", "Mark inactive" not in out)
    rc, out = guest("ls -l /dev/snd")
    say(out)
    check("the card's playback and capture devices are listed (/dev/snd/pcmC0D0p, /dev/snd/pcmC0D1c)",
          rc == 0 and "pcmC0D0p" in out and "pcmC0D1c" in out)
    rc, out = guest("/proc/boot/aplay -l; /proc/boot/arecord -l")
    say(out)
    check("aplay -l and arecord -l list card 0 with a playback and a capture device",
          out.count("card 0:") >= 2)


def digital(a: argparse.Namespace) -> None:
    clip = PRIV / f"in700-{a.tag}.wav"
    tone(clip, 700, 30)
    out_wav = PRIV / f"digital-out-{a.tag}.wav"
    out_wav.unlink(missing_ok=True)  # the Mac side only writes a new file
    cap = PRIV / f"digital-cap-{a.tag}.wav"
    say(f"# Mac side: host/qemu_dbus_audio.py --in-wav (700 Hz, 30 s, sha256 {sha(clip)}) --out-wav"
        f"{' --unpaced' if a.unpaced else ''}; no speaker, no microphone")
    say(f"# QNX side: /proc/boot/po_snd from the boot image, sha256 {po_snd_sha()}")
    peer = Peer(["--in-wav", str(clip), "--out-wav", str(out_wav)] + (["--unpaced"] if a.unpaced else []))
    try:
        check("the Mac side connected to QEMU's sound card", peer.ready.wait(20) and peer.proc.poll() is None)
        say("\n== QNX plays 1000 Hz through io-snd (plughw:0,0)")
        rc, out = guest("/proc/boot/po_snd play plughw:0,0 1000 3", timeout=60)
        say(out)
        check("po_snd play exits 0", rc == 0, f"rc={rc}")
        say(f"\n== QNX captures {WINDOW_S} s through io-snd (hw:0,1)")
        rc, out = guest(f"/proc/boot/po_snd capture hw:0,1 {WINDOW_S} {GDIR}/cap.wav", timeout=60)
        say(out)
        c = capture_counts(out)
        check(f"the capture's 64 ms block count matches its {WINDOW_S} s window (within 3)",
              rc == 0 and c is not None and abs(c[0] - c[1]) <= 3, f"blocks={c[0]} window_blocks={c[1]}" if c else "")
        pulled = pull(f"{GDIR}/cap.wav", cap)
        check("the capture came back to the Mac", pulled)
    finally:
        prc = peer.stop()
        peer.report()
        say(f"host: qemu_dbus_audio.py exit status {prc}")
    say("\n== what the card played, as the Mac side saved it")
    say(f"saved playback sha256 {sha(out_wav) if out_wav.exists() else 'none'}")
    check("the playback holds the 1000 Hz tone QNX played", out_wav.exists() and tone_check(out_wav, 1000))
    check("the playback does not hold 700 Hz (negative control)", out_wav.exists() and not tone_check(out_wav, 700))
    say("\n== what QNX captured")
    say(f"capture sha256 {sha(cap) if cap.exists() else 'none'}")
    check("the capture holds the 700 Hz clip the Mac side fed the card", cap.exists() and tone_check(cap, 700))
    check("the capture does not hold 1000 Hz (negative control)", cap.exists() and not tone_check(cap, 1000))


def take_lock(what: str = "tests/target/snd_check.py acoustic") -> None:
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    LOCK.mkdir()  # fails if another lane holds it
    (LOCK / "owner").write_text(f"PO-SND {what} {time.strftime('%Y-%m-%d %H:%M:%S %Z')}\n")


def drop_lock() -> None:
    (LOCK / "owner").unlink(missing_ok=True)
    LOCK.rmdir()


def acoustic(a: argparse.Namespace) -> None:
    import macaudio

    spk = macaudio.coreaudio_device(SPEAKER)
    index = macaudio.output_index(SPEAKER)
    macaudio.input_spec(MIC)
    was_muted = macaudio.output_mute(spk)
    say(f"# speaker {SPEAKER!r} (CoreAudio, by name), microphone {MIC!r} (host/mic16k.swift, by name)")
    say(f"# speaker before the run: mute={int(was_muted)} volume_scalar={macaudio.output_volume(spk):.3f}")
    say(f"# QNX side: /proc/boot/po_snd from the boot image, sha256 {po_snd_sha()}")
    cap_a = PRIV / f"acoustic-qnx-tone-{a.tag}.wav"
    cap_b = PRIV / f"acoustic-mac-tone-{a.tag}.wav"
    take_lock()
    say("Mac audio lock taken")
    peer = None
    try:
        macaudio.output_mute(spk, a.muted)
        say(f"speaker for the run: mute={int(macaudio.output_mute(spk))}{' (red run: kept muted)' if a.muted else ''}")
        peer = Peer(["--mic", MIC, "--speaker", SPEAKER])
        check("the Mac side connected to QEMU's sound card", peer.ready.wait(30) and peer.proc.poll() is None)
        time.sleep(2)
        say("\n== (a) QNX plays 1000 Hz through io-snd to the speaker; QNX captures the microphone through io-snd")
        rc, out = guest(f"cd {GDIR} && /proc/boot/po_snd capture hw:0,1 8 cap-a.wav > cap-a.txt 2>&1 & sleep 2; "
                        f"/proc/boot/po_snd play plughw:0,0 1000 3; wait; cat {GDIR}/cap-a.txt", timeout=60)
        say(out)
        check("QNX played and captured (both po_snd lines rc=0)", out.count(" rc=0") >= 2)
        check("the capture came back to the Mac", pull(f"{GDIR}/cap-a.wav", cap_a))
        say(f"\n== (b) the Mac plays 700 Hz from the speaker; QNX captures {WINDOW_S} s of the microphone through io-snd")
        player = threading.Timer(2.0, lambda: subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=700:duration=3",
             "-f", "audiotoolbox", "-audio_device_index", str(index), "-"], capture_output=True))
        player.start()
        rc, out = guest(f"/proc/boot/po_snd capture hw:0,1 {WINDOW_S} {GDIR}/cap-b.wav", timeout=60)
        player.join()
        say(out)
        c = capture_counts(out)
        check(f"the microphone capture's 64 ms block count matches its {WINDOW_S} s window (within 3)",
              rc == 0 and c is not None and abs(c[0] - c[1]) <= 3, f"blocks={c[0]} window_blocks={c[1]}" if c else "")
        check("the capture came back to the Mac", pull(f"{GDIR}/cap-b.wav", cap_b))
    finally:
        try:
            macaudio.output_mute(spk, True)
            say(f"speaker muted after the run: mute={int(macaudio.output_mute(spk))}")
        except OSError as e:
            check("speaker muted after the run", False, str(e))
        if peer:
            prc = peer.stop()
            peer.report()
            say(f"host: qemu_dbus_audio.py exit status {prc}")
            mic_bytes = re.findall(r"\bmic_bytes=(\d+)", " ".join(peer.lines))
            check("the Mac microphone delivered audio (no permission prompt held it)",
                  bool(mic_bytes) and int(mic_bytes[-1]) > 0, f"mic_bytes={mic_bytes[-1] if mic_bytes else 0}")
        drop_lock()
        say("Mac audio lock released")
    # Room audio is checked in the 1 s that starts at TONE_AT, while the tone plays (it starts
    # about 2 s into each capture and lasts 3 s), not in the capture's loudest second: the first run
    # (evidence/io-snd/snd-acoustic-air.log) failed because its loudest second was a burst of
    # room sound near the start, with the tone itself clear from about 2.3 s to 4.1 s.
    say(f"\n== (a) QNX's tone, heard by the microphone, captured in QNX (checked from {TONE_AT} s, for 1 s)")
    say(f"capture sha256 {sha(cap_a) if cap_a.exists() else 'none'} (room audio, kept in .private/snd/)")
    check("the capture holds the 1000 Hz tone QNX played through the speaker",
          cap_a.exists() and tone_check(cap_a, 1000, TONE_AT))
    check("the same second does not hold 700 Hz (negative control)", cap_a.exists() and not tone_check(cap_a, 700, TONE_AT))
    say(f"\n== (b) the Mac's tone, heard by the microphone, captured in QNX (checked from {TONE_AT} s, for 1 s)")
    say(f"capture sha256 {sha(cap_b) if cap_b.exists() else 'none'} (room audio, kept in .private/snd/)")
    check("the capture holds the 700 Hz tone the Mac played", cap_b.exists() and tone_check(cap_b, 700, TONE_AT))
    check("the same second does not hold 1000 Hz (negative control)",
          cap_b.exists() and not tone_check(cap_b, 1000, TONE_AT))


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("devices", "digital", "acoustic"))
    ap.add_argument("--tag", required=True)
    ap.add_argument("--unpaced", action="store_true", help="digital red run: QEMU's own unpaced input")
    ap.add_argument("--muted", action="store_true", help="acoustic red run: the speaker stays muted")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[a-z0-9-]+", a.tag):
        ap.error("bad --tag")
    PRIV.mkdir(parents=True, exist_ok=True)
    PRIV.chmod(0o700)
    OUT.mkdir(parents=True, exist_ok=True)
    log = OUT / f"snd-{a.mode}-{a.tag}.log"
    if os.path.lexists(log):
        print(f"snd_check: {log.relative_to(ROOT)} exists; evidence is never overwritten (use a new --tag)")
        return 2
    say(f"# test: tests/target/snd_check.py on the host (Mac)  mode: {a.mode}  tag: {a.tag}")
    say(f"# started: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    say(f"# commit: {harness.git('rev-parse', '--short', 'HEAD')} (code under test {harness.code_state()})")
    for line in harness.qemu_header().splitlines():
        say(line.replace(str(guest_dir()) + "/", ""))
    say(f"# run: python3 -I tests/target/snd_check.py {' '.join(argv)}")
    rc_line = len(LINES)
    for f in ("host/qemu_dbus_audio.py", "host/tone_check.py", "src/qnx/snd.cpp", "tests/target/po_snd.cpp"):
        say(f"# {f} sha256 {sha(ROOT / f)}")
    completed = False
    global GDIR
    try:
        GDIR = make_guest_dir()
        {"devices": lambda: devices(), "digital": lambda: digital(a), "acoustic": lambda: acoustic(a)}[a.mode]()
        completed = True
    except BaseException as e:  # noqa: BLE001 - recorded as a failure
        check("the run completed", False, f"{type(e).__name__}: {e}")
    finally:
        if GDIR:
            guest(f"rm -rf {GDIR}")
    ok = BAD == 0 and completed
    say(f"\nVERDICT {'PASS' if ok else 'FAIL'} ({BAD} failed checks)")
    LINES.insert(rc_line, f"# rc: {0 if ok else 1}")
    write_new(log, "\n".join(LINES) + "\n")
    print(f"log: {log.relative_to(ROOT)}")
    return 0 if ok else 1


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main(sys.argv[1:]))
