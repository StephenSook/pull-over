"""Turn the private relay log of the physical-iPhone run into frames.jsonl.

    python3 -I evidence/ios/physical-iphone/extract.py <relay log> evidence/ios/physical-iphone/frames.jsonl

The relay log stays private: it also holds the Mac's own probes and timing fields.
This script keeps only connections whose User-Agent starts with "PullOver/" (the app),
and only these fields: the request lines, the HTTP status, and per frame the event,
seq, v, state, source, ref, ai, pattern, side, trend, boot_id, qnx and procs.
It drops age_ms, since_ms and uptime_ms (timing values) on purpose, and cuts each
UTC time to whole seconds, so no sub-second gap between two states can be read from it.
It prints the SHA-256 of the log it read, so the frames can be tied to that log.
Exits 1 if the log is unreadable, has no app connection, or yields no state frame.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

KEEP = ("seq", "v", "state", "source", "ref", "ai", "pattern", "side", "trend", "boot_id", "qnx", "procs")
DROP = ("age_ms", "since_ms", "uptime_ms")


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: extract.py <relay log> <frames.jsonl>", file=sys.stderr)
        return 1
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    raw = src.read_bytes()
    rows = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    agent, out = {}, []
    for row in rows:
        if row.get("dir") == "from_phone" and "text" in row and row["conn"] not in agent:
            m = re.search(r"(?mi)^User-Agent: ([^\r\n]+)", row["text"])
            if m:
                agent[row["conn"]] = m.group(1)
    app = sorted(c for c, a in agent.items() if a.startswith("PullOver/"))
    if not app:
        print("no app connection in the log", file=sys.stderr)
        return 1
    buffers, headers_done = {c: "" for c in app}, {c: False for c in app}
    for row in rows:
        conn = row.get("conn")
        if conn not in app:
            continue
        utc = row["utc"][:19] + "Z"  # whole seconds: no sub-second gaps between states
        if "event" in row:
            out.append({"conn": conn, "utc": utc, "relay": row["event"]})
            continue
        if "text" not in row:
            continue
        if row.get("dir") == "from_phone":
            for line in row["text"].splitlines():
                if re.match(r"^(GET|POST|PUT|DELETE) ", line):
                    out.append({"conn": conn, "utc": utc, "request": line, "agent": agent[conn]})
            continue
        buffers[conn] += row["text"]
        if not headers_done[conn]:
            if "\r\n\r\n" not in buffers[conn]:
                continue
            head, buffers[conn] = buffers[conn].split("\r\n\r\n", 1)
            headers_done[conn] = True
            out.append({"conn": conn, "utc": utc, "status": head.splitlines()[0]})
        if buffers[conn].startswith("{") and not re.search(r"(?m)^event: ", buffers[conn]):
            try:
                body = json.loads(buffers[conn])
            except ValueError:
                continue
            out.append({"conn": conn, "utc": utc, "event": "health",
                        **{k: body[k] for k in KEEP if k in body}})
            buffers[conn] = ""
            continue
        while "\n\n" in buffers[conn]:
            block, buffers[conn] = buffers[conn].split("\n\n", 1)
            event = re.search(r"(?m)^event: (\w+)", block)
            data = re.search(r"(?m)^data: (.*)$", block)
            if not event:
                continue
            frame = {"conn": conn, "utc": utc, "event": event.group(1)}
            if data:
                body = json.loads(data.group(1))
                frame.update({k: body[k] for k in KEEP if k in body})
            out.append(frame)
    text = "".join(json.dumps(r, sort_keys=True) + "\n" for r in out)
    if any(f'"{k}"' in text for k in DROP):
        print("a timing field survived", file=sys.stderr)
        return 1
    states = sum(1 for r in out if r.get("event") == "state")
    if states == 0:
        print("no state frame", file=sys.stderr)
        return 1
    dst.write_text(text, encoding="utf-8")
    print(f"read {src.name} sha256 {hashlib.sha256(raw).hexdigest()}")
    print(f"app connections {app}, {len(out)} rows, {states} state frames, written to {dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
