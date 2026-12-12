"""Print the stream facts of the physical-iPhone run from frames.jsonl.

    python3 -I evidence/ios/physical-iphone/summarize.py [frames.jsonl]

frames.jsonl was made by extract.py from the private relay log. It holds only the
app's own connections (User-Agent "PullOver/..."), without timing values.
Exits 1 if the file holds no state frame, no SIREN frame, fewer than two /state
connections, a request from anything but the app, a seq that does not go up within
a connection, a timing field (age_ms, since_ms, uptime_ms), or Authorization text,
so an empty, mixed, reordered or unredacted file can not pass.
"""
import collections
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DROP = ("age_ms", "since_ms", "uptime_ms")


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "frames.jsonl"
    text = path.read_text(encoding="utf-8")
    rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    problems = []
    if any(len(r.get("utc", "")) != 20 for r in rows):
        problems.append("a UTC time finer than whole seconds")
    for key in DROP:
        if f'"{key}"' in text:
            problems.append(f"timing field {key} present")
    if "authorization" in text.lower():
        problems.append("Authorization text present")
    agents = {r["agent"] for r in rows if "agent" in r}
    if not agents or any(not a.startswith("PullOver/") for a in agents):
        problems.append(f"requests not all from the app: {sorted(agents)}")
    state_conns = sorted({r["conn"] for r in rows if r.get("request", "").startswith("GET /state")})
    if len(state_conns) < 2:
        problems.append(f"{len(state_conns)} /state connections, want 2 or more")
    last, last_state = {}, {}
    counts = collections.defaultdict(collections.Counter)
    for r in rows:
        if r.get("event") in ("state", "heartbeat"):
            conn = r["conn"]
            # A heartbeat repeats the current seq; a state frame takes a new one.
            if conn in last and r["seq"] < last[conn]:
                problems.append(f"conn {conn}: seq {r['seq']} after {last[conn]}")
            if r["event"] == "state" and conn in last_state and r["seq"] <= last_state[conn]:
                problems.append(f"conn {conn}: state seq {r['seq']} after state seq {last_state[conn]}")
            last[conn] = r["seq"]
            counts[conn][r["event"]] += 1
            if r["event"] == "state":
                last_state[conn] = r["seq"]
                counts[conn]["state " + r["state"]] += 1
    total_state = sum(c["state"] for c in counts.values())
    sirens = [r for r in rows if r.get("event") == "state" and r.get("state") == "SIREN"]
    if total_state == 0:
        problems.append("no state frame")
    if not sirens:
        problems.append("no SIREN frame")
    print(f"agent: {', '.join(sorted(agents))}")
    for r in rows:
        if "request" in r:
            print(f"conn {r['conn']} {r['utc']} {r['request']}")
    for conn in sorted(counts):
        c = counts[conn]
        states = ", ".join(f"{k[6:]} {v}" for k, v in sorted(c.items()) if k.startswith("state "))
        print(f"conn {conn}: {c['state']} state frames, {c['heartbeat']} heartbeats, seq up to {last[conn]}; {states}")
    prev = {}
    for r in rows:
        if r.get("event") == "state":
            key = (r["state"], r.get("source"), r.get("ref"))
            if prev.get(r["conn"]) != key:
                print(f"  conn {r['conn']} {r['utc']} seq {r['seq']}: {' '.join(str(k) for k in key)}")
                prev[r["conn"]] = key
    boots = sorted({r["boot_id"] for r in rows if "boot_id" in r})
    systems = sorted({r["qnx"] for r in rows if "qnx" in r})
    print(f"boot_id {boots}; system {systems}; SIREN frames {len(sirens)}")
    for p in problems:
        print(f"FAIL: {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
