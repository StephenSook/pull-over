#!/usr/bin/env python3
"""Mock of the QNX bridge, for building and testing clients on a Mac.

This is NOT the bridge and runs nothing on QNX. It serves state protocol v1
(docs/STATE-PROTOCOL.md) from a replay file at real speed:

  GET  /state       Server-Sent Events: a `state` event on every change and a
                    heartbeat comment every 250 ms
  GET  /state.json  the latest state object
  GET  /health      {"v":1,"boot_id":"...","uptime_ms":N}
  POST /settings    {"v":1,"side":"right"|"left"} -> 202 {"accepted":..,"reason":..}
                    (refused while a SIREN is active)

Every object it serves has `source` set to REPLAY, a fresh `boot_id` and its
own `seq` (so looping the file never makes seq go backwards).

Fault switches for client tests (times from server start):
  --stall-at-ms N --stall-for-ms M   stop writing to /state streams (socket stays open)
  --bad-json-at-ms N                 send one malformed state event to each open stream

Usage:
  python3 -I host/mock_bridge.py --replay mobile/ios/PullOver/Resources/PLACEHOLDER-ios-replay-not-a-real-run.jsonl
Stdlib only. Ctrl+C or SIGTERM stops it.
"""

from __future__ import annotations

import argparse
import json
import secrets
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# Default: the iOS app's placeholder replay (invented, not a real QNX run).
DEFAULT_REPLAY = Path(__file__).resolve().parent.parent / "mobile/ios/PullOver/Resources/PLACEHOLDER-ios-replay-not-a-real-run.jsonl"
HEARTBEAT_S = 0.25


def load_replay(path: Path) -> list[tuple[int, dict]]:
    lines: list[tuple[int, dict]] = []
    last_t = -1
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        obj = json.loads(raw)
        if not isinstance(obj, dict) or not isinstance(obj.get("t_ms"), int):
            raise ValueError(f"{path}:{number}: each line needs an object with an integer t_ms")
        t = obj.pop("t_ms")
        if t < last_t:
            raise ValueError(f"{path}:{number}: t_ms went backwards")
        last_t = t
        lines.append((t, obj))
    if not lines:
        raise ValueError(f"{path}: no lines")
    return lines


class Player:
    """Advances through the replay at real speed and holds the current object."""

    def __init__(self, lines: list[tuple[int, dict]], loop: bool = True,
                 stall_at_ms: int | None = None, stall_for_ms: int | None = None,
                 bad_json_at_ms: int | None = None) -> None:
        self.lines = lines
        self.loop = loop
        self.stall_at_ms = stall_at_ms
        self.stall_for_ms = stall_for_ms
        self.bad_json_at_ms = bad_json_at_ms
        self.boot_id = secrets.token_hex(4)
        self.started = time.monotonic()
        self.changed = threading.Condition()
        self.seq = 0
        self.base: dict | None = None
        self.current: dict | None = None
        self.side_override: str | None = None
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self._run, name="replay", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stopping.set()
        with self.changed:
            self.changed.notify_all()

    def uptime_ms(self) -> int:
        return int((time.monotonic() - self.started) * 1000)

    def stalled(self) -> bool:
        if self.stall_at_ms is None:
            return False
        t = self.uptime_ms()
        if t < self.stall_at_ms:
            return False
        return self.stall_for_ms is None or t < self.stall_at_ms + self.stall_for_ms

    def bad_json_due(self) -> bool:
        # A 500 ms window: streams open at that moment get one bad event, and a
        # client that reconnects afterwards gets clean data again.
        if self.bad_json_at_ms is None:
            return False
        return self.bad_json_at_ms <= self.uptime_ms() < self.bad_json_at_ms + 500

    def snapshot(self) -> tuple[int, dict | None]:
        with self.changed:
            return self.seq, self.current

    def request_side(self, side: str) -> tuple[bool, str]:
        with self.changed:
            if self.current is not None and self.current.get("state") == "SIREN":
                return False, "warning active"
            self.side_override = side
            if self.base is not None:
                self._publish(self.base)
            return True, f"side set to {side}"

    def _publish(self, obj: dict) -> None:
        # Caller holds self.changed.
        self.base = obj
        out = dict(obj)
        self.seq += 1
        out.update({"v": 1, "seq": self.seq, "boot_id": self.boot_id, "source": "REPLAY"})
        if self.side_override:
            out["side"] = self.side_override
        self.current = out
        self.changed.notify_all()

    def _run(self) -> None:
        epoch = self.started
        while not self.stopping.is_set():
            for t_ms, obj in self.lines:
                delay = epoch + t_ms / 1000 - time.monotonic()
                if delay > 0 and self.stopping.wait(delay):
                    return
                with self.changed:
                    self._publish(obj)
            if not self.loop:
                return
            epoch = time.monotonic() + 1.0


def make_handler(player: Player):
    class Handler(BaseHTTPRequestHandler):
        server_version = "PullOverMockBridge/1"

        def log_message(self, fmt: str, *args) -> None:
            sys.stderr.write(f"mock_bridge {self.address_string()} {fmt % args}\n")

        def _json(self, status: int, body: dict) -> None:
            data = json.dumps(body, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802 (http.server naming)
            path = self.path.split("?", 1)[0]
            if path == "/state":
                self._stream()
            elif path == "/state.json":
                _, current = player.snapshot()
                if current is None:
                    self._json(503, {"error": "no state yet"})
                else:
                    self._json(200, current)
            elif path == "/health":
                self._json(200, {"v": 1, "boot_id": player.boot_id, "uptime_ms": player.uptime_ms()})
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path.split("?", 1)[0] != "/settings":
                self._json(404, {"error": "not found"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(min(length, 4096)) if length > 0 else b""
            try:
                body = json.loads(raw or b"null")
            except ValueError:
                body = None
            if not isinstance(body, dict) or body.get("v") != 1 or body.get("side") not in ("right", "left"):
                self._json(202, {"accepted": False, "reason": "bad request body"})
                return
            accepted, reason = player.request_side(body["side"])
            self._json(202, {"accepted": accepted, "reason": reason})

        def _write(self, text: str) -> None:
            self.wfile.write(text.encode())
            self.wfile.flush()

        def _stream(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            sent_seq = None
            sent_bad = False
            last_write = 0.0
            try:
                while not player.stopping.is_set():
                    with player.changed:
                        player.changed.wait(timeout=0.05)
                    if player.stalled():
                        continue
                    now = time.monotonic()
                    if player.bad_json_due() and not sent_bad:
                        sent_bad = True
                        self._write('event: state\ndata: {"v":1,"seq":\n\n')
                        last_write = now
                        continue
                    seq, current = player.snapshot()
                    if current is not None and seq != sent_seq:
                        self._write("event: state\ndata: " + json.dumps(current, separators=(",", ":")) + "\n\n")
                        sent_seq = seq
                        last_write = now
                    elif now - last_write >= HEARTBEAT_S:
                        self._write(f": hb {player.uptime_ms()}\n\n")
                        last_write = now
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                return

    return Handler


def _raise_interrupt(*_args) -> None:
    raise KeyboardInterrupt


def make_server(host: str, port: int, player: Player) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), make_handler(player))
    server.daemon_threads = True
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mock QNX bridge (state protocol v1) from a replay file.")
    parser.add_argument("--replay", type=Path, default=DEFAULT_REPLAY)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--no-loop", action="store_true", help="stop at the end of the file instead of looping")
    parser.add_argument("--stall-at-ms", type=int)
    parser.add_argument("--stall-for-ms", type=int)
    parser.add_argument("--bad-json-at-ms", type=int)
    args = parser.parse_args(argv)

    player = Player(load_replay(args.replay), loop=not args.no_loop, stall_at_ms=args.stall_at_ms,
                    stall_for_ms=args.stall_for_ms, bad_json_at_ms=args.bad_json_at_ms)
    server = make_server(args.host, args.port, player)
    player.start()
    signal.signal(signal.SIGTERM, _raise_interrupt)
    print(f"mock_bridge: serving {args.replay.name} (REPLAY) on http://{args.host}:{server.server_address[1]} "
          f"boot_id={player.boot_id}", file=sys.stderr, flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        player.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
