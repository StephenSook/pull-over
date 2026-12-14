"""Check the WAV sender and its shared gate fixtures without opening a socket."""

from __future__ import annotations

import struct
import sys
import wave
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))

import framed_send  # noqa: E402
import stream  # noqa: E402


@pytest.mark.parametrize("sender", ["framed", "raw"])
def test_empty_wav_rejected_before_connection(monkeypatch, tmp_path, sender):
    path = str(tmp_path / "empty.wav")
    with wave.open(path, "wb") as wav:
        wav.setparams((1, 2, 16_000, 0, "NONE", ""))

    def unexpected(*args):
        pytest.fail("tried to open a connection")

    monkeypatch.setattr(framed_send, "open_upstream", unexpected)
    monkeypatch.setattr(stream, "serve", unexpected)
    if sender == "framed":
        monkeypatch.setattr(sys, "argv", ["framed_send.py", path])
        assert framed_send.main() == 1
    else:
        with pytest.raises(SystemExit, match="empty"):
            stream.main(["--wav", path, "--loop"])


def test_shared_golden_frames():
    previous = None
    for name, sequence, sample, corrupt in [
        ("valid", 0, 1, False),
        ("bad_crc", 1, 2, True),
        ("gap", 3, 3, False),
    ]:
        wire = bytes.fromhex((ROOT / f"tests/data/gate/{name}.hex").read_text(encoding="ascii"))
        pcm = struct.pack("<hh", sample, -sample)
        assert wire == framed_send.encode_frame(pcm, sequence, corrupt=corrupt)
        assert struct.unpack("<4sBBHIII", wire[:20]) == (b"POGT", 1, 2, 0, sequence, 16_000, 4)
        assert wire[24:] == pcm
        expected_crc = zlib.crc32(wire[:20] + bytes(4) + pcm)
        assert int.from_bytes(wire[20:24], "little") == expected_crc ^ int(corrupt)
        if name == "gap":
            assert sequence == previous + 3
        if not corrupt:
            previous = sequence


def test_wav_frames_inject_faults_and_keep_the_short_tail(tmp_path):
    path = tmp_path / "four-frames.wav"
    payloads = [struct.pack("<h", i) * 320 for i in range(1, 4)] + [b"\xfe\xff"]
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, 16_000, 0, "NONE", ""))
        wav.writeframes(b"".join(payloads))
    with wave.open(str(path), "rb") as wav:
        frames = list(framed_send.wav_frames(wav, corrupt_every=2, gap_at=3, garbage_at=4))
    assert frames == [
        (framed_send.encode_frame(payloads[0], 0), 320),
        (framed_send.encode_frame(payloads[1], 1, corrupt=True), 320),
        (framed_send.encode_frame(payloads[2], 3), 320),
        (framed_send.GARBAGE, 0),
        (framed_send.encode_frame(payloads[3], 4, corrupt=True), 1),
    ]


@pytest.mark.parametrize("channels,width,rate", [(2, 2, 16_000), (1, 1, 16_000), (1, 2, 8_000)])
def test_wav_frames_rejects_other_audio_formats(tmp_path, channels, width, rate):
    path = tmp_path / "wrong-format.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setparams((channels, width, rate, 0, "NONE", ""))
        wav.writeframes(bytes(width * channels))
    with wave.open(str(path), "rb") as wav, pytest.raises(ValueError, match="16 kHz mono"):
        next(framed_send.wav_frames(wav))


def test_live_frames_carry_the_live_source_byte_and_keep_the_short_tail():
    import io

    pcm = b"".join(struct.pack("<h", i) for i in range(700))
    frames = list(framed_send.live_frames(io.BytesIO(pcm + b"\x01")))  # an odd last byte is dropped
    assert [n for _, n in frames] == [320, 320, 60]
    for sequence, (wire, n) in enumerate(frames):
        assert struct.unpack("<4sBBHIII", wire[:20]) == (b"POGT", 1, 1, 0, sequence, 16_000, 2 * n)
        assert wire == framed_send.encode_frame(wire[24:], sequence, source=framed_send.SOURCE_LIVE)
    assert b"".join(w[24:] for w, _ in frames) == pcm


def test_live_frames_stop_at_max_samples():
    import io

    frames = list(framed_send.live_frames(io.BytesIO(bytes(2000)), max_samples=400))
    assert [n for _, n in frames] == [320, 80]


def test_encode_frame_refuses_an_unknown_source():
    with pytest.raises(ValueError, match="source"):
        framed_send.encode_frame(b"\x00\x00", 0, source=3)


def test_parse_owners_keeps_only_the_client_end_of_this_connection():
    fields = "\n".join([
        "p111", "f9", "n127.0.0.1:7071->127.0.0.1:50000",  # our accepted socket (remote end)
        "p222", "f12", "n127.0.0.1:50000->127.0.0.1:7071",  # the dialer: this exact connection
        "p333", "f5", "n127.0.0.1:50001->127.0.0.1:7071",   # another dialer, another port
        "p444", "f6", "n127.0.0.1:50000->127.0.0.1:9999",   # same local port, another service
    ])
    assert framed_send.parse_owners(fields, 50000, 7071, me=111) == {222}
    assert framed_send.parse_owners(fields, 50000, 7071, me=999) == {222}
    assert framed_send.parse_owners(fields, 50000, 7072, me=111) == set()


def test_serve_with_peer_pid_closes_another_pids_connection_before_any_audio(monkeypatch):
    """A client whose socket another pid holds is closed with no byte sent; only the named pid's is kept."""
    import socket
    import threading
    import time

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    owners = iter([{4242}, {7}])
    monkeypatch.setattr(framed_send, "socket_owners", lambda peer_port, serve_port: next(owners))
    result = {}
    server = threading.Thread(target=lambda: result.setdefault(
        "upstream", framed_send.open_upstream("127.0.0.1", 0, port, peer_pid=7)), daemon=True)
    server.start()
    for _ in range(100):
        try:
            other = socket.create_connection(("127.0.0.1", port), timeout=5)
            break
        except ConnectionRefusedError:
            time.sleep(0.05)
    other.settimeout(5)
    assert other.recv(16) == b""  # closed by the sender, nothing received
    other.close()
    allowed = socket.create_connection(("127.0.0.1", port), timeout=5)
    server.join(5)
    upstream = result["upstream"]
    upstream.sendall(b"pcm")
    allowed.settimeout(5)
    assert allowed.recv(16) == b"pcm"
    upstream.close()
    allowed.close()


def test_mic_with_serve_refuses_to_start_without_peer_pid(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["framed_send.py", "--mic", "Any Microphone", "--serve", "7071"])
    with pytest.raises(SystemExit) as stop:
        framed_send.main()
    assert stop.value.code == 2
    assert "--peer-pid" in capsys.readouterr().err


def test_mic_serve_example_parses(monkeypatch):
    import shlex

    example = next(line for line in framed_send.__doc__.splitlines() if " --mic " in line and "--serve" in line)
    argv = shlex.split(example.split("[")[0].replace(" PID", " 7"))[2:]
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(framed_send, "send_mic", lambda args: 0 if args.peer_pid == 7 else 1)
    assert framed_send.main() == 0


@pytest.mark.parametrize("sender,samples,rc,expected", [
    ("framed", 320, 1, 1),
    ("framed", 320, 0, 1),
    ("framed", 16_000, 1, 1),
    ("framed", 16_000, 0, 0),
    ("framed", 16_000, None, 0),
    ("raw", 0, 0, 1),
    ("raw", 320, 1, 1),
    ("raw", 320, 0, 0),
])
def test_mic_recorder_result(monkeypatch, sender, samples, rc, expected):
    import io
    import types
    from unittest.mock import MagicMock

    child = MagicMock(stdout=io.BytesIO(bytes(2 * samples)))
    if rc is None:
        child.wait.side_effect = [framed_send.subprocess.TimeoutExpired("recorder", 0.1), -15]
    else:
        child.wait.return_value = rc
    monkeypatch.setitem(sys.modules, "macaudio", types.SimpleNamespace(input_spec=lambda name: ":" + name))
    monkeypatch.setattr(framed_send.subprocess, "Popen", lambda *args, **kw: child)
    if sender == "framed":
        monkeypatch.setattr(framed_send, "open_upstream", MagicMock())
        monkeypatch.setattr(framed_send.signal, "signal", lambda *args: None)
        monkeypatch.setattr(sys, "argv", ["framed_send.py", "--mic", "Mic", "--seconds", "1", "--capture", "ffmpeg"])
        assert framed_send.main() == expected
    else:
        monkeypatch.setattr(stream, "serve", lambda port, source, chunks: list(chunks))
        assert stream.main(["--mic", "Mic"]) == expected
    child.wait.assert_called()
    if rc is None:
        child.terminate.assert_called_once()
        assert child.wait.call_count == 2


def test_mic_tee_that_cannot_be_made_stops_before_any_capture(monkeypatch, tmp_path):
    """The room-audio copy is a new owner-only file; if it cannot be made, no capture starts."""
    import argparse
    import socket
    import types

    fake_macaudio = types.SimpleNamespace(input_spec=lambda name: ":" + name)
    monkeypatch.setitem(sys.modules, "macaudio", fake_macaudio)
    monkeypatch.setattr(framed_send, "mic16k", lambda: Path("/nonexistent/mic16k"))
    a, b = socket.socketpair()
    monkeypatch.setattr(framed_send, "open_upstream", lambda *args, **kw: a)
    started = []
    monkeypatch.setattr(framed_send.subprocess, "Popen", lambda *args, **kw: started.append(args) or None)
    existing = tmp_path / "copy.wav"
    existing.write_bytes(b"x")
    args = argparse.Namespace(mic="Any Microphone", capture="avaudioengine", seconds=1, host=None, port=None,
                              serve=7071, peer_pid=7, tee=str(existing))
    assert framed_send.send_mic(args) == 1
    assert started == []
    assert existing.read_bytes() == b"x"
    b.close()


def test_mic_tee_is_owner_only(monkeypatch, tmp_path):
    import argparse
    import io
    import os
    import socket
    import types

    monkeypatch.setitem(sys.modules, "macaudio", types.SimpleNamespace(input_spec=lambda name: ":" + name))
    monkeypatch.setattr(framed_send, "mic16k", lambda: Path("/nonexistent/mic16k"))
    a, b = socket.socketpair()
    monkeypatch.setattr(framed_send, "open_upstream", lambda *args, **kw: a)

    class Child:
        stdout = io.BytesIO(bytes(640 * 3))

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(framed_send.subprocess, "Popen", lambda *args, **kw: Child())
    path = tmp_path / "copy.wav"
    args = argparse.Namespace(mic="Any Microphone", capture="avaudioengine", seconds=None, host=None, port=None,
                              serve=7071, peer_pid=7, tee=str(path))
    assert framed_send.send_mic(args) == 0
    assert os.stat(path).st_mode & 0o777 == 0o600
    b.close()
