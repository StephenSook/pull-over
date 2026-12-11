#!/usr/bin/env python3
"""The stereo's speaker on the Mac (spike S1 fail path; see docs/spikes/S1.md).

The guest's `tunes` process sends what it plays as 16 kHz mono PCM16 over TCP. This
records it to a WAV, prints its level, and can also play it through ffplay:

  python3 -I host/sink.py --wav .private/sink.wav [--play] [--port 7071] [--seconds 30]

Wire format: 8 bytes "POPCM001", 1 byte source, then raw s16le samples.
"""
from __future__ import annotations

import argparse
import math
import socket
import subprocess
import sys
import time
import wave
from array import array

RATE = 16000


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", required=True)
    ap.add_argument("--play", action="store_true")
    ap.add_argument("--port", type=int, default=7071)
    ap.add_argument("--seconds", type=float, default=30.0)
    a = ap.parse_args(argv)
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
    if a.play:
        player = subprocess.Popen(["ffplay", "-loglevel", "error", "-nodisp", "-autoexit", "-f", "s16le",
                                   "-ar", str(RATE), "-ch_layout", "mono", "-"], stdin=subprocess.PIPE)
    data = bytearray()
    end = time.monotonic() + a.seconds
    conn.settimeout(1.0)
    while time.monotonic() < end:
        try:
            b = conn.recv(4096)
        except socket.timeout:
            continue
        if not b:
            break
        data += b
        if player:
            player.stdin.write(b)
    conn.close()
    if player:
        player.stdin.close()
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
    return 0 if s else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
