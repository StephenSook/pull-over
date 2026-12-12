"""tools/guest.py must report a guest exit status of two or more digits whole.

The serial console can deliver the end marker in two pieces: "E<tag> rc=1" and, a
moment later, "1\r\n" for status 11. The marker may only count once its newline has
arrived, or the wrapper returns 1 for 11. A stand-in console on a Unix socket sends
the marker split like that, so this runs on the host with no guest.
"""

from __future__ import annotations

import importlib.util
import re
import socket
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("guest", ROOT / "tools" / "guest.py")
guest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guest)


def _console(path: str, status: str, split_at: int) -> threading.Thread:
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(path)
    srv.listen(1)

    def serve() -> None:
        conn, _ = srv.accept()
        got = b""
        while not got.endswith(b"\r"):
            got += conn.recv(4096)
        cmd = got.decode()
        begin = re.search(r"echo (B[0-9a-f]+);", cmd).group(1)
        tag = re.search(r"echo E([0-9a-f]+) rc=", cmd).group(1)
        marker = f"E{tag} rc={status}\r\n".encode()
        conn.sendall(f"{begin}\r\n".encode() + marker[:split_at])
        time.sleep(0.4)
        conn.sendall(marker[split_at:])
        time.sleep(0.2)
        conn.close()
        srv.close()

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    return t


def _run(status: str) -> int:
    with tempfile.TemporaryDirectory() as d:
        path = str(Path(d) / "serial.sock")
        marker_len = len("E0123456789 rc=")
        t = _console(path, status, marker_len + 1)  # first digit only, then the rest
        rc, _ = guest.run(path, "true", 10)
        t.join(5)
        return rc


def test_two_digit_status_split_across_reads() -> None:
    assert _run("11") == 11


def test_three_digit_status_split_across_reads() -> None:
    assert _run("137") == 137


def test_one_digit_status_still_whole() -> None:
    assert _run("7") == 7
