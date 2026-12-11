"""Run a release gate that dials the WAV sender over TCP."""

from __future__ import annotations

import signal
import socket
import struct
import subprocess
import sys
from contextlib import closing

import pytest

from test_gate_e2e import ROOT, build_gate, fields, log_lines, read_counter_snapshot, write_wav


@pytest.fixture
def dial_out_gate():
    gate_binary = build_gate()
    with socket.socket() as reservation:
        # Keep the sender port bound but closed to connections for the first dial.
        reservation.bind(("127.0.0.1", 0))
        sender_port = reservation.getsockname()[1]
        address = f"127.0.0.1:{sender_port}"
        with subprocess.Popen(
            [str(gate_binary), "--connect", address, "--forward-port", "0"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        ) as gate:
            try:
                log = []
                with closing(log_lines(gate.stderr, log)) as lines:
                    ready = next((line for line in lines if line.startswith("ready ")), None)
                    assert ready is not None, f"pogate did not bind its PCM port: {log}"
                    ports = fields(ready)
                    assert ports["connect"] == address
                    output_port = int(ports["forward"].rsplit(":", 1)[1])
                    with socket.create_connection(("127.0.0.1", output_port), timeout=10) as consumer:
                        assert any(line.startswith("connect failed:") for line in lines), log
                        reservation.close()
                        with consumer.makefile("rb") as pcm:
                            yield sender_port, gate, pcm, lines, log
            finally:
                if gate.poll() is None:
                    gate.kill()
                    gate.wait(timeout=5)


def sender(wav_path, port, *flags):
    return [sys.executable, str(ROOT / "host" / "framed_send.py"), str(wav_path),
            "--serve", str(port), *flags]


def test_dial_out_delivers_only_valid_pcm(tmp_path, dial_out_gate):
    port, gate, pcm, lines, log = dial_out_gate
    blocks = [struct.pack("<h", i) * 320 for i in range(1, 7)]
    blocks.append(struct.pack("<hh", 7, -7))
    wav_path = tmp_path / "replay.wav"
    write_wav(wav_path, b"".join(blocks))
    expected_pcm = b"".join(blocks[i] for i in (0, 1, 3, 4, 6))

    subprocess.run(
        sender(wav_path, port, "--fast", "--corrupt-every", "3", "--garbage-at", "4", "--gap-at", "5"),
        check=True,
        timeout=10,
    )
    counters = read_counter_snapshot(lines, log, expected_frames=5)
    gate.terminate()
    gate.wait(timeout=5)
    assert pcm.read(len(expected_pcm) + 1) == expected_pcm
    assert counters.pop("reconnects") >= 1
    assert counters == {
        "frames_ok": 5,
        "gaps": 3,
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


def test_dial_out_reconnects_after_sender_is_killed(tmp_path, dial_out_gate):
    port, gate, pcm, lines, log = dial_out_gate
    first_frame = struct.pack("<h", -100) * 320
    first_frame_count = 3000
    first_path = tmp_path / "first.wav"
    write_wav(first_path, first_frame * first_frame_count)
    second_frame = struct.pack("<h", 200) * 320
    second_tail = struct.pack("<hh", 300, -300)
    second_path = tmp_path / "second.wav"
    write_wav(second_path, second_frame + second_tail)

    with subprocess.Popen(sender(first_path, port)) as first:
        try:
            # The second WAV restarts at sequence 0. A stale parser must reject it.
            assert pcm.read(2 * len(first_frame)) == first_frame * 2
            assert first.poll() is None
        finally:
            if first.poll() is None:
                first.kill()
                first.wait(timeout=5)
    assert first.returncode == -signal.SIGKILL

    subprocess.run(sender(second_path, port, "--fast"), check=True, timeout=10)
    # The old sender may have written more full frames before it was killed.
    for frame_count in range(2, first_frame_count):
        block = pcm.read(len(first_frame))
        if block != first_frame:
            break
    else:
        pytest.fail("the first WAV did not stop mid-stream")
    assert block == second_frame
    assert pcm.read(len(second_tail)) == second_tail

    counters = read_counter_snapshot(lines, log, expected_frames=frame_count + 2)
    gate.terminate()
    gate.wait(timeout=5)
    assert pcm.read(1) == b""
    assert counters["frames_ok"] == frame_count + 2
    assert counters["reconnects"] >= 1
    assert counters["bad_sequence"] == 0
