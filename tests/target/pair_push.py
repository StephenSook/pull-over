"""Pushing the pairing code never stages it where an ordinary user can read it (Codex 5.1).

Run with `python3 -I tests/target/run.py host-py pair_push [--tag T]`. A watcher in the guest,
running as the login user (qnxuser, uid 1000), polls /tmp/po/stage and /tmp/po/secret every
10 ms for 25 s and records the SHA-256 of any file it can read there. Meanwhile run.py pushes
the code. The Mac compares the watcher's hashes with the hash of the code line, and prints
only whether one matched, never the code or its hash. Then it checks the placed file (root,
0400, one line of 8 characters) and that the bridge accepts the code (a settings request
through the QEMU forward, 202 accepted).
Pass (exit 0) when the watcher read no copy of the code and both checks pass. The old push
staged the code in a folder of the login user and sent it through an unauthenticated
one-file HTTP server.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import run as harness  # noqa: E402

WATCH = ("python3 -c \"$DETACH\" python3 -c '"
         "import glob, hashlib, os, time\n"
         "seen = set()\n"
         "end = time.time() + 25\n"
         "while time.time() < end:\n"
         "    for f in glob.glob(\"/tmp/po/stage/*\") + glob.glob(\"/tmp/po/secret/*\"):\n"
         "        try:\n"
         "            data = open(f, \"rb\").read()\n"
         "        except OSError:\n"
         "            continue\n"
         "        for line in data.splitlines():\n"
         "            seen.add(hashlib.sha256(line.strip()).hexdigest())\n"
         "    time.sleep(0.01)\n"
         "open(\"/tmp/po/log/pair-watch.txt\", \"w\").write(\"\\n\".join(sorted(seen)) + \"\\n\")\n"
         "' &")


def main() -> int:
    bad = 0
    code = harness.pair_code()
    want = hashlib.sha256(code.encode()).hexdigest()
    rc, out = harness.guest("run", ". /tmp/po/tests/lib.sh; rm_old() { python3 -c \"import os; "
                            "os.path.exists('/tmp/po/log/pair-watch.txt') and os.remove('/tmp/po/log/pair-watch.txt')\"; }; "
                            "rm_old; " + WATCH + " echo watching")
    print("watcher started (qnxuser)", "rc=%d" % rc)
    time.sleep(1)
    rc = harness.push_pair_code()
    print(f"push_pair_code rc={rc}")
    bad += rc != 0
    time.sleep(26)
    rc, out = harness.guest("run", "cat /tmp/po/log/pair-watch.txt; echo; id -u")
    hashes = {ln.strip() for ln in out.splitlines() if len(ln.strip()) == 64}
    leaked = want in hashes
    print(f"watcher read {len(hashes)} distinct lines; a copy of the code among them: {'YES' if leaked else 'no'}")
    bad += leaked
    rc, out = harness.guest("run", "sudo -n ls -ln /tmp/po/secret/pair-code | awk '{print $1, $3, $4}'; "
                            "sudo -n wc -l < /tmp/po/secret/pair-code; sudo -n head -1 /tmp/po/secret/pair-code | wc -c")
    print("placed file (mode, owner, group / lines / first line bytes):", " ".join(out.split()))
    parts = out.split()
    ok_file = len(parts) >= 5 and parts[0] == "-r--------" and parts[1] == "0" and parts[3] == "1" and parts[4] == "9"
    print(f"{'PASS' if ok_file else 'FAIL'} placed file is root-only, one line of 8 characters")
    bad += not ok_file
    body = json.dumps({"v": 1, "side": "right"})
    conn = http.client.HTTPConnection("127.0.0.1", 8090, timeout=10)
    conn.request("POST", "/settings", body, {"Authorization": "Bearer " + code, "Content-Type": "application/json"})
    resp = conn.getresponse()
    text = resp.read().decode()
    print(f"bridge with the pushed code: {resp.status} {text}")
    ok_bridge = resp.status == 202
    bad += not ok_bridge
    rc = 0 if bad == 0 else 1
    print(f"PAIR_PUSH verdict failed_checks={bad} rc={rc}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
