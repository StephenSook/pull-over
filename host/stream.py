#!/usr/bin/env python3
"""Microphone feed for the QNX guest over the network (spike S1 fail path; see docs/spikes/S1.md).

The guest has no audio driver, so this streams 16 kHz mono PCM16 to the guest's `mic`
process over TCP. `mic` connects out to the Mac (QEMU's host address is 10.0.2.2):

  python3 -I host/stream.py --wav clip.wav [--loop] [--port 7070]   labelled REPLAY
  python3 -I host/stream.py --mic "MacBook Pro Microphone" [--port 7070]
                                                                    labelled LIVE (needs ffmpeg
                                                                    and the macOS microphone
                                                                    permission, which only the
                                                                    Mac's owner can grant)
  then in the guest: pullctl source tcp 10.0.2.2:7070

Wire format: 8 bytes "POPCM001", 1 byte source (1 LIVE, 2 REPLAY), then raw s16le samples
paced at real time in 32 ms chunks.
"""
from __future__ import annotations

import argparse
import socket
import subprocess
import sys
import time
import wave
from pathlib import Path

RATE = 16000
CHUNK = 512  # samples, 32 ms


def wav_frames(path: str) -> bytes:
    with wave.open(path, "rb") as w:
        if w.getframerate() != RATE or w.getsampwidth() != 2 or w.getnchannels() != 1:
            raise SystemExit(f"{path}: need 16 kHz mono PCM16")
        data = w.readframes(w.getnframes())
        if not data:
            raise SystemExit(f"{path}: empty WAV")
        return data


def serve(port: int, source: int, chunks) -> None:
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", port))
    srv.listen(1)
    print(f"stream: waiting for the guest on 127.0.0.1:{port} (guest dials 10.0.2.2:{port})", flush=True)
    conn, addr = srv.accept()
    print(f"stream: guest connected from {addr}", flush=True)
    conn.sendall(b"POPCM001" + bytes([source]))
    start = time.monotonic()
    sent = 0
    try:
        for chunk in chunks:
            conn.sendall(chunk)
            sent += len(chunk) // 2
            delay = start + sent / RATE - time.monotonic()
            if delay > 0:
                time.sleep(delay)
    except (BrokenPipeError, ConnectionResetError):
        print("stream: guest closed the connection", flush=True)
    finally:
        conn.close()
        srv.close()
    print(f"stream: sent {sent} samples", flush=True)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--wav")
    g.add_argument("--mic", metavar="DEVICE", help="the macOS microphone, by exact name (host/macaudio.py)")
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--port", type=int, default=7070)
    a = ap.parse_args(argv)
    if a.wav:
        data = wav_frames(a.wav)

        def chunks():
            while True:
                for i in range(0, len(data), CHUNK * 2):
                    yield data[i : i + CHUNK * 2]
                if not a.loop:
                    return

        serve(a.port, 2, chunks())
        return 0
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import macaudio

    spec = macaudio.input_spec(a.mic)  # by name: index 0 can be a headset, not the cabin
    print(f"stream: LIVE input device={a.mic!r}", flush=True)
    cmd = ["ffmpeg", "-loglevel", "error", "-f", "avfoundation", "-i", spec, "-ac", "1", "-ar", str(RATE),
           "-f", "s16le", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    samples = 0
    eof = False

    def mic_chunks():
        nonlocal samples, eof
        while True:
            b = proc.stdout.read(CHUNK * 2)
            if not b:
                eof = True
                return
            samples += len(b) // 2
            yield b

    try:
        serve(a.port, 1, mic_chunks())
    finally:
        if not eof:  # The guest disconnected or we stopped the stream.
            proc.terminate()
        try:
            rc = proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            rc = proc.wait()
        proc.stdout.close()
    if eof and (rc or not samples):
        print(f"stream: recorder exited with status {rc} after {samples} samples", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
