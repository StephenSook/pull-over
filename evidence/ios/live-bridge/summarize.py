"""Print the stream facts of the iOS live bridge test from live-bridge-relay.jsonl.

    python3 -I evidence/ios/live-bridge/summarize.py

Reads only the relay log (what the bridge sent the app and what the app asked for).
Exits 1 if the log holds no state frame, so an empty or wrong log can not pass.
"""
import collections
import json
import re
import sys
from pathlib import Path

LOG = Path(__file__).resolve().parent / "live-bridge-relay.jsonl"


def main() -> int:
    rows = [json.loads(line) for line in LOG.read_text(encoding="utf-8").splitlines() if line.strip()]
    requests = []
    streams = collections.defaultdict(str)
    for row in rows:
        if row.get("dir") == "from_phone" and "text" in row:
            requests += [ln for ln in row["text"].splitlines() if re.match(r"^(GET|POST|PUT|DELETE) ", ln)]
            if re.search(r"(?im)^authorization:", row["text"]):
                requests.append("(an Authorization header was sent)")
        if row.get("dir") == "to_phone" and "text" in row:
            streams[row["conn"]] += row["text"]
    frames, heartbeats = [], 0
    for text in streams.values():
        for block in text.split("\n\n"):
            event = re.search(r"(?m)^event: (\w+)", block)
            data = re.search(r"(?m)^data: (\{.*\})$", block)
            if event and event.group(1) == "heartbeat":
                heartbeats += 1
            if event and event.group(1) == "state" and data:
                frames.append(json.loads(data.group(1)))
    print(f"relay rows: {len(rows)}, connections: {len({r['conn'] for r in rows if 'conn' in r})}")
    print("requests from the app:")
    for r in requests:
        print(f"  {r}")
    print(f"state frames: {len(frames)}, heartbeats: {heartbeats}")
    if not frames:
        print("FAIL: no state frame in the log")
        return 1
    seqs = [f["seq"] for f in frames]
    print(f"seq {seqs[0]} to {seqs[-1]}, always up: {all(b > a for a, b in zip(seqs, seqs[1:]))}")
    print(f"protocol versions: {sorted({f['v'] for f in frames})}")
    print(f"boot_id: {sorted({f['boot_id'] for f in frames})}, system: {sorted({f.get('qnx', '') for f in frames})}")
    for key in ("state", "source", "ref", "ai", "side"):
        print(f"{key}: {dict(collections.Counter(f[key] for f in frames))}")
    print(f"procs in the first frame: {frames[0]['procs']}")
    print(f"procs in the last frame: {frames[-1]['procs']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
