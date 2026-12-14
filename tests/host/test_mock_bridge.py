"""Tests for host/mock_bridge.py, the client-development stand-in for the QNX bridge."""

from __future__ import annotations

import http.client
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))

import mock_bridge  # noqa: E402


def test_default_replay_loads():
    assert mock_bridge.load_replay(mock_bridge.DEFAULT_REPLAY)


def _line(t_ms: int, state: str, seq: int) -> str:
    replay = mock_bridge.load_replay(mock_bridge.DEFAULT_REPLAY)
    recorded = next(obj for _, obj in replay if obj["state"] == state)
    return json.dumps({**recorded, "t_ms": t_ms, "seq": seq, "source": "LIVE"})


def _start(tmp_path: Path, lines: list[str], **player_args):
    replay = tmp_path / "replay.jsonl"
    replay.write_text("\n".join(lines) + "\n")
    player = mock_bridge.Player(mock_bridge.load_replay(replay), **player_args)
    server = mock_bridge.make_server("127.0.0.1", 0, player)
    player.start()
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    return server, player


def _stop(server, player) -> None:
    player.stop()
    server.shutdown()
    server.server_close()


def _get(server, path: str):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    conn.request("GET", path)
    response = conn.getresponse()
    return response.status, response.getheader("Content-Type"), response.read()


def _post_side(server, side: str):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    conn.request("POST", "/settings", body=json.dumps({"v": 1, "side": side}), headers={"Content-Type": "application/json"})
    response = conn.getresponse()
    return response.status, json.loads(response.read())


def _read_stream(server, seconds: float) -> list[str]:
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    conn.request("GET", "/state")
    response = conn.getresponse()
    assert response.status == 200
    assert response.getheader("Content-Type").startswith("text/event-stream")
    lines: list[str] = []
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        lines.append(response.fp.readline().decode().rstrip("\n"))
    conn.close()
    return lines


def test_health_state_json_and_replay_labels(tmp_path):
    server, player = _start(tmp_path, [_line(0, "LISTENING", 7)], loop=False)
    try:
        time.sleep(0.1)
        status, _, body = _get(server, "/health")
        health = json.loads(body)
        assert status == 200 and health["v"] == 1 and health["boot_id"] == player.boot_id
        status, content_type, body = _get(server, "/state.json")
        state = json.loads(body)
        assert status == 200 and content_type == "application/json"
        # The mock renumbers seq, replaces boot_id and always labels its data REPLAY.
        assert state["source"] == "REPLAY"
        assert state["boot_id"] == player.boot_id
        assert state["seq"] == 1
        assert state["procs"] and state["qnx"]
        assert "t_ms" not in state
    finally:
        _stop(server, player)


def test_stream_sends_state_then_heartbeats(tmp_path):
    server, player = _start(tmp_path, [_line(0, "LISTENING", 1), _line(300, "SIREN", 2)], loop=False)
    try:
        lines = _read_stream(server, 1.0)
        events = []
        beats = []
        for frame in "\n".join(lines).split("\n\n")[:-1]:
            name, data = frame.splitlines()
            obj = json.loads(data.removeprefix("data: "))
            if name == "event: state":
                events.append(obj)
            else:
                assert name == "event: heartbeat"
                assert obj == {"v": 1, "seq": events[-1]["seq"]}
                beats.append(obj["seq"])
        assert [e["state"] for e in events] == ["LISTENING", "SIREN"]
        assert [e["seq"] for e in events] == [1, 2]
        assert 2 in beats
    finally:
        _stop(server, player)


def test_settings_are_requests_refused_during_a_siren(tmp_path):
    server, player = _start(tmp_path, [_line(0, "LISTENING", 1), _line(400, "SIREN", 2)], loop=False)
    try:
        time.sleep(0.1)
        assert _post_side(server, "left") == (202, {"accepted": True, "reason": "side set to left"})
        _, _, body = _get(server, "/state.json")
        assert json.loads(body)["side"] == "left"
        time.sleep(0.5)
        assert _post_side(server, "right") == (202, {"accepted": False, "reason": "warning active"})
        assert _post_side(server, "middle")[1]["accepted"] is False
    finally:
        _stop(server, player)


def test_settings_refused_while_clearing(tmp_path):
    server, player = _start(tmp_path, [_line(0, "CLEARING", 1)], loop=False)
    try:
        player.thread.join(timeout=1)
        assert _post_side(server, "left") == (202, {"accepted": False, "reason": "warning active"})
        assert player.snapshot()[1]["side"] == "right"
    finally:
        _stop(server, player)


def test_stall_stops_all_writes(tmp_path):
    server, player = _start(tmp_path, [_line(0, "LISTENING", 1)], loop=False, stall_at_ms=0, stall_for_ms=60_000)
    try:
        conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        conn.request("GET", "/state")
        response = conn.getresponse()
        assert response.status == 200
        with ThreadPoolExecutor(max_workers=1) as pool:
            first_byte = pool.submit(response.read, 1)
            done, _ = wait([first_byte], timeout=1)
            assert not done
            player.stall_for_ms = 0
            assert first_byte.result(timeout=2) + response.readline() == b"event: state\n"
        response.close()
        conn.close()
    finally:
        _stop(server, player)
