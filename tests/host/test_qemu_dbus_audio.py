"""The D-Bus wire format in host/qemu_dbus_audio.py (no QEMU needed)."""
from __future__ import annotations

import socket
import struct
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "host"))
import qemu_dbus_audio as q  # noqa: E402


def test_split_sig():
    assert q.split_sig("tybbuyuub") == list("tybbuyuub")
    assert q.split_sig("ta{sv}a(yv)ay") == ["t", "a{sv}", "a(yv)", "ay"]
    with pytest.raises(ValueError):
        q.split_sig("m")


def test_fixed_types_align_from_the_start():
    w = q.Writer()
    w.put("y", 1)
    w.put("t", 2)  # 7 bytes of padding first
    w.put("b", True)
    assert bytes(w.b) == b"\x01" + b"\0" * 7 + struct.pack("<Q", 2) + struct.pack("<I", 1)


def test_array_length_excludes_padding_before_8_byte_elements():
    w = q.Writer()
    w.put("at", [7])
    # length 8 (one t), then 4 bytes of padding to the 8-byte boundary, then the element
    assert bytes(w.b) == struct.pack("<I", 8) + b"\0" * 4 + struct.pack("<Q", 7)


def test_round_trip_of_every_type_used():
    sig = "tybbuyuubtsogvaya{sv}a(yv)h"
    vals = (1 << 40, 16, True, False, 48000, 2, 4, 192000, False, 3, "x", "/a/b", "ay", ("u", 5),
            b"\x01\x02\x03", {"k": ("s", "v")}, [(1, ("o", "/p"))], 0)
    w = q.Writer()
    for t, v in zip(q.split_sig(sig), vals):
        w.put(t, v)
    r = q.Reader(bytes(w.b))
    assert tuple(r.get(t) for t in q.split_sig(sig)) == vals
    assert r.p == len(w.b)


def test_message_round_trip_and_length():
    data = q.encode_message(q.METHOD_CALL, 9, {q.F_PATH: "/org/qemu/Display1/AudioInListener",
                                               q.F_INTERFACE: "org.qemu.Display1.AudioInListener",
                                               q.F_MEMBER: "Read"}, "tt", (0x1234, 640))
    assert q.message_length(data[:16]) == len(data)
    m = q.decode_message(data)
    assert (m.type, m.serial, m.member, m.path, m.body) == (
        q.METHOD_CALL, 9, "Read", "/org/qemu/Display1/AudioInListener", (0x1234, 640))
    assert m.wants_reply
    reply = q.decode_message(q.encode_message(q.METHOD_RETURN, 10, {q.F_REPLY_SERIAL: 9}, "ay", (b"\0\1" * 320,),
                                              q.NO_REPLY_EXPECTED))
    assert reply.body == (b"\0\1" * 320,) and not reply.wants_reply
    assert reply.fields[q.F_REPLY_SERIAL] == 9


def test_decode_refuses_a_wrong_length_or_big_endian_message():
    data = q.encode_message(q.METHOD_CALL, 1, {q.F_PATH: "/", q.F_MEMBER: "X"})
    with pytest.raises(ValueError):
        q.decode_message(data + b"\0")
    with pytest.raises(ValueError):
        q.decode_message(b"B" + data[1:])


def test_listener_answers_getall_read_and_unknown_calls():
    """A fake QEMU on a socket pair: authenticates the listener, asks GetAll, Init, Read and an
    unknown method, and checks each reply."""
    ours, theirs = socket.socketpair()
    stats = q.Stats()
    inp = q.Input(stats)
    inp.clip = bytes(range(10))
    inp.t0 = time.monotonic() - 10  # the capture started long ago: the clock allows these reads
    out = q.Output(stats, None, None)
    ready, failed = threading.Event(), []
    t = threading.Thread(target=q.serve_listener, args=(q.Conn(ours, "in"), "in", inp, out, stats, ready, failed),
                         daemon=True)
    t.start()
    f = theirs.makefile("rb")
    assert f.read(1) == b"\0"
    assert f.readline().startswith(b"AUTH EXTERNAL ")
    theirs.sendall(b"OK 0123456789abcdef0123456789abcdef\r\n")
    assert f.readline() == b"NEGOTIATE_UNIX_FD\r\n"
    theirs.sendall(b"AGREE_UNIX_FD\r\n")
    assert f.readline() == b"BEGIN\r\n"
    qemu = q.Conn(theirs, "qemu")
    path, iface = q.LISTENER_PATH["in"], q.LISTENER_IFACE["in"]

    def call(member, sig="", body=(), interface=iface):
        serial = qemu.send(q.METHOD_CALL, {q.F_PATH: path, q.F_INTERFACE: interface, q.F_MEMBER: member}, sig, body)
        m = qemu.recv()
        assert m.fields[q.F_REPLY_SERIAL] == serial
        return m

    assert call("GetAll", "s", (iface,), "org.freedesktop.DBus.Properties").body == ({},)
    assert call("Init", "tybbuyuub", (1, 16, True, False, 16000, 1, 2, 32000, False)).type == q.METHOD_RETURN
    assert call("Read", "tt", (1, 4)).body == (bytes(range(4)),)
    assert call("Read", "tt", (1, 9)).body == (bytes(range(4, 10)) + bytes(2),)  # 8 bytes: clip, then silence
    assert call("Nope").type == q.ERROR
    assert not failed and ready.is_set()
    assert stats.snapshot()["in_bytes"] == 4 + 8  # an odd size is rounded down to whole samples
    f.close()
    theirs.close()
    t.join(2)
    assert not t.is_alive()  # the listener ends when QEMU's side closes
    # ... and that is a failure, never a quiet end: QEMU then replays its old input buffer.
    assert len(failed) == 1 and failed[0].startswith("in listener closed after it was registered")


def test_input_paces_a_clip_by_the_wall_clock(monkeypatch):
    """QEMU does not pace D-Bus input, so a clip or silence comes out at 32,000 bytes a second
    from the guest's enable, never more than 250 ms ahead; the microphone is not paced here."""
    now = [100.0]
    monkeypatch.setattr(q.time, "monotonic", lambda: now[0])
    stats = q.Stats()
    inp = q.Input(stats)
    inp.clip = bytes(64000)
    inp.enable(True)
    assert inp.read(1000) == b""  # nothing is due at the start
    now[0] = 100.01
    assert len(inp.read(1000)) == 320  # 10 ms of 16 kHz mono
    now[0] = 102.0  # a late reader catches up by at most 250 ms
    assert len(inp.read(100000)) == q.Input.RATE_SLACK
    assert inp.read(100000) == b""
    now[0] = 102.5
    assert len(inp.read(5)) == 4  # whole samples only
    inp.enable(False)
    inp.enable(True)
    assert inp.read(1000) == b""  # a new capture starts its clock again
    live = q.Input(stats)
    live.live = True
    live.buf += bytes(5000)
    assert len(live.read(4000)) == 4000  # the microphone paces itself
    live.enable(True)
    assert live.read(4000) == b""  # audio that waited while nobody recorded is dropped


def test_in_copy_holds_exactly_what_the_guest_was_handed(tmp_path):
    """--in-copy writes every byte a Read returned, in order, and nothing a Read did not."""
    import wave

    inp = q.Input(q.Stats())
    inp.live = True
    path = tmp_path / "fed.wav"
    inp.copy = wave.open(str(path), "wb")
    inp.copy.setnchannels(1)
    inp.copy.setsampwidth(2)
    inp.copy.setframerate(16000)
    inp.buf += bytes(range(256)) * 4
    handed = inp.read(300) + inp.read(5000) + inp.read(100)
    assert len(handed) == 1024
    inp.stop()
    assert inp.copy is None
    with wave.open(str(path), "rb") as w:
        assert w.readframes(w.getnframes()) == handed


@pytest.mark.parametrize("stopped", [False, True])
def test_only_unexpected_mic_eof_fails_the_run(stopped):
    import io
    from unittest.mock import MagicMock

    stats = q.Stats()
    inp = q.Input(stats)
    inp.live = True
    inp.proc = MagicMock(stdout=io.BytesIO(bytes(640)))
    inp.proc.poll.return_value = None
    if stopped:
        inp.stop()
    inp._pump()
    assert stats.snapshot() == {"mic_bytes": 640, "mic_eof": 1}
    assert bool(stats.failed) == (not stopped)


def test_broken_speaker_pipe_fails_the_run():
    from unittest.mock import MagicMock

    stats = q.Stats()
    out = q.Output(stats, None, 0)
    out.player = MagicMock()
    out.player.stdin.flush.side_effect = BrokenPipeError
    out.write(bytes(640))
    assert stats.snapshot()["speaker_gone"] == 1
    assert stats.failed


@pytest.mark.parametrize("rc", [0, 1])
def test_speaker_status_on_close(rc):
    from unittest.mock import MagicMock

    stats = q.Stats()
    out = q.Output(stats, None, 0)
    out.player = MagicMock()
    out.player.wait.return_value = rc
    out.close()
    assert bool(stats.failed) == (rc != 0)


@pytest.mark.parametrize("which", ["out-wav", "in-copy"])
def test_recordings_are_private_new_files(tmp_path, which):
    """--out-wav and --in-copy hold room audio: each is a new file, mode 0600, and an existing
    path or a symlink is refused (never overwritten, never followed)."""
    import os
    import stat

    def open_it(path):
        if which == "out-wav":
            out = q.Output(q.Stats(), str(path), None)
            out.init({"nchannels": 2, "freq": 48000})
            out.close()
        else:
            inp = q.Input(q.Stats())
            inp.open_copy(str(path))
            inp.stop()

    fresh = tmp_path / "fresh.wav"
    open_it(fresh)
    assert stat.S_IMODE(fresh.stat().st_mode) == 0o600
    existing = tmp_path / "existing.wav"
    existing.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        open_it(existing)
    assert existing.read_bytes() == b"keep"
    target = tmp_path / "elsewhere.wav"
    link = tmp_path / "link.wav"
    os.symlink(target, link)
    with pytest.raises(OSError):
        open_it(link)
    assert not target.exists()


@pytest.mark.parametrize("flag", ["--out-wav", "--in-copy"])
def test_main_refuses_an_existing_recording_path_before_connecting(tmp_path, flag):
    import os

    existing = tmp_path / "existing.wav"
    existing.write_bytes(b"keep")
    link = tmp_path / "link.wav"
    os.symlink(tmp_path / "elsewhere.wav", link)
    for path in (existing, link):
        assert q.main(["--qmp", str(tmp_path / "no-qmp.sock"), flag, str(path)]) == 2
    assert existing.read_bytes() == b"keep"
    assert not (tmp_path / "elsewhere.wav").exists()
