#!/usr/bin/env python3
"""QEMU's sound card to named Mac devices, through QEMU's D-Bus audio backend.

    python3 -I host/qemu_dbus_audio.py --qmp <guest dir>/qmp.sock \\
        [--mic "MacBook Pro Microphone" | --in-wav clip.wav] \\
        [--speaker "MacBook Pro Speakers"] [--out-wav played.wav] [--in-copy fed.wav] [--seconds N]

Why: QEMU 11's coreaudio backend has no input at all (audio/coreaudio.m sets max_voices_in to 0)
and always plays to whatever output macOS has as its default. Its dbus backend instead hands
every capture read and every playback write of the guest's sound card to a peer over D-Bus.
This program is that peer. It reads the named microphone (host/mic16k.swift, 16 kHz mono) for
the guest's capture stream and sends the guest's playback to a WAV file and/or the named
speaker (ffmpeg's audiotoolbox output, by index from host/macaudio.py), so QNX io-snd records
from and plays to devices chosen by name, never "default". With neither --mic nor --in-wav the
guest records silence; with neither --speaker nor --out-wav its playback is only counted.

The guest must run with (tools/qemu/run-po.sh takes these in QEMU_EXTRA):

    -display dbus,p2p=yes -qmp unix:qmp.sock,server=on,wait=off
    -audiodev dbus,id=snd0,in.frequency=16000,in.channels=1,in.format=s16,
              out.frequency=48000,out.channels=2,out.format=s16
    -device virtio-sound-pci,audiodev=snd0

How (QEMU's ui/dbus-display1.xml and audio/dbusaudio.c at v11.1.4): one end of a socket pair
goes to QEMU through QMP getfd, and QMP add_client (protocol "@dbus-display") makes it a
peer-to-peer D-Bus connection. On it we call org.qemu.Display1.Audio.RegisterInListener and
RegisterOutListener, each passing one end of a new socket pair; on the other end QEMU calls us
at /org/qemu/Display1/AudioInListener (Init, SetEnabled, Read) and AudioOutListener (Init,
SetEnabled, Write). QEMU waits for each Read reply on its main thread, so every call is
answered at once from what is already buffered. The D-Bus wire format is written here (only
the types these calls use), so nothing outside the standard library is needed.

Prints one "dbus-audio:" status line a second (counts of calls and bytes). Exit 0 when it ran
for --seconds (or until SIGINT/SIGTERM) with both listeners registered.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

# ---------------------------------------------------------------- D-Bus wire format (LE) --

_FIXED = {"y": "B", "b": "I", "n": "h", "q": "H", "i": "i", "u": "I", "x": "q", "t": "Q", "h": "I", "d": "d"}
_ALIGN = {"y": 1, "b": 4, "n": 2, "q": 2, "i": 4, "u": 4, "x": 8, "t": 8, "d": 8, "h": 4,
          "s": 4, "o": 4, "g": 1, "v": 1, "a": 4, "(": 8, "{": 8}

METHOD_CALL, METHOD_RETURN, ERROR, SIGNAL = 1, 2, 3, 4
NO_REPLY_EXPECTED = 0x1
F_PATH, F_INTERFACE, F_MEMBER, F_ERROR_NAME, F_REPLY_SERIAL = 1, 2, 3, 4, 5
F_DESTINATION, F_SENDER, F_SIGNATURE, F_UNIX_FDS = 6, 7, 8, 9
_FIELD_TYPE = {F_PATH: "o", F_INTERFACE: "s", F_MEMBER: "s", F_ERROR_NAME: "s", F_REPLY_SERIAL: "u",
               F_DESTINATION: "s", F_SENDER: "s", F_SIGNATURE: "g", F_UNIX_FDS: "u"}


def _align(n: int, a: int) -> int:
    return (n + a - 1) & ~(a - 1)


def _end(sig: str, i: int) -> int:
    c = sig[i]
    if c == "a":
        return _end(sig, i + 1)
    if c in "({":
        close = ")" if c == "(" else "}"
        j = i + 1
        while sig[j] != close:
            j = _end(sig, j)
        return j + 1
    if c not in _ALIGN:
        raise ValueError(f"D-Bus type {c!r} is not supported here")
    return i + 1


def split_sig(sig: str) -> list[str]:
    """A signature split into its complete types ("ta{sv}" -> ["t", "a{sv}"])."""
    out, i = [], 0
    while i < len(sig):
        j = _end(sig, i)
        out.append(sig[i:j])
        i = j
    return out


class Writer:
    """Marshals values; alignment counts from the start of the message (or of the body, which
    the format places on an 8-byte boundary)."""

    def __init__(self) -> None:
        self.b = bytearray()

    def pad(self, a: int) -> None:
        self.b += b"\0" * (_align(len(self.b), a) - len(self.b))

    def put(self, t: str, v) -> None:
        c = t[0]
        if c in _FIXED:
            fmt = "<" + _FIXED[c]
            self.pad(struct.calcsize(fmt))
            self.b += struct.pack(fmt, v if c == "d" else int(v))
        elif c in "so":
            e = v.encode()
            self.pad(4)
            self.b += struct.pack("<I", len(e)) + e + b"\0"
        elif c == "g":
            e = v.encode()
            self.b += bytes([len(e)]) + e + b"\0"
        elif c == "v":
            sig, val = v
            self.put("g", sig)
            self.put(sig, val)
        elif c == "a":
            et = t[1:]
            self.pad(4)
            at = len(self.b)
            self.b += b"\0\0\0\0"
            self.pad(_ALIGN[et[0]])
            begin = len(self.b)
            if et == "y":
                self.b += bytes(v)
            elif et[0] == "{":
                kt, vt = split_sig(et[1:-1])
                for k, val in v.items():
                    self.pad(8)
                    self.put(kt, k)
                    self.put(vt, val)
            else:
                for item in v:
                    self.put(et, item)
            struct.pack_into("<I", self.b, at, len(self.b) - begin)
        elif c in "({":
            self.pad(8)
            for st, val in zip(split_sig(t[1:-1]), v, strict=True):
                self.put(st, val)
        else:
            raise ValueError(f"D-Bus type {t!r} is not supported here")


class Reader:
    def __init__(self, data: bytes, pos: int = 0) -> None:
        self.d, self.p = data, pos

    def pad(self, a: int) -> None:
        self.p = _align(self.p, a)

    def get(self, t: str):
        c = t[0]
        if c in _FIXED:
            fmt = "<" + _FIXED[c]
            self.pad(struct.calcsize(fmt))
            (v,) = struct.unpack_from(fmt, self.d, self.p)
            self.p += struct.calcsize(fmt)
            return bool(v) if c == "b" else v
        if c in "so":
            self.pad(4)
            (n,) = struct.unpack_from("<I", self.d, self.p)
            s = self.d[self.p + 4:self.p + 4 + n].decode()
            self.p += 4 + n + 1
            return s
        if c == "g":
            n = self.d[self.p]
            s = self.d[self.p + 1:self.p + 1 + n].decode()
            self.p += n + 2
            return s
        if c == "v":
            sig = self.get("g")
            return sig, self.get(sig)
        if c == "a":
            et = t[1:]
            self.pad(4)
            (n,) = struct.unpack_from("<I", self.d, self.p)
            self.p += 4
            self.pad(_ALIGN[et[0]])
            end = self.p + n
            if et == "y":
                v = bytes(self.d[self.p:end])
                self.p = end
                return v
            items = []
            while self.p < end:
                items.append(self.get(et))
            return dict(items) if et[0] == "{" else items
        if c in "({":
            self.pad(8)
            return tuple(self.get(st) for st in split_sig(t[1:-1]))
        raise ValueError(f"D-Bus type {t!r} is not supported here")


def encode_message(mtype: int, serial: int, fields: dict[int, object], sig: str = "", body: tuple = (),
                   flags: int = 0) -> bytes:
    w = Writer()
    for t, v in zip(split_sig(sig), body, strict=True):
        w.put(t, v)
    fields = dict(fields)
    if sig:
        fields[F_SIGNATURE] = sig
    h = Writer()
    for v in (ord("l"), mtype, flags, 1):
        h.put("y", v)
    h.put("u", len(w.b))
    h.put("u", serial)
    h.put("a(yv)", [(code, (_FIELD_TYPE[code], val)) for code, val in sorted(fields.items())])
    h.pad(8)
    return bytes(h.b + w.b)


class Message:
    def __init__(self, mtype: int, flags: int, serial: int, fields: dict[int, object], body: tuple) -> None:
        self.type, self.flags, self.serial, self.fields, self.body = mtype, flags, serial, fields, body

    @property
    def member(self) -> str:
        return str(self.fields.get(F_MEMBER, ""))

    @property
    def interface(self) -> str:
        return str(self.fields.get(F_INTERFACE, ""))

    @property
    def path(self) -> str:
        return str(self.fields.get(F_PATH, ""))

    @property
    def wants_reply(self) -> bool:
        return self.type == METHOD_CALL and not self.flags & NO_REPLY_EXPECTED


def decode_message(data: bytes) -> Message:
    if data[0:1] != b"l" or data[3] != 1:
        raise ValueError("not a little-endian D-Bus version 1 message")
    mtype, flags = data[1], data[2]
    body_len, serial = struct.unpack_from("<II", data, 4)
    r = Reader(data, 12)
    fields = {code: val for code, (_sig, val) in r.get("a(yv)")}
    r.pad(8)
    body_start = r.p
    if len(data) != body_start + body_len:
        raise ValueError(f"message is {len(data)} bytes, its header says {body_start + body_len}")
    sig = str(fields.get(F_SIGNATURE, ""))
    br = Reader(data[body_start:], 0)
    body = tuple(br.get(t) for t in split_sig(sig))
    return Message(mtype, flags, serial, fields, body)


def message_length(head: bytes) -> int:
    """The full length of a message from its first 16 bytes."""
    body_len, _serial, fields_len = struct.unpack_from("<III", head, 4)
    return _align(16 + fields_len, 8) + body_len


class Conn:
    """One peer-to-peer D-Bus connection over a Unix socket, as the authenticating client."""

    def __init__(self, sock: socket.socket, name: str) -> None:
        self.sock, self.name = sock, name
        self.serial = 0
        self.lock = threading.Lock()

    def _line(self) -> bytes:
        out = bytearray()
        while not out.endswith(b"\r\n"):
            c = self.sock.recv(1)
            if not c:
                raise ConnectionError(f"{self.name}: closed during authentication")
            out += c
        return bytes(out[:-2])

    def authenticate(self) -> None:
        self.sock.sendall(b"\0AUTH EXTERNAL " + str(os.getuid()).encode().hex().encode() + b"\r\n")
        line = self._line()
        if not line.startswith(b"OK "):
            raise ConnectionError(f"{self.name}: EXTERNAL authentication refused: {line!r}")
        self.sock.sendall(b"NEGOTIATE_UNIX_FD\r\n")
        line = self._line()
        if line != b"AGREE_UNIX_FD":
            raise ConnectionError(f"{self.name}: file descriptor passing refused: {line!r}")
        self.sock.sendall(b"BEGIN\r\n")

    def _recv_exact(self, n: int) -> bytes:
        out = bytearray()
        while len(out) < n:
            chunk = self.sock.recv(n - len(out))
            if not chunk:
                raise ConnectionError(f"{self.name}: closed")
            out += chunk
        return bytes(out)

    def recv(self) -> Message:
        head = self._recv_exact(16)
        return decode_message(head + self._recv_exact(message_length(head) - 16))

    def send(self, mtype: int, fields: dict[int, object], sig: str = "", body: tuple = (), flags: int = 0,
             fds: list[int] | None = None) -> int:
        with self.lock:
            self.serial += 1
            if fds:
                fields = {**fields, F_UNIX_FDS: len(fds)}
            data = encode_message(mtype, self.serial, fields, sig, body, flags)
            if fds:
                sent = socket.send_fds(self.sock, [data], fds)
                if sent != len(data):
                    self.sock.sendall(data[sent:])
            else:
                self.sock.sendall(data)
            return self.serial

    def reply(self, call: Message, sig: str = "", body: tuple = ()) -> None:
        if call.wants_reply:
            self.send(METHOD_RETURN, {F_REPLY_SERIAL: call.serial}, sig, body, NO_REPLY_EXPECTED)

    def error(self, call: Message, name: str, text: str) -> None:
        if call.wants_reply:
            self.send(ERROR, {F_REPLY_SERIAL: call.serial, F_ERROR_NAME: name}, "s", (text,), NO_REPLY_EXPECTED)


# ------------------------------------------------------------------------- audio side --

LISTENER_IFACE = {"in": "org.qemu.Display1.AudioInListener", "out": "org.qemu.Display1.AudioOutListener"}
LISTENER_PATH = {"in": "/org/qemu/Display1/AudioInListener", "out": "/org/qemu/Display1/AudioOutListener"}
WANT_IN = {"bits": 16, "is_signed": True, "is_float": False, "freq": 16000, "nchannels": 1, "be": False}
WANT_OUT = {"bits": 16, "is_signed": True, "is_float": False, "freq": 48000, "nchannels": 2, "be": False}
INIT_ARGS = ("id", "bits", "is_signed", "is_float", "freq", "nchannels", "bytes_per_frame", "bytes_per_second", "be")


class Stats:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.c: dict[str, int] = {}
        self.failed: list[str] = []

    def add(self, key: str, n: int = 1) -> None:
        with self.lock:
            self.c[key] = self.c.get(key, 0) + n

    def snapshot(self) -> dict[str, int]:
        with self.lock:
            return dict(self.c)


class PrivateWav:
    """A new WAV file only this user can read (mode 0600), for room audio. An existing path or
    a symlink is refused, never overwritten or followed (as host/framed_send.py --tee does)."""

    def __init__(self, path: str, channels: int, rate: int) -> None:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        self.file = os.fdopen(fd, "wb")
        self.wav = wave.open(self.file, "wb")
        self.wav.setnchannels(channels)
        self.wav.setsampwidth(2)
        self.wav.setframerate(rate)

    def writeframes(self, data: bytes) -> None:
        self.wav.writeframes(data)

    def close(self) -> None:
        self.wav.close()  # writes the header's sizes; a Wave_write never closes a file it was given
        self.file.close()


class Input:
    """What the guest records: the named microphone, a WAV clip, or silence.

    QEMU's D-Bus input takes whatever a Read returns and does not pace it (QEMU v11.1.4
    audio/dbusaudio.c dbus_read: its rate control is commented out), so the pace is set here.
    The microphone paces itself (it makes 16,000 samples a second). A clip or silence is
    handed out by the wall clock: 32,000 bytes a second since the guest enabled its capture,
    never more than RATE_SLACK ahead of it. Without this the guest recorded more audio than the
    time that passed (--unpaced; evidence/io-snd/snd-digital-unpaced.log).
    """

    CAP = 16000 * 2  # at most 1 s of microphone audio waits; older audio is dropped
    RATE = 16000 * 2  # bytes a second: 16 kHz mono, 16-bit
    RATE_SLACK = RATE // 4  # a late Read may catch up by at most 250 ms

    def __init__(self, stats: Stats) -> None:
        self.stats = stats
        self.buf = bytearray()
        self.lock = threading.Lock()
        self.live = False
        self.stopping = False
        self.clip: bytes | None = None
        self.pos = 0
        self.proc: subprocess.Popen | None = None
        self.t0: float | None = None
        self.given = 0
        self.paced = True  # False only for a red control run (--unpaced)
        self.copy: PrivateWav | None = None  # --in-copy: every byte handed to QEMU

    def enable(self, on: bool) -> None:
        """The guest started or stopped its capture: the clock restarts, and microphone audio
        that waited while nobody recorded is dropped (it is old)."""
        with self.lock:
            self.t0, self.given = None, 0
            if on and self.buf:
                self.stats.add("mic_dropped_bytes", len(self.buf))
                self.buf.clear()

    def _due(self, size: int) -> int:
        now = time.monotonic()
        if self.t0 is None:
            self.t0, self.given = now, 0
        due = int((now - self.t0) * self.RATE) - self.given
        if due > self.RATE_SLACK:  # the guest fell behind: skip ahead, do not burst
            self.given += due - self.RATE_SLACK
            due = self.RATE_SLACK
        n = max(0, min(size, due))
        n -= n & 1
        self.given += n
        return n

    def open_copy(self, path: str) -> None:
        """--in-copy: 16 kHz mono, a new private file."""
        self.copy = PrivateWav(path, 1, 16000)

    def start_mic(self, command: list[str]) -> None:
        self.live = True
        self.proc = subprocess.Popen(command, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        assert self.proc and self.proc.stdout
        while True:
            chunk = self.proc.stdout.read1(4096)
            if not chunk:
                self.stats.add("mic_eof")
                if not self.stopping:
                    self.stats.failed.append("microphone stream ended")
                return
            with self.lock:
                self.buf += chunk
                over = len(self.buf) - self.CAP
                if over > 0:
                    over += over & 1
                    del self.buf[:over]
                    self.stats.add("mic_dropped_bytes", over)
            self.stats.add("mic_bytes", len(chunk))

    def read(self, size: int) -> bytes:
        data = self._read(size)
        if self.copy:
            self.copy.writeframes(data)
        return data

    def _read(self, size: int) -> bytes:
        size -= size & 1
        if self.live:
            with self.lock:
                n = min(size, len(self.buf))
                n -= n & 1
                data = bytes(self.buf[:n])
                del self.buf[:n]
            return data
        if self.paced:
            with self.lock:
                size = self._due(size)
        if self.clip is not None:
            data = self.clip[self.pos:self.pos + size]
            self.pos += len(data)
            return data + bytes(size - len(data))  # silence after the clip
        return bytes(size)

    def stop(self) -> None:
        self.stopping = True
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        copy, self.copy = self.copy, None
        if copy:
            copy.close()


class Output:
    """Where the guest's playback goes: a WAV file and/or the named speaker."""

    def __init__(self, stats: Stats, wav_path: str | None, speaker_index: int | None) -> None:
        self.stats = stats
        self.wav_path, self.speaker_index = wav_path, speaker_index
        self.wav: PrivateWav | None = None
        self.player: subprocess.Popen | None = None
        self.fmt: dict[str, object] | None = None

    def init(self, fmt: dict[str, object]) -> None:
        self.fmt = fmt
        if self.wav_path and self.wav is None:
            self.wav = PrivateWav(self.wav_path, int(fmt["nchannels"]), int(fmt["freq"]))
        if self.speaker_index is not None and self.player is None:
            self.player = subprocess.Popen(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "s16le", "-ar", str(fmt["freq"]),
                 "-ch_layout", "stereo" if fmt["nchannels"] == 2 else "mono", "-i", "-",
                 "-f", "audiotoolbox", "-audio_device_index", str(self.speaker_index), "-"],
                stdin=subprocess.PIPE)

    def write(self, data: bytes) -> None:
        if self.wav:
            self.wav.writeframes(data)
        if self.player and self.player.stdin:
            try:
                self.player.stdin.write(data)
                self.player.stdin.flush()
            except BrokenPipeError:
                self.stats.add("speaker_gone")
                if not self.stats.failed:
                    self.stats.failed.append("speaker pipe closed")

    def close(self) -> None:
        if self.wav:
            self.wav.close()
            self.wav = None
        if self.player:
            if self.player.stdin:
                try:
                    self.player.stdin.close()
                except BrokenPipeError:
                    self.stats.failed.append("speaker pipe closed")
            try:
                rc = self.player.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.player.kill()
                rc = self.player.wait()
            if rc:
                self.stats.failed.append(f"speaker exited with status {rc}")


def serve_listener(conn: Conn, kind: str, inp: Input, out: Output, stats: Stats, ready: threading.Event,
                   failed: list[str]) -> None:
    """Answers QEMU's calls on one listener connection until it closes."""
    try:
        conn.authenticate()
        ready.set()
        while True:
            m = conn.recv()
            if m.type != METHOD_CALL:
                continue
            if m.interface == "org.freedesktop.DBus.Properties" and m.member == "GetAll":
                conn.reply(m, "a{sv}", ({},))
                continue
            if m.path != LISTENER_PATH[kind] or m.interface not in ("", LISTENER_IFACE[kind]):
                conn.error(m, "org.freedesktop.DBus.Error.UnknownObject", f"no {m.path} {m.interface}")
                continue
            stats.add(f"{kind}_{m.member}")
            if m.member == "Init":
                fmt = dict(zip(INIT_ARGS, m.body))
                want = WANT_IN if kind == "in" else WANT_OUT
                bad = {k: fmt.get(k) for k, v in want.items() if fmt.get(k) != v}
                if bad:
                    failed.append(f"{kind} stream format {bad} is not the one this program expects {want}")
                print(f"dbus-audio: {kind} Init " + " ".join(f"{k}={fmt[k]}" for k in INIT_ARGS[1:]), flush=True)
                if kind == "out" and not bad:
                    try:
                        out.init(fmt)
                    except OSError as e:  # --out-wav: a local failure, not QEMU closing the stream
                        failed.append(f"--out-wav: {e}")
                conn.reply(m)
            elif m.member == "Read" and kind == "in":
                data = inp.read(int(m.body[1]))
                stats.add("in_bytes", len(data))
                conn.reply(m, "ay", (data,))
            elif m.member == "Write" and kind == "out":
                data = m.body[1]
                stats.add("out_bytes", len(data))
                if out.fmt is not None:
                    out.write(data)
                conn.reply(m)
            elif m.member in ("Fini", "SetEnabled", "SetVolume"):
                if m.member == "SetEnabled":
                    print(f"dbus-audio: {kind} SetEnabled {m.body[1]}", flush=True)
                    if kind == "in":
                        inp.enable(bool(m.body[1]))
                conn.reply(m)
            else:
                conn.error(m, "org.freedesktop.DBus.Error.UnknownMethod", f"{m.member} is not handled")
    except (ConnectionError, OSError, ValueError) as e:
        stats.add(f"{kind}_closed")
        # Before or after registration, a lost listener is a failure: once QEMU's side of the
        # input is gone, QEMU hands the guest its old buffer again and again (audio/dbusaudio.c
        # dbus_read), so this program must not go on as if it were feeding the card.
        failed.append(f"{kind} listener: {e}" if not ready.is_set() else f"{kind} listener closed after it was "
                      f"registered: {e}")
        ready.set()


# --------------------------------------------------------------------------------- QMP --

def qmp_command(sock: socket.socket, f, command: str, arguments: dict | None = None, fds: list[int] | None = None) -> dict:
    data = json.dumps({"execute": command, **({"arguments": arguments} if arguments else {})}).encode() + b"\n"
    if fds:
        socket.send_fds(sock, [data], fds)
    else:
        sock.sendall(data)
    while True:
        line = f.readline()
        if not line:
            raise ConnectionError("QMP closed")
        reply = json.loads(line)
        if "return" in reply:
            return reply["return"]
        if "error" in reply:
            raise RuntimeError(f"QMP {command}: {reply['error'].get('desc')}")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--qmp", required=True, help="the guest's QMP socket (-qmp unix:<path>,server=on,wait=off)")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--mic", help="the Mac microphone the guest records, by exact name (host/mic16k.swift)")
    src.add_argument("--in-wav", help="a 16 kHz mono 16-bit WAV the guest records once, then silence")
    ap.add_argument("--speaker", help="the Mac output the guest plays through, by exact name")
    ap.add_argument("--out-wav", help="write everything the guest plays to this new WAV (mode 0600; an existing "
                                      "path or a symlink is refused)")
    ap.add_argument("--in-copy", help="write everything handed to the guest's capture to this new WAV "
                                      "(16 kHz mono, mode 0600; an existing path or a symlink is refused)")
    ap.add_argument("--seconds", type=float, default=0, help="stop after this long (0: until a signal)")
    ap.add_argument("--unpaced", action="store_true",
                    help="red control only: hand a clip or silence out as fast as QEMU reads it (QEMU's own "
                         "behaviour), so the guest records more audio than the time that passed")
    a = ap.parse_args(argv)

    here = Path(__file__).resolve().parent
    sys.path.insert(0, str(here))
    speaker_index = None
    if a.speaker:
        import macaudio

        speaker_index = macaudio.output_index(a.speaker)
        print(f"dbus-audio: speaker {a.speaker!r} (audiotoolbox index {speaker_index})", flush=True)
    stats = Stats()
    inp = Input(stats)
    inp.paced = not a.unpaced
    if a.unpaced:
        print("dbus-audio: UNPACED input (red control): a clip or silence goes out as fast as QEMU reads", flush=True)
    if a.in_wav:
        with wave.open(a.in_wav, "rb") as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (16000, 1, 2):
                print(f"dbus-audio: {a.in_wav} must be 16 kHz mono 16-bit")
                return 2
            inp.clip = w.readframes(w.getnframes())
        print(f"dbus-audio: input {a.in_wav} ({len(inp.clip) // 2} samples, then silence)", flush=True)
    for flag, path in (("--out-wav", a.out_wav), ("--in-copy", a.in_copy)):
        if path and os.path.lexists(path):
            print(f"dbus-audio: {flag} {path} already exists; it must be a new file (nothing was overwritten)")
            return 2
    out = Output(stats, a.out_wav, speaker_index)
    if a.in_copy:
        inp.open_copy(a.in_copy)

    qmp = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    qmp.connect(a.qmp)
    f = qmp.makefile("rb")
    json.loads(f.readline())  # greeting
    qmp_command(qmp, f, "qmp_capabilities")
    mine, theirs = socket.socketpair()
    qmp_command(qmp, f, "getfd", {"fdname": "po-dbus"}, [theirs.fileno()])
    theirs.close()
    qmp_command(qmp, f, "add_client", {"protocol": "@dbus-display", "fdname": "po-dbus"})
    ctl = Conn(mine, "display")
    ctl.authenticate()

    failed = stats.failed
    waiting: dict[int, str] = {}
    replies: dict[int, Message] = {}
    got = threading.Condition()

    def ctl_reader() -> None:
        try:
            while True:
                m = ctl.recv()
                if m.type in (METHOD_RETURN, ERROR):
                    with got:
                        replies[int(m.fields.get(F_REPLY_SERIAL, 0))] = m
                        got.notify_all()
                elif m.type == METHOD_CALL:
                    ctl.error(m, "org.freedesktop.DBus.Error.UnknownMethod", "this peer serves nothing here")
        except (ConnectionError, OSError, ValueError):
            with got:
                got.notify_all()

    threading.Thread(target=ctl_reader, daemon=True).start()

    for kind, method in (("in", "RegisterInListener"), ("out", "RegisterOutListener")):
        ours, qemus = socket.socketpair()
        ready = threading.Event()
        threading.Thread(target=serve_listener, args=(Conn(ours, kind), kind, inp, out, stats, ready, failed),
                         daemon=True).start()
        serial = ctl.send(METHOD_CALL, {F_PATH: "/org/qemu/Display1/Audio", F_INTERFACE: "org.qemu.Display1.Audio",
                                        F_MEMBER: method}, "h", (0,), fds=[qemus.fileno()])
        waiting[serial] = method
        with got:
            got.wait_for(lambda: serial in replies, timeout=10)
        qemus.close()
        reply = replies.get(serial)
        if reply is None or reply.type == ERROR:
            print(f"dbus-audio: {method} failed: {reply.body if reply else 'no reply'}")
            return 1
        if not ready.wait(10) or failed:
            print(f"dbus-audio: {method}: listener not up: {failed}")
            return 1
        print(f"dbus-audio: {method} ok", flush=True)

    if a.mic:
        import framed_send

        inp.start_mic([str(framed_send.mic16k()), a.mic])
        print(f"dbus-audio: microphone {a.mic!r} (host/mic16k)", flush=True)

    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    t0 = time.monotonic()
    while not stop.wait(1.0):
        s = stats.snapshot()
        print("dbus-audio: " + " ".join(f"{k}={v}" for k, v in sorted(s.items())), flush=True)
        if failed:
            break
        if a.seconds and time.monotonic() - t0 >= a.seconds:
            break
    inp.stop()
    out.close()
    if failed:
        print(f"dbus-audio: FAIL {failed}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
