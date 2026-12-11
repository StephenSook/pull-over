"""Run the WAV sender through the release gate and compare the TCP output."""

from __future__ import annotations

import os
import selectors
import shutil
import socket
import struct
import subprocess
import sys
import time
import wave
from contextlib import closing
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "gate"


def log_lines(stream, log):
    deadline = time.monotonic() + 20
    partial = b""
    with selectors.DefaultSelector() as selector:
        selector.register(stream, selectors.EVENT_READ)
        while selector.select(max(0, deadline - time.monotonic())):
            data = os.read(stream.fileno(), 4096)
            if not data:
                return
            lines = (partial + data).split(b"\n")
            partial = lines.pop()
            for line in lines:
                text = line.decode("ascii", errors="replace")
                log.append(text)
                yield text
            if time.monotonic() >= deadline:
                return


def fields(line):
    return dict(field.split("=", 1) for field in line.split()[1:])


def read_counter_snapshot(lines, log, expected_frames):
    for line in lines:
        if line.startswith("counters "):
            counters = {key: int(value) for key, value in fields(line).items()}
            if counters["frames_ok"] >= expected_frames:
                return counters
    pytest.fail(f"pogate did not report the expected number of accepted frames: {log}")


def build_gate():
    cargo = shutil.which("cargo")
    if cargo is None:
        if os.environ.get("CI"):
            pytest.fail("cargo is required for the gate TCP test in CI")
        pytest.skip("cargo is missing; install stable Rust to run the gate TCP test")

    target = GATE / "target"
    subprocess.run(
        [cargo, "build", "--release", "--locked", "--target-dir", str(target)],
        cwd=GATE,
        check=True,
        timeout=120,
    )
    return target / "release" / "pogate"


def write_wav(path, pcm):
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, 16_000, 0, "NONE", ""))
        wav.writeframes(pcm)


def test_framed_sender_delivers_only_valid_pcm(tmp_path):
    gate_binary = build_gate()
    blocks = [struct.pack("<h", i) * 320 for i in range(1, 7)]
    blocks.append(struct.pack("<hh", 7, -7))
    wav_path = tmp_path / "replay.wav"
    write_wav(wav_path, b"".join(blocks))
    expected_pcm = b"".join(blocks[i] for i in (0, 1, 3, 4, 6))

    with subprocess.Popen(
        [str(gate_binary), "--listen", "127.0.0.1:0", "--forward-port", "0"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    ) as gate:
        try:
            log = []
            with closing(log_lines(gate.stderr, log)) as lines:
                ready = next((line for line in lines if line.startswith("ready ")), None)
                assert ready is not None, f"pogate did not bind its ports: {log}"
                ports = fields(ready)
                input_port = ports["listen"].rsplit(":", 1)[1]
                output_port = int(ports["forward"].rsplit(":", 1)[1])

                with socket.create_connection(("127.0.0.1", output_port), timeout=5) as consumer:
                    subprocess.run(
                        [
                            sys.executable, str(ROOT / "host" / "framed_send.py"), str(wav_path),
                            "--port", input_port, "--fast", "--corrupt-every", "3",
                            "--garbage-at", "4", "--gap-at", "5",
                        ],
                        check=True,
                        timeout=15,
                    )
                    counters = read_counter_snapshot(lines, log, expected_frames=5)
                    gate.terminate()
                    gate.wait(timeout=5)
                    with consumer.makefile("rb") as pcm:
                        assert pcm.read(len(expected_pcm) + 1) == expected_pcm
                assert log.count("drop reason=bad_crc") == 2
                assert log.count("drop reason=bad_magic") == 1
                assert sum(line.startswith("gap ") for line in log) == 3
        finally:
            if gate.poll() is None:
                gate.kill()
                gate.wait(timeout=5)

    assert counters == {
        "frames_ok": 5,
        "gaps": 3,
        "reconnects": 0,
        "bad_magic": 1,
        "bad_version": 0,
        "bad_source": 0,
        "bad_flags": 0,
        "bad_rate": 0,
        "bad_length": 0,
        "bad_crc": 2,
        "bad_sequence": 0,
        "truncated": 0,
        "no_consumer": 0,
        "backpressure": 0,
        "partial_write": 0,
        "consumer_io": 0,
    }
