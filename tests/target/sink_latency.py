#!/usr/bin/env python3
"""How late does the Mac speaker play what the guest's stereo sends? (rig check, Mac only)

  python3 -I tests/target/sink_latency.py [--sink host/sink.py] [--max-delay 1.0]

Plays 10 short 1 kHz clicks at uneven times (CLICKS) through `--sink` (default host/sink.py,
the stereo stand-in that tests/target/live.py uses) from a stand-in for tunes that sends 64 ms
blocks at real time, records the room with host/mic16k.swift, and finds the one delay (0 to
8 s, in 10 ms steps) at which the clicks heard line up with the clicks sent. The uneven spacing
makes that delay unique, and a stray sound in the room cannot move it. The delay includes the
microphone's own. Only the Mac is involved (no guest, no QNX part). The speaker is unmuted for
the run and its mute is put back after. The caller holds the shared Mac audio lock.

Exit 0 when all 10 clicks were heard at that one delay and it is at most --max-delay seconds
(the listener finds the stereo's delay only within about 2 s), 1 otherwise.
"""
from __future__ import annotations

import argparse
import math
import os
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))
import framed_send  # noqa: E402  (builds mic16k)
import macaudio  # noqa: E402

RATE = 16000
BLOCK = 1024
SPEAKER = "MacBook Pro Speakers"
MIC = "MacBook Pro Microphone"
PORT = 7099


CLICKS = (0.0, 1.0, 2.3, 3.1, 4.7, 5.6, 7.0, 7.9, 9.4, 10.2)  # seconds into the stream
LENGTH = 11  # seconds of stream


def click_stream() -> bytes:
    """Silence with a 20 ms 1 kHz burst (-12 dBFS) at each time in CLICKS."""
    n = LENGTH * RATE
    out = [0] * n
    for t in CLICKS:
        start = round(t * RATE)
        for i in range(RATE // 50):
            out[start + i] = round(8192 * math.sin(2 * math.pi * 1000 * i / RATE))
    return struct.pack(f"<{n}h", *out)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sink", default=str(ROOT / "host" / "sink.py"))
    ap.add_argument("--max-delay", type=float, default=1.0)
    a = ap.parse_args(argv)
    pcm = click_stream()
    spk = macaudio.coreaudio_device(SPEAKER)
    was_muted = macaudio.output_mute(spk)
    mic = subprocess.Popen([str(framed_send.mic16k()), MIC], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    got = bytearray()
    starts: list[float] = []  # earliest wall time the first mic sample can have been captured

    def read() -> None:
        while True:
            b = os.read(mic.stdout.fileno(), 65536)
            if not b:
                return
            got.extend(b)
            starts.append(time.monotonic() - len(got) / 2 / RATE)

    threading.Thread(target=read, daemon=True).start()
    sink = subprocess.Popen([sys.executable, "-I", a.sink, "--wav", os.devnull, "--play", "--device", SPEAKER,
                             "--port", str(PORT), "--seconds", str(LENGTH + 5)], stdout=subprocess.PIPE, text=True)
    t0 = 0.0
    try:
        macaudio.output_mute(spk, False)
        while "waiting for the guest" not in (sink.stdout.readline() or "waiting for the guest"):
            pass
        time.sleep(1.0)
        with socket.create_connection(("127.0.0.1", PORT)) as s:
            s.sendall(b"POPCM001\x01")
            t0 = time.monotonic()
            for k in range(len(pcm) // (2 * BLOCK)):
                delay = t0 + k * BLOCK / RATE - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                s.sendall(pcm[k * 2 * BLOCK:(k + 1) * 2 * BLOCK])
        sink.communicate(timeout=30)
        time.sleep(1.0)
    finally:
        mic.terminate()
        mic.wait()
        macaudio.output_mute(spk, was_muted)
    print(f"speaker mute put back: mute={int(macaudio.output_mute(spk))}")
    t_first = min(starts)
    n = len(got) // 2
    x = struct.unpack(f"<{n}h", bytes(got[: n * 2]))
    # The click's 1 kHz power in 10 ms frames (Goertzel). A frame is loud when it is 30 times
    # the recording's median 1 kHz power.
    frame = RATE // 100
    coeff = 2 * math.cos(2 * math.pi * 1000 / RATE)
    power = []
    for f in range(n // frame):
        s1 = s2 = 0.0
        for v in x[f * frame:(f + 1) * frame]:
            s1, s2 = v + coeff * s1 - s2, s1
        power.append(s1 * s1 + s2 * s2 - coeff * s1 * s2)
    floor = sorted(power)[len(power) // 2] if power else 0.0
    loud = [p > 30 * floor and p > 1e6 for p in power]
    # Frame of the recording at which click c was sent (the stream's sample s is due at
    # t0 + s / RATE: it is sent paced to that).
    sent = [round((t0 + t - t_first) * 100) for t in CLICKS]

    def heard(c: int, lag: int) -> bool:
        return any(0 <= f < len(loud) and loud[f] for f in range(sent[c] + lag - 2, sent[c] + lag + 3))

    best_lag, best = 0, -1
    for lag in range(0, 801):
        score = sum(heard(c, lag) for c in range(len(CLICKS)))
        if score > best:
            best_lag, best = lag, score
    onsets = sum(1 for f in range(1, len(loud)) if loud[f] and not loud[f - 1])
    print(f"sink {a.sink}: clicks sent {len(CLICKS)}, loud onsets in the recording {onsets}")
    print(f"clicks heard at the best delay: {best} of {len(CLICKS)}; that delay: {best_lag / 100:.2f} s after sending")
    ok = best == len(CLICKS) and best_lag / 100 <= a.max_delay
    print(f"{'PASS' if ok else 'FAIL'}: all clicks heard at one delay of at most {a.max_delay:.2f} s")
    return 0 if ok else 1



if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
