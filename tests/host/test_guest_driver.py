"""tools/guest.py against a stand-in serial console that runs each command in a local shell.

The console echoes the command line it was sent, then sends what the shell prints, as the
guest's console does. Checked here: a command whose output has no newline at its end still
returns its own status and output, a streaming caller never sees the end marker, and a pushed
file counts only when the file the guest saved has the right bytes.
"""

from __future__ import annotations

import importlib.util
import os
import socket
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("guest_driver", ROOT / "tools" / "guest.py")
guest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guest)


@pytest.fixture
def console():
    """The path of a console socket that serves any number of commands, one connection each."""
    with tempfile.TemporaryDirectory(dir="/tmp") as d:
        path = str(Path(d) / "serial.sock")
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(path)
        srv.listen(4)

        def serve() -> None:
            while True:
                try:
                    conn, _ = srv.accept()
                except OSError:
                    return
                got = b""
                while not got.endswith(b"\r"):
                    got += conn.recv(4096)
                # 10.0.2.2 is this host as a QEMU guest sees it.
                line = got.decode().rstrip("\r")
                out = subprocess.run(["sh", "-c", line.replace("10.0.2.2", "127.0.0.1")], stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT).stdout
                conn.sendall(f"$ {line}\r\n".encode() + out.replace(b"\n", b"\r\n"))
                conn.close()

        threading.Thread(target=serve, daemon=True).start()
        yield path
        srv.close()


@pytest.mark.parametrize("command, rc, out", [
    ("printf ok", 0, "ok"),
    ("printf ok; sh -c 'exit 11'", 11, "ok"),
    ("printf 'a\\nb'", 0, "a\nb"),
    ("echo ok", 0, "ok"),
    ("true", 0, ""),
])
def test_status_and_output_with_or_without_a_last_newline(console, command, rc, out):
    assert guest.run(console, command, 5) == (rc, out)


@pytest.mark.parametrize("command, want", [
    ("echo one; echo two", ["one", "two"]),
    ("echo one; printf two", ["one", "two"]),
    ("printf one", ["one"]),
    ("true", []),
])
def test_a_streaming_caller_gets_the_output_and_never_the_end_marker(console, command, want):
    seen: list[str] = []
    assert guest.run(console, command, 5, on_line=seen.append)[0] == 0
    assert seen == want


def test_push_checks_the_file_the_guest_saved(console, tmp_path):
    src = tmp_path / "clip.bin"
    src.write_bytes(os.urandom(200_000))
    dst = tmp_path / "saved.bin"
    assert guest.push(console, src, str(dst), False, 20) == 0
    assert dst.read_bytes() == src.read_bytes()
    # /dev/null takes every byte and keeps none: the download is whole, the saved file is not.
    assert guest.push(console, src, "/dev/null", False, 20) == guest.EXIT_HARNESS


@pytest.mark.parametrize("line", ['export QNX_GUEST_SOCK="{}"', "QNX_GUEST_SOCK={}", 'QNX_GUEST_SOCK="{}"'])
def test_the_tests_find_the_guest_the_driver_talks_to(line, tmp_path, monkeypatch):
    """Every form of guest.env that the driver takes: the log header and the live tests too."""
    monkeypatch.syspath_prepend(str(ROOT / "tests" / "target"))
    monkeypatch.syspath_prepend(str(ROOT / "host"))
    monkeypatch.delenv("QNX_GUEST_SOCK", raising=False)
    (tmp_path / "tools").symlink_to(ROOT / "tools")
    (tmp_path / ".private").mkdir()
    (tmp_path / ".private" / "guest.env").write_text(line.format(tmp_path / "guest" / "serial.sock") + "\n")
    (tmp_path / "guest").mkdir()
    (tmp_path / "guest" / "qemu.pid").write_text(f"{os.getpid()}\n")
    import live
    import run
    import snd_check
    for mod in (run, live, snd_check):
        monkeypatch.setattr(mod, "ROOT", tmp_path)
    assert live.qemu_pid() == os.getpid()
    assert snd_check.guest_dir() == tmp_path / "guest"
    assert "unknown" not in run.qemu_header().splitlines()[0]
