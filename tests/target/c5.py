"""C5: the bridge, checked from the Mac through the QEMU forward 127.0.0.1:8090 -> guest 8080.

Run with `python3 -I tests/target/run.py host-py c5 [--tag T]` (it drives the po guest
with tools/guest.py). Input is the replayed siren clip, so `source` is REPLAY.

  1. /health and /state.json answer with protocol version 1 and every field of
     docs/STATE-PROTOCOL.md.
  2. /state streams: the reader stays connected while the siren replays; it sees a SIREN
     state event, every frame parses, seq goes up by one per state object, and no silence
     reaches the clients' 1,500 ms link-lost limit (pass or fail only: QNX licence 4.6(i)
     keeps timing figures out of public files).
  3. POST /settings while the warning is up is refused; after it clears, it is accepted
     and the stream shows the new side; a malformed body gets 400; a request or preflight
     from a web page whose Origin is not listed gets 403.
  4. pullover is stopped: the stream shows STATE_DOWN instead of the last state.
  5. The pairing code: a settings request without it, with a wrong one, with another
     scheme or with 7 of 8 characters gets 401, and only after a 1 s hold; /state.json
     answers at once meanwhile; nothing is locked out for longer than a second (the right code
     is accepted after many wrong ones, retrying once after a 429 as the protocol says); a
     burst of 20 wrong codes gets at most 4 compared (401), and the rest 429 or turned away at
     the client cap. GET never needs a code.
  6. No usable code on the car (no file, or a file that is not root-only): every settings
     request gets 403, even with the right code.

The code is read from .private/pair-code (run.py push puts it in the guest) and never
printed.
"""
from __future__ import annotations

import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOST, PORT = "127.0.0.1", 8090
KEYS = {"v", "seq", "boot_id", "state", "since_ms", "age_ms", "pattern", "trend", "ref", "ai", "side",
        "source", "procs", "qnx"}
STATES = {"INCONCLUSIVE", "LISTENING", "SIREN", "CLEARING", "NO_SOUND", "HELD", "RESTARTING", "STATE_DOWN"}
LINK_LOST_S = 1.5
HOLD_S = 0.9  # a wrong or missing code is answered no sooner than this (the bridge holds it 1 s)
CODE = (ROOT / ".private" / "pair-code").read_text().splitlines()[0].strip()
WRONG = "".join("B" if ch == "A" else "A" for ch in CODE)  # 8 characters, none equal to the code's


def guest(cmd: str, timeout: int = 120) -> str:
    p = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "guest.py"), "run", cmd], cwd=ROOT,
                       capture_output=True, text=True, timeout=timeout)
    return (p.stdout + p.stderr).strip()


def http(method: str, path: str, body: bytes | None = None, origin: str | None = None,
         auth: str | None = None) -> tuple[int, str]:
    s = socket.create_connection((HOST, PORT), timeout=5)
    head = f"{method} {path} HTTP/1.1\r\nHost: {HOST}\r\nConnection: close\r\n"
    if origin:
        head += f"Origin: {origin}\r\n"
    if auth:
        head += f"Authorization: {auth}\r\n"
    if body is not None:
        head += f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n"
    s.sendall(head.encode() + b"\r\n" + (body or b""))
    data = b""
    while chunk := s.recv(4096):
        data += chunk
    s.close()
    head_b, _, rest = data.partition(b"\r\n\r\n")
    status = int(head_b.split(b" ", 2)[1])
    return status, rest.decode().replace(CODE, "<code>")


BEARER = f"Bearer {CODE}"


def redact(obj: dict) -> dict:
    """Timing fields are replaced before printing (licence 4.6(i))."""
    o = dict(obj)
    for k in ("age_ms", "since_ms"):
        if k in o:
            o[k] = "<redacted>"
    return o


class Stream(threading.Thread):
    """Reads /state; records (arrival time, event, data) for every event."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.events: list[tuple[float, str, str]] = []
        self.status_line = ""
        self.closed = False
        self.stop = False

    def run(self) -> None:
        s = socket.create_connection((HOST, PORT), timeout=5)
        s.sendall(f"GET /state HTTP/1.1\r\nHost: {HOST}\r\nAccept: text/event-stream\r\n\r\n".encode())
        f = s.makefile("rb")
        self.status_line = f.readline().decode().strip()
        while f.readline() not in (b"\r\n", b""):
            pass
        event, data = "", ""
        try:
            while not self.stop:
                line = f.readline()
                if not line:
                    break
                line = line.decode().rstrip("\n")
                if line == "":
                    self.events.append((time.monotonic(), event, data))
                    event, data = "", ""
                elif line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    data += line[5:].strip()
        except OSError:
            pass
        self.closed = True
        s.close()

    def states(self) -> list[dict]:
        out = []
        for _, ev, data in self.events:
            if ev == "state":
                out.append(json.loads(data))
        return out

    def wait_for(self, pred, timeout: float) -> dict | None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for st in reversed(self.states()):
                if pred(st):
                    return st
            time.sleep(0.2)
        return None


def check(name: str, ok: bool, note: str = "") -> int:
    print(f"{'PASS' if ok else 'FAIL'} {name}{': ' + note if note else ''}")
    return 0 if ok else 1


def main() -> int:
    bad = 0
    print(guest(". /tmp/po/tests/lib.sh; po_stop; po_start; po_start_bridge; cat $L/bridge.log; "
                "sudo -n $B/pullctl source none > /dev/null; echo started"))
    time.sleep(2)

    print("== 1. /health and /state.json")
    st, body = http("GET", "/health")
    h = json.loads(body) if st == 200 else {}
    bad += check("/health is 200 with v=1 and a boot_id", st == 200 and h.get("v") == 1 and bool(h.get("boot_id")),
                 f"status={st} keys={sorted(h)}")
    st, body = http("GET", "/state.json")
    o = json.loads(body) if st == 200 else {}
    print("state.json:", json.dumps(redact(o)))
    bad += check("/state.json has every protocol field", st == 200 and set(o) == KEYS and o.get("v") == 1
                 and o.get("state") in STATES, f"missing={sorted(KEYS - set(o))} extra={sorted(set(o) - KEYS)}")
    st, _ = http("GET", "/nowhere")
    bad += check("an unknown path is 404", st == 404, f"status={st}")

    print("== 2. /state stream while the siren clip replays (REPLAY)")
    s = Stream()
    s.start()
    time.sleep(1.5)
    print(guest("sudo -n /tmp/po/bin/pullctl source wav /tmp/po/clips/siren.wav --loop"))
    siren = s.wait_for(lambda x: x["state"] == "SIREN", 20)
    bad += check("the stream shows SIREN", siren is not None, json.dumps(redact(siren)) if siren else "none seen")
    bad += check("the stream is text/event-stream 200", s.status_line.startswith("HTTP/1.1 200"), s.status_line)
    bad += check("the SIREN object is labelled REPLAY", bool(siren) and siren.get("source") == "REPLAY")

    print("== 3. POST /settings")
    st, body = http("POST", "/settings", b'{"v":1,"side":"left"}', auth=BEARER)
    print("during the warning:", st, body)
    r = json.loads(body) if st == 202 else {}
    bad += check("a request during the warning is refused (202, accepted false)", st == 202 and r.get("accepted") is False)
    st, body = http("POST", "/settings", b'{"side":"up"}', auth=BEARER)
    bad += check("a malformed body is 400", st == 400, f"status={st} {body}")
    st, body = http("POST", "/settings", b'{"v":1,"side":"left"}', origin="http://other.example")
    bad += check("a request from a web page not on the list is 403", st == 403, f"status={st} {body}")
    st, _ = http("OPTIONS", "/settings", origin="http://other.example")
    bad += check("its preflight is 403 too", st == 403, f"status={st}")
    print(guest("sudo -n /tmp/po/bin/pullctl source none"))
    calm = s.wait_for(lambda x: x["state"] not in ("SIREN", "CLEARING") and x["seq"] > siren["seq"], 40) if siren else None
    bad += check("the warning clears on the stream", calm is not None, calm["state"] if calm else "still up")
    st, body = http("POST", "/settings", b'{"v":1,"side":"left"}', auth=BEARER)
    print("after it cleared:", st, body)
    r = json.loads(body) if st == 202 else {}
    bad += check("a request after it cleared is accepted", st == 202 and r.get("accepted") is True)
    left = s.wait_for(lambda x: x["side"] == "left", 5)
    bad += check("the stream shows side left", left is not None)
    st, body = http("POST", "/settings", b'{"v":1,"side":"right"}', auth=BEARER)
    print("restore:", st, body)

    print("== 5. the pairing code")
    req = b'{"v":1,"side":"left"}'
    for name, auth in (("no code", None), ("a wrong code", f"Bearer {WRONG}"),
                       ("the right code under another scheme", f"Basic {CODE}"),
                       ("7 of the 8 characters", f"Bearer {CODE[:7]}")):
        t0 = time.monotonic()
        st, body = http("POST", "/settings", req, auth=auth)
        held = time.monotonic() - t0 >= HOLD_S
        bad += check(f"{name}: 401, answered only after the 1 s hold", st == 401 and held, f"status={st} {body}")
    holder = threading.Thread(target=http, args=("POST", "/settings", req), kwargs={"auth": f"Bearer {WRONG}"})
    holder.start()
    time.sleep(0.2)
    t0 = time.monotonic()
    st, _ = http("GET", "/state.json")
    prompt = time.monotonic() - t0 < 0.5
    holder.join()
    bad += check("/state.json answers at once while a wrong code is held", st == 200 and prompt, f"status={st}")
    for _ in range(6):
        http("POST", "/settings", req, auth=f"Bearer {WRONG}")
    st, body = http("POST", "/settings", b'{"v":1,"side":"right"}', auth=BEARER)
    bad += check("after 6 more wrong codes in a row the right code is accepted (no lockout)",
                 st == 202 and json.loads(body).get("accepted") is True, f"status={st} {body}")
    results: list[object] = []

    def guess() -> None:
        try:
            results.append(http("POST", "/settings", req, auth=f"Bearer {WRONG}")[0])
        except OSError as e:  # refused at the client cap before the 503 could be read
            results.append(type(e).__name__)

    burst = [threading.Thread(target=guess) for _ in range(20)]
    for th in burst:
        th.start()
    for th in burst:
        th.join()
    n401 = results.count(401)
    capped = len(results) - n401
    # Since 0d5dd0a at most 4 wrong codes are compared in any second, and 1 per peer; every
    # request here comes through the QEMU forward as one peer, so the rest of the burst gets 429
    # before its code is read (docs/SECURITY.md).
    bad += check("20 wrong codes at once: each is 401, 429 (not compared) or turned away at the client cap, "
                 "none accepted, at most 4 compared",
                 1 <= n401 <= 4 and capped >= 1 and all(r in (401, 429, 503) or isinstance(r, str) for r in results),
                 f"401={n401} turned_away={capped} other={[r for r in results if r not in (401, 429, 503) and not isinstance(r, str)]}")
    st, body = http("POST", "/settings", b'{"v":1,"side":"right"}', auth=BEARER)
    retried = st == 429
    if retried:  # the protocol's rule for a client: wait a second and send again
        time.sleep(1.1)
        st, body = http("POST", "/settings", b'{"v":1,"side":"right"}', auth=BEARER)
    bad += check("right after the burst the right code is accepted (one retry after a 429, as the protocol says)",
                 st == 202 and json.loads(body).get("accepted") is True, f"status={st} retried={retried} {body}")

    print("== 4. pullover stopped")
    print(guest("sudo -n slay -f -Q pullover; echo slayed"))
    down = s.wait_for(lambda x: x["state"] == "STATE_DOWN", 10)
    bad += check("the stream shows STATE_DOWN", down is not None, json.dumps(redact(down)) if down else "not seen")
    time.sleep(2)

    s.stop = True
    times = [t for t, _, _ in s.events]
    gaps_ok = len(times) > 10 and all(b - a < LINK_LOST_S for a, b in zip(times, times[1:]))
    kinds = {ev for _, ev, _ in s.events}
    states = s.states()
    seqs = [x["seq"] for x in states]
    bad += check("events and heartbeats both arrive", kinds == {"state", "heartbeat"}, f"kinds={sorted(kinds)}")
    bad += check("no silence on the stream reaches the 1,500 ms link-lost limit", gaps_ok)
    bad += check("seq goes up by one per state object", all(b == a + 1 for a, b in zip(seqs, seqs[1:])),
                 f"{len(seqs)} state objects")
    bad += check("every state object has every protocol field", all(set(x) == KEYS and x["v"] == 1 for x in states))
    seen = []
    for x in states:
        if not seen or seen[-1] != x["state"]:
            seen.append(x["state"])
    print("states in order:", " -> ".join(seen))
    print(guest(". /tmp/po/tests/lib.sh; cat $L/bridge.log"))

    print("== 6. no usable code on the car")
    out = guest(". /tmp/po/tests/lib.sh; sudo -n slay -f -Q bridge; sleep 1; "
                "po_start_bridge --pair-file /tmp/po-secret/none; cat $L/bridge.log")
    print(out)
    st, body = http("POST", "/settings", b'{"v":1,"side":"left"}', auth=BEARER)
    bad += check("no code file: settings get 403 even with the code", st == 403, f"status={st} {body}")
    st, _ = http("GET", "/health")
    bad += check("GET /health still 200", st == 200, f"status={st}")
    out = guest(". /tmp/po/tests/lib.sh; sudo -n slay -f -Q bridge; sleep 1; "
                "sudo -n sh -c 'cp /tmp/po-secret/pair-code /tmp/po-secret/loose && chmod 644 /tmp/po-secret/loose'; "
                "po_start_bridge --pair-file /tmp/po-secret/loose; cat $L/bridge.log")
    print(out)
    st, body = http("POST", "/settings", b'{"v":1,"side":"left"}', auth=BEARER)
    bad += check("a code file readable by others: 403 even with the code", st == 403, f"status={st} {body}")
    print(guest(". /tmp/po/tests/lib.sh; sudo -n python3 -c \"import os; os.remove('/tmp/po-secret/loose')\"; "
                "po_stop; echo stopped"))
    rc = 1 if bad else 0
    print(f"C5 verdict failed_checks={bad} rc={rc}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
