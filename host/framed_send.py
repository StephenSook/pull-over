#!/usr/bin/env python3
"""Send a PCM WAV to the Pull Over audio gate as replay frames."""

from __future__ import annotations

import argparse
import socket
import struct
import sys
import time
import wave
import zlib
from collections.abc import Iterator

SAMPLE_RATE = 16_000
SAMPLES_PER_FRAME = 320
MAX_PAYLOAD = 4096
GARBAGE = b"\x00\xffBAD\x00"
HEADER = struct.Struct("<4sBBHIIII")
CRC_OFFSET = HEADER.size - 4


def encode_frame(pcm: bytes, sequence: int, *, corrupt: bool = False) -> bytes:
    if len(pcm) > MAX_PAYLOAD or len(pcm) % 2:
        raise ValueError("PCM payload must have an even length of at most 4096 bytes")
    header = HEADER.pack(b"POGT", 1, 2, 0, sequence, SAMPLE_RATE, len(pcm), 0)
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


def positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("use a positive integer")
    return value


def open_upstream(host: str, port: int, serve: int | None) -> socket.socket:
    if serve is None:
        return socket.create_connection((host, port), timeout=10)
    with socket.create_server(("127.0.0.1", serve), backlog=1) as listener:
        upstream, _ = listener.accept()
    return upstream


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", help="path to a 16 kHz mono signed 16-bit PCM WAV")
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
                return 0
            host = "127.0.0.1" if args.host is None else args.host
            port = 7071 if args.port is None else args.port
            with open_upstream(host, port, args.serve) as upstream:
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
