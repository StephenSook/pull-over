#!/usr/bin/env python3
"""Drive a QNX QEMU guest over its serial console, with the guest's real exit code.

Usage:
  python3 -I tools/guest.py [--sock PATH] run [--timeout S] -- <command...>
  python3 -I tools/guest.py [--sock PATH] push <local> <remote> [--exec]
  python3 -I tools/guest.py [--sock PATH] pull <remote> <local>
  python3 -I tools/guest.py [--sock PATH] login
  python3 -I tools/guest.py [--sock PATH] wait-boot [--tries N]
  python3 -I tools/guest.py [--sock PATH] selftest

The socket comes from --sock or $QNX_GUEST_SOCK. If the console shows a login
prompt, `login` and `wait-boot` sign in with $QNX_GUEST_USER / $QNX_GUEST_PASS,
which come from a gitignored local file and are never committed.

Exit codes:
  run          the guest command's own exit code (0-255)
  124          the end marker never arrived (timeout); Ctrl-C is sent to free the console
  125          harness error (socket missing, transfer hash mismatch, bad arguments)

Files move over HTTP, not over the serial line: this process serves (push) or
accepts (pull) exactly one file on 127.0.0.1, and the guest reaches it at
10.0.2.2, which QEMU user-mode networking maps to the host's loopback. Both ends
print a SHA-256 (push: of the file the guest saved, read back) and the transfer fails
unless they match.
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import http.server
import os
import re
import socket
import sys
import threading
import time
import uuid
from pathlib import Path

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
SAFE_PATH = re.compile(r"^[A-Za-z0-9_./+-]+$")
EXIT_TIMEOUT = 124
EXIT_HARNESS = 125


class HarnessError(Exception):
    pass


@contextlib.contextmanager
def console_lock(sock_path: str):
    """One client on a serial console at a time, across processes."""
    with open(sock_path + ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _clean(raw: bytes) -> str:
    return ANSI.sub("", raw.decode("utf-8", "replace")).replace("\r", "")


def new_lines(text: str, begin: str, end_re: re.Pattern, done: int) -> list[str]:
    """The command's complete output lines after the first `done` of them, as the console has
    printed so far: after the line that is exactly `begin`, before the end marker. The last
    piece of `text` may still be growing, so it is left for a later call; once the marker is
    there, a last piece before it is a line the command ended without a newline."""
    m = end_re.search(text)
    lines = text[: m.start() if m else len(text)].split("\n")
    if not m or not lines[-1]:
        lines.pop()
    start = next((i + 1 for i, ln in enumerate(lines) if ln.strip() == begin), None)
    return [] if start is None else lines[start + done:]


def run(sock_path: str, command: str, timeout: float, on_line=None) -> tuple[int, str]:
    """Run one shell command in the guest. Returns (rc, output).

    With on_line, each complete output line is also passed to on_line(line) as soon as the
    console prints it (a film take shows a helper's lines as they happen)."""
    if not os.path.exists(sock_path):
        raise HarnessError(f"serial socket not found: {sock_path}")
    tag = uuid.uuid4().hex[:10]
    # The marker counts only once its newline has arrived: a status's last digits
    # can come in a later read ("rc=1" then "1" for 11). It need not start a line: it follows
    # output that had no newline at its end. The echoed command has no digits after "rc=".
    begin, end_re = f"B{tag}", re.compile(rf"E{tag} rc=(\d+)[ \t]*\n")
    with console_lock(sock_path):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.connect(sock_path)
        s.settimeout(0.3)
        try:  # drain whatever the console printed before we arrived
            while s.recv(65536):
                pass
        except socket.timeout:
            pass
        s.sendall(f"echo {begin}; {command}; echo E{tag} rc=$?\r".encode())
        buf = b""
        shown = 0
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                chunk = s.recv(65536)
            except socket.timeout:
                continue
            if not chunk:
                break
            buf += chunk
            if on_line is not None:
                for ln in new_lines(_clean(buf), begin, end_re, shown):
                    on_line(ln)
                    shown += 1
            if end_re.search(_clean(buf)):
                break
        text = _clean(buf)
        m = end_re.search(text)
        if not m:
            s.sendall(b"\x03")  # free the console for the next caller
            time.sleep(0.5)
            s.close()
            return EXIT_TIMEOUT, text[-3000:]
        s.close()
    lines = text[: m.start()].split("\n")
    out, on = [], False
    for ln in lines:
        if not on and ln.strip() == begin:
            on = True
            continue
        if on:
            out.append(ln)
    return int(m.group(1)), "\n".join(out).rstrip("\n")


SECRET_LINE = re.compile(r"\A[A-Za-z0-9]{1,64}\Z")


SECRET_PATH = re.compile(r"\A/tmp/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+\Z")


def put_secret(sock_path: str, local: Path, remote: str, timeout: float) -> int:
    """Writes the first line of `local` into `remote` in the guest, root-owned, mode 0400,
    over the serial console with the guest's echo off.

    `remote` must be /tmp/<folder>/<file>. /tmp is sticky, so once root owns <folder> no
    other user can rename, replace or plant anything in it. The folder must not exist (it is
    made, root, 0700) or must already be a real folder owned by root with mode 0700; anything
    else (a symlink, another user's folder) is refused with exit code 3, never repaired. The
    line goes from this process into `sudo sh`'s stdin and into a new file inside that folder
    (created with O_EXCL: set -C), which is then renamed into place: no copy outside it, no
    HTTP server, nothing echoed, never printed. The line is sent only after the privileged
    helper itself prints its ready marker, which it does after its folder checks and just
    before it reads: a helper that refuses never gets the line, so it can never be left for
    the login shell to echo or run (Codex round 3). Returns the guest command's exit code.
    """
    if not SECRET_PATH.match(remote):
        raise HarnessError("put-secret: the remote path must be /tmp/<folder>/<file>")
    line = local.read_text().splitlines()[0].strip() if local.exists() else ""
    if not SECRET_LINE.match(line):
        raise HarnessError("put-secret: the first line must be 1 to 64 letters or digits")
    folder = remote.rsplit("/", 1)[0]
    tag = uuid.uuid4().hex[:10]
    begin, ready = f"B{tag}", f"H{tag}"
    # The marker counts only once its newline has arrived: a status's last digits
    # can come in a later read ("rc=1" then "1" for 11).
    end_re = re.compile(rf"^E{tag} rc=(\d+)[ \t]*\n", re.M)
    # In single quotes the login shell expands nothing; sh does. No single quote inside.
    script = (f"umask 077; d={folder}; "
              "if [ -L $d ]; then echo REFUSED-LINK; exit 3; fi; "
              "if [ -e $d ]; then set -- $(ls -ldn $d); "
              "[ -d $d ] && [ \"$1\" = drwx------ ] && [ \"$3\" = 0 ] || { echo REFUSED-FOLDER; exit 3; }; "
              "else mkdir -m 700 $d || exit 3; fi; "
              f"f=$d/.new.$$; set -C; echo {ready}; "
              "IFS= read -r l && printf \"%s\\n\" \"$l\" > $f && chmod 400 $f && "
              f"mv -f $f {remote}")
    command = (f"echo {begin}; stty -echo; sudo -n sh -c '{script}'; r=$?; stty echo; "
               f"echo E{tag} rc=$r")
    with console_lock(sock_path):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.connect(sock_path)
        sock.settimeout(0.3)
        try:
            while sock.recv(65536):
                pass
        except socket.timeout:
            pass
        sock.sendall(command.encode() + b"\r")
        buf, sent = b"", False
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                chunk = sock.recv(65536)
            except socket.timeout:
                continue
            if not chunk:
                break
            buf += chunk
            text = _clean(buf)
            if not sent and re.search(rf"^{ready}\s*$", text, re.M):
                sock.sendall(line.encode() + b"\r")  # echo is off in the guest now
                sent = True
            if end_re.search(text):
                break
        m = end_re.search(_clean(buf))
        if not m:
            sock.sendall(b"\x03")
            time.sleep(0.5)
            sock.sendall(b"stty echo\r")
            sock.close()
            print("put-secret: end marker not seen", file=sys.stderr)
            return EXIT_TIMEOUT
        sock.close()
    if line in _clean(buf):
        print("put-secret: the guest echoed the line; treat it as exposed", file=sys.stderr)
        return EXIT_HARNESS
    print(f"put-secret {remote} rc={m.group(1)} (not shown)")
    return int(m.group(1))


class _OneFile(http.server.BaseHTTPRequestHandler):
    payload: bytes = b""
    received: bytes | None = None

    def log_message(self, *args):  # keep the terminal quiet
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", str(len(self.payload)))
        self.end_headers()
        self.wfile.write(self.payload)

    def do_PUT(self):
        n = int(self.headers.get("Content-Length", "0"))
        type(self).received = self.rfile.read(n)
        self.send_response(204)
        self.end_headers()


@contextlib.contextmanager
def one_file_server(handler):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()


def _check_path(p: str) -> None:
    if not SAFE_PATH.match(p):
        raise HarnessError(f"guest path has characters this tool will not quote: {p!r}")


def push(sock_path: str, local: Path, remote: str, make_exec: bool, timeout: float) -> int:
    _check_path(remote)
    data = local.read_bytes()
    want = hashlib.sha256(data).hexdigest()
    handler = type("PushHandler", (_OneFile,), {"payload": data})
    with one_file_server(handler) as port:
        code = (
            "import urllib.request,hashlib;"
            f"d=urllib.request.urlopen(\"http://10.0.2.2:{port}/f\",timeout=120).read();"
            f"f=open(\"{remote}\",\"wb\");f.write(d);f.close();"
            f"print(\"SHA\",hashlib.sha256(open(\"{remote}\",\"rb\").read()).hexdigest())"
        )
        rc, out = run(sock_path, f"python3 -c '{code}'", timeout)
    if rc != 0:
        print(out, file=sys.stderr)
        return rc
    got = re.search(r"SHA ([0-9a-f]{64})", out)
    if not got or got.group(1) != want:
        print(f"push: hash mismatch (local {want}, guest {got.group(1) if got else 'none'})", file=sys.stderr)
        return EXIT_HARNESS
    if make_exec:
        rc, out = run(sock_path, f"chmod +x {remote}", 30)
        if rc != 0:
            print(out, file=sys.stderr)
            return rc
    print(f"pushed {local} -> {remote} sha256 {want}")
    return 0


def pull(sock_path: str, remote: str, local: Path, timeout: float) -> int:
    _check_path(remote)
    handler = type("PullHandler", (_OneFile,), {"received": None})
    with one_file_server(handler) as port:
        code = (
            "import urllib.request,hashlib;"
            f"d=open(\"{remote}\",\"rb\").read();"
            f"urllib.request.urlopen(urllib.request.Request(\"http://10.0.2.2:{port}/f\",data=d,method=\"PUT\"),timeout=120);"
            "print(\"SHA\",hashlib.sha256(d).hexdigest())"
        )
        rc, out = run(sock_path, f"python3 -c '{code}'", timeout)
    if rc != 0:
        print(out, file=sys.stderr)
        return rc
    data = handler.received
    got = re.search(r"SHA ([0-9a-f]{64})", out)
    if data is None or not got or hashlib.sha256(data).hexdigest() != got.group(1):
        print("pull: nothing received or hash mismatch", file=sys.stderr)
        return EXIT_HARNESS
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_bytes(data)
    print(f"pulled {remote} -> {local} sha256 {got.group(1)}")
    return 0


def login(sock_path: str, timeout: float = 60) -> int:
    """Log the serial console in if it shows a login prompt.

    The user and password come from $QNX_GUEST_USER and $QNX_GUEST_PASS (set from a
    gitignored file, never committed). Returns 0 once a shell prompt answers.
    """
    user, pw = os.environ.get("QNX_GUEST_USER"), os.environ.get("QNX_GUEST_PASS")
    if not os.path.exists(sock_path):
        raise HarnessError(f"serial socket not found: {sock_path}")
    with console_lock(sock_path):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.connect(sock_path)
        s.settimeout(0.3)

        def read_for(seconds: float) -> str:
            buf, end = b"", time.monotonic() + seconds
            while time.monotonic() < end:
                try:
                    chunk = s.recv(65536)
                except socket.timeout:
                    continue
                if not chunk:
                    break
                buf += chunk
            return _clean(buf)

        read_for(0.5)
        s.sendall(b"\r")
        seen = read_for(2.0)
        tail = seen.rstrip().split("\n")[-1] if seen.strip() else ""
        if tail.endswith(("$", "#")):
            s.close()
            return 0
        if "login:" not in tail:
            s.close()
            raise HarnessError(f"console shows neither a prompt nor a login: {tail[-80:]!r}")
        if not user or not pw:
            s.close()
            raise HarnessError("login prompt seen but QNX_GUEST_USER / QNX_GUEST_PASS are not set")
        s.sendall(user.encode() + b"\r")
        seen = read_for(2.0)
        if "Password:" not in seen:
            s.close()
            raise HarnessError("no password prompt after the user name")
        s.sendall(pw.encode() + b"\r")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            seen = read_for(1.0)
            if "Login incorrect" in seen:
                s.close()
                raise HarnessError("login refused")
            last = seen.rstrip().split("\n")[-1] if seen.strip() else ""
            if last.endswith(("$", "#")):
                s.close()
                return 0
            s.sendall(b"\r")
        s.close()
    return EXIT_TIMEOUT


def selftest(sock_path: str) -> int:
    """Prove the wrapper reports the guest's real exit code, red and green."""
    cases = [("true", 0), ("false", 1), ("sh -c 'exit 7'", 7), ("echo hello-guest", 0),
             ("(exit 11)", 11), ("sh -c 'exit 137'", 137), ("(exit 255)", 255)]
    ok = True
    for cmd, want in cases:
        rc, out = run(sock_path, cmd, 30)
        good = rc == want and (cmd != "echo hello-guest" or out.strip() == "hello-guest")
        ok &= good
        print(f"{'PASS' if good else 'FAIL'} {cmd!r} rc={rc} want={want} out={out.strip()[:60]!r}")
    rc, _ = run(sock_path, "sleep 8", 2)
    good = rc == EXIT_TIMEOUT
    ok &= good
    print(f"{'PASS' if good else 'FAIL'} timeout path rc={rc} want={EXIT_TIMEOUT}")
    rc, out = run(sock_path, "echo recovered", 30)
    good = rc == 0 and out.strip() == "recovered"
    ok &= good
    print(f"{'PASS' if good else 'FAIL'} console free after timeout rc={rc}")
    return 0 if ok else 1


LOCAL_ENV = Path(__file__).resolve().parents[1] / ".private" / "guest.env"


def local_env(env_file: Path = LOCAL_ENV) -> dict[str, str]:
    """The QNX_GUEST_* values of the gitignored .private/guest.env ("export" is optional)."""
    if not env_file.exists():
        return {}
    found = (re.match(r'^\s*(?:export\s+)?(QNX_GUEST_[A-Z_]+)="?([^"]*)"?\s*$', line)
             for line in env_file.read_text().splitlines())
    return {m.group(1): m.group(2) for m in found if m}


def load_local_env() -> None:
    """Fill unset QNX_GUEST_* variables from the repo's .private/guest.env."""
    for name, value in local_env().items():
        if not os.environ.get(name):
            os.environ[name] = value


def main(argv: list[str]) -> int:
    load_local_env()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sock", default=os.environ.get("QNX_GUEST_SOCK"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("--timeout", type=float, default=120)
    p.add_argument("command", nargs=argparse.REMAINDER)
    p = sub.add_parser("push")
    p.add_argument("local", type=Path)
    p.add_argument("remote")
    p.add_argument("--exec", action="store_true")
    p.add_argument("--timeout", type=float, default=300)
    p = sub.add_parser("pull")
    p.add_argument("remote")
    p.add_argument("local", type=Path)
    p.add_argument("--timeout", type=float, default=300)
    p = sub.add_parser("put-secret")
    p.add_argument("local", type=Path)
    p.add_argument("remote")
    p.add_argument("--timeout", type=float, default=60)
    sub.add_parser("login")
    p = sub.add_parser("wait-boot")
    p.add_argument("--tries", type=int, default=40)
    sub.add_parser("selftest")
    a = ap.parse_args(argv)
    if not a.sock:
        print("no socket: pass --sock or set QNX_GUEST_SOCK", file=sys.stderr)
        return EXIT_HARNESS
    try:
        if a.cmd == "run":
            cmd = a.command[1:] if a.command[:1] == ["--"] else a.command
            if not cmd:
                print("run: no command", file=sys.stderr)
                return EXIT_HARNESS
            rc, out = run(a.sock, " ".join(cmd), a.timeout)
            if out:
                print(out)
            if rc == EXIT_TIMEOUT:
                print("guest: end marker not seen before timeout", file=sys.stderr)
            return rc
        if a.cmd == "push":
            return push(a.sock, a.local, a.remote, a.exec, a.timeout)
        if a.cmd == "pull":
            return pull(a.sock, a.remote, a.local, a.timeout)
        if a.cmd == "put-secret":
            return put_secret(a.sock, a.local, a.remote, a.timeout)
        if a.cmd == "login":
            return login(a.sock)
        if a.cmd == "wait-boot":
            for _ in range(a.tries):
                if os.path.exists(a.sock):
                    try:
                        if login(a.sock, 20) == 0:
                            rc, out = run(a.sock, "uname -a", 10)
                            if rc == 0 and "QNX" in out:
                                print(out)
                                return 0
                    except HarnessError as e:
                        if "refused" in str(e) or "not set" in str(e):
                            raise
                time.sleep(3)
            print("guest did not answer", file=sys.stderr)
            return EXIT_TIMEOUT
        if a.cmd == "selftest":
            return selftest(a.sock)
    except HarnessError as e:
        print(f"harness: {e}", file=sys.stderr)
        return EXIT_HARNESS
    return EXIT_HARNESS


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
