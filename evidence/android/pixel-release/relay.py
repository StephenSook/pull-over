"""Byte relay for the Pixel release test: phone -> adb reverse -> this relay -> the QNX bridge forward.
Passes bytes unchanged in both directions and writes each chunk, as relayed, to a JSONL log.
A copy of evidence/android/relay.py with one more redaction in the log only: the value of
"uptime_ms" in a /health answer is written as "[REDACTED]" (the bytes relayed are unchanged,
and "bytes" counts the original chunk). An Authorization header would be redacted too; this
test sends none."""
import json, re, socket, sys, threading
from datetime import datetime, timezone
LISTEN, TARGET, LOG = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
lock = threading.Lock()
out = open(LOG, "a", buffering=1)
def now(): return datetime.now(timezone.utc).isoformat(timespec="milliseconds")
def log(**row):
    with lock: out.write(json.dumps({"utc": now(), **row}) + "\n")
def pump(src, dst, conn, direction):
    try:
        while True:
            data = src.recv(65536)
            if not data: break
            dst.sendall(data)
            text = data.decode("utf-8", "replace")
            if direction == "from_phone": text = re.sub(r"(?im)^(authorization:\s*).*$", r"\1[REDACTED]", text)
            text = re.sub(r'("uptime_ms"\s*:\s*)\d+', r'\1"[REDACTED]"', text)
            log(conn=conn, dir=direction, bytes=len(data), text=text)
    except OSError as e:
        log(conn=conn, dir=direction, event="socket error", error=type(e).__name__)
    finally:
        log(conn=conn, dir=direction, event="closed")
        for s in (src, dst):
            try: s.shutdown(socket.SHUT_RDWR)
            except OSError: pass
srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("127.0.0.1", LISTEN)); srv.listen(8)
log(event="relay started", listen=f"127.0.0.1:{LISTEN}", target=f"127.0.0.1:{TARGET}")
n = 0
while True:
    phone, _ = srv.accept(); n += 1
    try:
        bridge = socket.create_connection(("127.0.0.1", TARGET), timeout=5); bridge.settimeout(None)
    except OSError as e:
        log(conn=n, event="bridge connect failed", error=type(e).__name__); phone.close(); continue
    log(conn=n, event="phone connected, bridge connected")
    threading.Thread(target=pump, args=(phone, bridge, n, "from_phone"), daemon=True).start()
    threading.Thread(target=pump, args=(bridge, phone, n, "to_phone"), daemon=True).start()
