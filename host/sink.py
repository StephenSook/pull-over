#!/usr/bin/env python3
"""The stereo's speaker on the Mac (spike S1 fail path; see docs/spikes/S1.md).

The guest's `tunes` process sends what it plays as 16 kHz mono PCM16 over TCP. This
records it to a WAV, prints its level, and can also play it through ffplay:

  python3 -I host/sink.py --wav .private/sink.wav [--play] [--port 7071] [--seconds 30]
  python3 -I host/sink.py --wav .private/sink.wav --play --device "MacBook Pro Speakers" --port 7073

--play alone plays through the Mac's default output (ffplay). --device plays through the
named CoreAudio output with ffmpeg's audiotoolbox device, so a headset that is the default
output does not take the sound away from the cabin (Mac only, host/macaudio.py).

Wire format: 8 bytes "POPCM001", 1 byte source, then raw s16le samples.

The player's input pipe is unbuffered, so the speaker plays each block as it arrives (about
0.25 s after tunes sends it, measured on this Mac). A buffered pipe held 128 KiB before
passing anything on (Python 3.14's default buffer, 4.1 s of this audio), so the song left the
speaker more than 4 s after the guest's reference copy of it.
"""
from __future__ import annotations

import argparse
import math
import signal
import socket
import subprocess
import sys
import time
import wave
from array import array
from pathlib import Path

RATE = 16000


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", required=True)
    ap.add_argument("--play", action="store_true")
    ap.add_argument("--port", type=int, default=7071)
    ap.add_argument("--seconds", type=float, default=30.0)
    ap.add_argument("--device", help="with --play: the CoreAudio output to play through, by exact name")
    a = ap.parse_args(argv)
    if a.device and not a.play:
        ap.error("--device needs --play")
    out_index = None
    if a.device:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import macaudio

        try:
            out_index = macaudio.output_index(a.device)
        except (LookupError, OSError, subprocess.SubprocessError) as e:
            print(f"sink: {e}")
            return 2
        print(f"sink: output device={a.device!r} (audiotoolbox index {out_index})", flush=True)
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", a.port))
    srv.listen(1)
    srv.settimeout(a.seconds)
    print(f"sink: waiting for the guest on 127.0.0.1:{a.port} (guest dials 10.0.2.2:{a.port})", flush=True)
    conn, _ = srv.accept()
    head = conn.recv(9, socket.MSG_WAITALL)
    if head[:8] != b"POPCM001":
        print("sink: bad header")
        return 2
    player = None
    if a.play and out_index is not None:
        player = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "s16le", "-ar", str(RATE),
                                   "-ch_layout", "mono", "-i", "-", "-f", "audiotoolbox",
                                   "-audio_device_index", str(out_index), "-"], stdin=subprocess.PIPE, bufsize=0)
    elif a.play:
        player = subprocess.Popen(["ffplay", "-loglevel", "error", "-nodisp", "-autoexit", "-f", "s16le",
                                   "-ar", str(RATE), "-ch_layout", "mono", "-"], stdin=subprocess.PIPE, bufsize=0)
    data = bytearray()
    end = time.monotonic() + a.seconds
    conn.settimeout(1.0)
    stop = []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(1))  # still write the WAV when stopped
    while time.monotonic() < end and not stop:
        try:
            b = conn.recv(4096)
        except socket.timeout:
            continue
        if not b:
            break
        data += b
        if player and player.poll() is None:
            try:
                # An unbuffered pipe can take part of a write (a signal mid-write): send the rest.
                view = memoryview(b)
                while view:
                    n = player.stdin.write(view)
                    if not n:
                        raise BrokenPipeError("the player took no bytes")
                    view = view[n:]
            except BrokenPipeError:
                pass  # the player has died; its exit status is reported below
    conn.close()
    prc = None
    if player:
        try:
            player.stdin.close()
        except BrokenPipeError:
            pass
        try:
            prc = player.wait(timeout=30)
        except subprocess.TimeoutExpired:
            player.kill()
            prc = player.wait()
    data = data[: len(data) // 2 * 2]
    with wave.open(a.wav, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(data))
    s = array("h", bytes(data))
    rms = math.sqrt(sum(x * x for x in s) / len(s)) if s else 0.0
    dbfs = 20 * math.log10(rms / 32768) if rms > 0 else float("-inf")
    print(f"sink: {len(s)} samples ({len(s) / RATE:.1f} s) written to {a.wav}; RMS {dbfs:.1f} dBFS", flush=True)
    if player:
        print(f"sink: player exit status {prc}", flush=True)
    return 0 if s and prc in (None, 0) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
