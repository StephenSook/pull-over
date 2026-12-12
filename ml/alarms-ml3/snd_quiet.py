#!/usr/bin/env python3
"""What lane PO-SND's committed logs show about the third set's quiet-room false alarms.

  python3 -I ml/alarms-ml3/snd_quiet.py [evidence/io-snd-live]

Reads only committed files: each third-set run's log (live-set3-*.log) and its state stream
(live-set3-*-stream.jsonl). For each run it prints the raises the log names, the stream's
SIREN objects with their pattern, reference and source, the AI check's hint counter before
and after the listening window (from the run's own `pullctl status` lines), and the commit
the run was on. Runs no detector and reads no recording.
"""
import json
import re
import sys
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "evidence" / "io-snd-live")


def main() -> int:
    for log in sorted(D.glob("live-set3-*.log")):
        tag = log.stem[len("live-"):]
        text = log.read_text()
        commit = re.search(r"^# commit: (\S+)", text, re.M)
        raised = re.search(r"raised at seq \[([0-9, ]*)\]", text)
        hints = [int(h) for h in re.findall(r"^status state=\S+ .*?\bhints=(\d+) ", text, re.M)]
        recs = [json.loads(line) for line in (D / f"{log.stem}-stream.jsonl").read_text().splitlines() if line.strip()]
        live = [r for r in recs if r["source"] == "LIVE"]
        sirens = [r for r in live if r["state"] == "SIREN"]
        pats = sorted({r["pattern"] for r in sirens})
        refs = sorted({r["ref"] for r in live})
        print(f"{tag}: commit {commit.group(1) if commit else '?'}; raises named by the log: "
              f"{raised.group(1) if raised else 'none'}; LIVE objects {len(live)}, SIREN objects {len(sirens)} "
              f"(patterns {pats or '-'}); reference while LIVE {refs}; AI hints counter "
              + (" -> ".join(map(str, hints)) if hints else "?"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
