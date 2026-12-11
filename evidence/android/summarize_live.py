#!/usr/bin/env python3
"""Prints the facts of the live bridge test from live-bridge-relay.jsonl, the log of every byte
the relay passed to the phone. Run: python3 -I evidence/android/summarize_live.py"""
import json
import re
from pathlib import Path

rows = [json.loads(line) for line in (Path(__file__).parent / "live-bridge-relay.jsonl").read_text().splitlines()]
to_phone = [r for r in rows if r.get("dir") == "to_phone" and "text" in r]
from_phone = [r for r in rows if r.get("dir") == "from_phone" and "text" in r]
stream = "".join(r["text"] for r in to_phone)
frames = [json.loads(m) for m in re.findall(r"event: state\ndata: (\{.*?\})\n\n", stream)]
print("connections:", len({r["conn"] for r in to_phone}))
print("first byte to phone:", to_phone[0]["utc"], "| last:", to_phone[-1]["utc"])
print("requests from phone:", [r["text"].splitlines()[0] for r in from_phone])
print("request has an Authorization header:", any("authorization:" in r["text"].lower() for r in from_phone))
print("response head:", to_phone[0]["text"].splitlines()[:2])
print("bytes to phone:", sum(r["bytes"] for r in to_phone), "| state frames:", len(frames),
      "| heartbeats:", stream.count("event: heartbeat\n"))
print("boot_id:", sorted({f["boot_id"] for f in frames}), "| qnx:", sorted({f["qnx"] for f in frames}),
      "| v:", sorted({f["v"] for f in frames}))
seqs = [f["seq"] for f in frames]
print("seq first/last:", seqs[0], seqs[-1], "| strictly rising:", all(a < b for a, b in zip(seqs, seqs[1:])))
for key in ("state", "source", "ref", "ai", "pattern"):
    counts = {}
    for f in frames:
        counts[f[key]] = counts.get(f[key], 0) + 1
    print(key + ":", dict(sorted(counts.items())))
print("state changes (relay time of the chunk that held the frame, seq, state, pattern, source):")
previous = None
for r in to_phone:
    for m in re.findall(r"event: state\ndata: (\{.*?\})\n", r["text"]):
        f = json.loads(m)
        now = (f["state"], f["source"])
        if now != previous or f["state"] in ("SIREN", "CLEARING"):
            print("  ", r["utc"], f["seq"], f["state"], f["pattern"], f["source"])
        previous = now
