#!/usr/bin/env python3
"""Send audio to the Pull Over audio gate as frames: a WAV as REPLAY, or a Mac microphone as LIVE.

  python3 -I host/framed_send.py clip.wav [--serve 7071]            source byte 2 (REPLAY)
  python3 -I host/framed_send.py --mic "MacBook Pro Microphone" --serve 7071 --peer-pid PID [--seconds N]
                                                                     source byte 1 (LIVE)

--mic reads the named macOS microphone as 16 kHz mono s16le with host/mic16k.swift
(AVAudioEngine; --capture ffmpeg uses ffmpeg's avfoundation input, which kept up with only
about 89% of real time here) and needs the macOS microphone permission, which only the
Mac's owner can grant. It prints the device name and, at the end, how many frames it sent
and what share of the Mac's wall time they cover.
"""

from __future__ import annotations

import argparse
import os
import signal
import socket
import struct
import subprocess
import sys
import time
import wave
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

SAMPLE_RATE = 16_000
SAMPLES_PER_FRAME = 320
MAX_PAYLOAD = 4096
GARBAGE = b"\x00\xffBAD\x00"
HEADER = struct.Struct("<4sBBHIIII")
CRC_OFFSET = HEADER.size - 4
SOURCE_LIVE = 1
SOURCE_REPLAY = 2


def encode_frame(pcm: bytes, sequence: int, *, corrupt: bool = False, source: int = SOURCE_REPLAY) -> bytes:
    if len(pcm) > MAX_PAYLOAD or len(pcm) % 2:
        raise ValueError("PCM payload must have an even length of at most 4096 bytes")
    if source not in (SOURCE_LIVE, SOURCE_REPLAY):
        raise ValueError("source must be 1 (LIVE) or 2 (REPLAY)")
    header = HEADER.pack(b"POGT", 1, source, 0, sequence, SAMPLE_RATE, len(pcm), 0)
    checksum = zlib.crc32(pcm, zlib.crc32(header)) ^ int(corrupt)
    return header[:CRC_OFFSET] + struct.pack("<I", checksum) + pcm


def wav_frames(
    reader: wave.Wave_read,
    *,
    corrupt_every: int | None = None,
    gap_at: int | None = None,
    garbage_at: int | None = None,
) -> Iterator[tuple[bytes, int]]:
    if (reader.getnchannels(), reader.getsampwidth(), reader.getframerate()) != (
        1,
        2,
        SAMPLE_RATE,
    ):
        raise ValueError("WAV must be 16 kHz mono signed 16-bit PCM")

    sequence = 0
    for number, pcm in enumerate(iter(lambda: reader.readframes(SAMPLES_PER_FRAME), b""), 1):
        if sys.byteorder == "big":
            # wave.readframes returns samples in native byte order.
            little_endian = bytearray(pcm)
            little_endian[0::2], little_endian[1::2] = pcm[1::2], pcm[0::2]
            pcm = bytes(little_endian)
        if number == garbage_at:
            yield GARBAGE, 0
        if number == gap_at:
            sequence = (sequence + 1) & 0xffff_ffff
        corrupt = corrupt_every is not None and number % corrupt_every == 0
        yield encode_frame(pcm, sequence, corrupt=corrupt), len(pcm) // 2
        sequence = (sequence + 1) & 0xffff_ffff


def live_frames(stream: BinaryIO, *, max_samples: int | None = None) -> Iterator[tuple[bytes, int]]:
    """Frames of LIVE PCM (s16le, 16 kHz mono) read from a pipe, 320 samples each.

    A short read at the end gives a short last frame; an odd trailing byte is dropped.
    """
    sequence = 0
    sent = 0
    want = SAMPLES_PER_FRAME * 2
    while max_samples is None or sent < max_samples:
        if max_samples is not None:
            want = min(want, (max_samples - sent) * 2)
        pcm = b""
        while len(pcm) < want:
            chunk = stream.read(want - len(pcm))
            if not chunk:
                break
            pcm += chunk
        pcm = pcm[: len(pcm) // 2 * 2]
        if not pcm:
            return
        yield encode_frame(pcm, sequence, source=SOURCE_LIVE), len(pcm) // 2
        sent += len(pcm) // 2
        sequence = (sequence + 1) & 0xFFFF_FFFF


def mic_command(device_spec: str) -> list[str]:
    """ffmpeg reading one macOS microphone (avfoundation ":<name>") as 16 kHz mono s16le."""
    return ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "avfoundation", "-i", device_spec,
            "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "-"]


def mic16k() -> Path:
    """host/mic16k.swift built into build-host/ (rebuilt when the source is newer)."""
    src = Path(__file__).resolve().parent / "mic16k.swift"
    exe = src.parents[1] / "build-host" / "mic16k"
    if not exe.exists() or exe.stat().st_mtime < src.stat().st_mtime:
        exe.parent.mkdir(exist_ok=True)
        subprocess.run(["swiftc", "-O", str(src), "-o", str(exe)], check=True, capture_output=True, timeout=600)
    return exe


def send_mic(args: argparse.Namespace) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import macaudio  # Mac only; imported here so WAV sending works anywhere

    try:
        spec = macaudio.input_spec(args.mic)
        command = [str(mic16k()), args.mic] if args.capture == "avaudioengine" else mic_command(spec)
    except (LookupError, OSError, subprocess.SubprocessError) as error:
        print(f"framed_send: {error}", file=sys.stderr)
        return 1
    max_samples = None if args.seconds is None else args.seconds * SAMPLE_RATE
    frames = samples = 0
    started, first = 0.0, 0
    # A stop by SIGTERM still prints the count below.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    print(f"framed_send: LIVE input device={args.mic!r} (capture: {args.capture}); frames carry source 1 (LIVE)",
          file=sys.stderr, flush=True)
    host = "127.0.0.1" if args.host is None else args.host
    port = 7071 if args.port is None else args.port
    if args.serve is not None:
        receiver = f"one client on 127.0.0.1:{args.serve} whose socket pid {args.peer_pid} holds; others are closed"
    else:
        receiver = f"the gate this process dials at {host}:{port}"
    print(f"framed_send: the microphone goes only to {receiver}; capture starts after that connection",
          file=sys.stderr, flush=True)
    try:
        with open_upstream(host, port, args.serve, args.peer_pid) as upstream:
            upstream.settimeout(10)
            # The local copy is room audio: a new file only its owner can read, opened before the
            # capture starts so a bad path stops nothing half-started.
            tee = teefile = None
            if args.tee:
                fd = os.open(args.tee, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                teefile = os.fdopen(fd, "wb")
                tee = wave.open(teefile, "wb")
                tee.setparams((1, 2, SAMPLE_RATE, 0, "NONE", ""))
            print("framed_send: gate connected; capture starts now", file=sys.stderr, flush=True)
            proc = subprocess.Popen(command, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)
            rc = None
            try:
                for frame, n in live_frames(proc.stdout, max_samples=max_samples):
                    upstream.sendall(frame)
                    if tee:
                        tee.writeframes(frame[HEADER.size:])
                    if not frames:  # the share of wall time is counted from the first frame
                        started, first = time.monotonic(), n
                    frames += 1
                    samples += n
                try:
                    # At the sample limit a live recorder is normally still running.
                    rc = proc.wait(timeout=0.1 if samples == max_samples else 10)
                except subprocess.TimeoutExpired:
                    if samples != max_samples:
                        print("framed_send: recorder did not exit after EOF", file=sys.stderr)
                        return 1
            finally:
                if rc is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                proc.stdout.close()
                if tee:
                    tee.close()
                    teefile.close()  # wave does not close a file object it was given
    except OSError as error:
        print(f"framed_send: {error} after {frames} frames", file=sys.stderr)
        return 1
    finally:
        wall = time.monotonic() - started if started else 0.0
        fill = f"; {(samples - first) / SAMPLE_RATE / wall:.3f} of the Mac's wall time" if wall > 1 else ""
        print(f"framed_send: sent {frames} LIVE frames ({samples} samples) from device={args.mic!r}{fill}",
              file=sys.stderr, flush=True)
    if rc:
        print(f"framed_send: recorder exited with status {rc}", file=sys.stderr)
        return 1
    if max_samples is not None and samples != max_samples:
        print(f"framed_send: expected {max_samples} samples", file=sys.stderr)
        return 1
    return 0 if frames else 1


def positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("use a positive integer")
    return value


def parse_owners(lsof_fields: str, peer_port: int, serve_port: int, me: int) -> set[int]:
    """Pids in `lsof -F pn` output, other than `me`, holding the client end of exactly this
    connection: 127.0.0.1:peer_port -> 127.0.0.1:serve_port."""
    want = f"127.0.0.1:{peer_port}->127.0.0.1:{serve_port}"
    owners, pid = set(), None
    for line in lsof_fields.splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("n") and pid is not None and pid != me and line[1:] == want:
            owners.add(pid)
    return owners


def socket_owners(peer_port: int, serve_port: int) -> set[int]:
    """Pids (other than ours) holding the client end of 127.0.0.1:peer_port -> 127.0.0.1:serve_port
    (macOS lsof). An lsof that fails or lists nothing gives an empty set, which is refused."""
    try:
        out = subprocess.run(["lsof", "-nP", "-a", f"-iTCP@127.0.0.1:{peer_port}", "-sTCP:ESTABLISHED", "-F", "pn"],
                             capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return set()
    return parse_owners(out, peer_port, serve_port, os.getpid())


def open_upstream(host: str, port: int, serve: int | None, peer_pid: int | None = None) -> socket.socket:
    """Dial the gate, or serve one client on loopback.

    Every Pull Over guest's gate dials the same host port (10.0.2.2:7071 under QEMU), so with
    several guests running, --peer-pid keeps only a connection whose other end is held by that
    process (the guest's QEMU) and closes any other.
    """
    if serve is None:
        return socket.create_connection((host, port), timeout=10)
    with socket.create_server(("127.0.0.1", serve), backlog=4) as listener:
        while True:
            upstream, addr = listener.accept()
            if peer_pid is None:
                return upstream
            owners = socket_owners(addr[1], serve)
            if owners == {peer_pid}:
                print(f"framed_send: connection from pid {peer_pid} accepted", file=sys.stderr, flush=True)
                return upstream
            print(f"framed_send: refused a connection from pids {sorted(owners)} (want {peer_pid})",
                  file=sys.stderr, flush=True)
            upstream.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("wav", nargs="?", help="path to a 16 kHz mono signed 16-bit PCM WAV (REPLAY)")
    parser.add_argument("--mic", metavar="DEVICE", help="send this macOS microphone live (LIVE) instead of a WAV")
    parser.add_argument("--seconds", type=positive, help="with --mic: stop after this many seconds of audio")
    parser.add_argument("--tee", metavar="WAV", help="with --mic: also write what was sent to a local WAV")
    parser.add_argument("--capture", choices=("avaudioengine", "ffmpeg"), default="avaudioengine",
                        help="with --mic: host/mic16k.swift (default) or ffmpeg's avfoundation input")
    parser.add_argument("--peer-pid", type=positive, metavar="PID",
                        help="with --serve: accept only a client whose socket that process holds (lsof)")
    parser.add_argument("--host", help="gate host to dial (default: 127.0.0.1)")
    parser.add_argument("--port", type=positive, help="gate port to dial (default: 7071)")
    parser.add_argument("--serve", type=positive, metavar="PORT", help="wait for one client on IPv4 loopback")
    parser.add_argument("--fast", action="store_true", help="send without pacing")
    parser.add_argument("--corrupt-every", type=positive, metavar="N", help="flip a CRC bit on each Nth frame")
    parser.add_argument("--gap-at", type=positive, metavar="N", help="skip a sequence number before frame N")
    parser.add_argument("--garbage-at", type=positive, metavar="N", help="insert garbage before frame N")
    args = parser.parse_args()
    if args.serve is not None and (args.host is not None or args.port is not None):
        parser.error("--serve cannot be combined with --host or --port")
    if args.port is not None and args.port > 65535:
        parser.error("--port must be at most 65535")
    if args.serve is not None and args.serve > 65535:
        parser.error("--serve must be at most 65535")
    if args.peer_pid is not None and args.serve is None:
        parser.error("--peer-pid needs --serve")
    if args.mic is not None and args.serve is not None and args.peer_pid is None:
        # Any local process could connect first and hear the room: name the one allowed to.
        parser.error("--mic with --serve needs --peer-pid PID: only that process may receive the microphone")
    if (args.wav is None) == (args.mic is None):
        parser.error("give a WAV or --mic DEVICE, not both")
    if args.mic is not None:
        if args.fast or args.corrupt_every or args.gap_at or args.garbage_at:
            parser.error("--fast and the fault options apply to a WAV only")
        return send_mic(args)
    if args.seconds is not None or args.tee is not None:
        parser.error("--seconds and --tee apply to --mic only")

    try:
        with wave.open(args.wav, "rb") as reader:
            frames = wav_frames(
                reader,
                corrupt_every=args.corrupt_every,
                gap_at=args.gap_at,
                garbage_at=args.garbage_at,
            )
            first = next(frames, None)
            if first is None:
                raise ValueError("empty WAV")
            host = "127.0.0.1" if args.host is None else args.host
            port = 7071 if args.port is None else args.port
            with open_upstream(host, port, args.serve, args.peer_pid) as upstream:
                upstream.settimeout(10)
                started = time.monotonic()
                samples_sent = first[1]
                upstream.sendall(first[0])
                for frame, samples in frames:
                    if not args.fast:
                        delay = started + samples_sent / SAMPLE_RATE - time.monotonic()
                        if delay > 0:
                            time.sleep(delay)
                    upstream.sendall(frame)
                    samples_sent += samples
    except (OSError, EOFError, ValueError, wave.Error) as error:
        print(f"framed_send: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
