#!/usr/bin/env python3
"""Write lane PO-ML3's manifest from what ml/alarms-ml3/fetch.py found.

  python3 -I ml/alarms-ml3/make_manifest.py <fetch out.json>

Writes ml/alarms-ml3/manifest.csv (every kept clip: id, kind, title, author, licence, page,
the HQ preview's and the decoded WAV's SHA-256, seconds) and ml/alarms-ml3/excluded.csv
(every chosen id that was not kept, with the reason). Every kept clip is in the test set:
none of them has been run through any detector. The SHA-256 of each WAV is computed again
here from the file on disk.
"""
import csv
import hashlib
import json
import sys
import tempfile
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAW = HERE.parent / "data" / "raw" / "alarm-ml3"
LICENCE = "CC0 1.0 (creativecommons.org/publicdomain/zero/1.0, read on the sound page)"


def main() -> int:
    rows = json.loads(Path(sys.argv[1]).read_text())
    kept, excluded = [], []
    for r in rows:
        if "error" in r or "excluded" in r:
            excluded.append({"freesound_id": r["id"], "kind": r["kind"], "title": r.get("title", ""),
                             "why": r.get("excluded") or r.get("error")})
            continue
        wav = RAW / f"freesound-{r['id']}-16k.wav"
        mp3 = RAW / f"freesound-{r['id']}-hq.mp3"
        w_sha = hashlib.sha256(wav.read_bytes()).hexdigest()
        m_sha = hashlib.sha256(mp3.read_bytes()).hexdigest()
        if w_sha != r["wav_sha256"] or m_sha != r["mp3_sha256"]:
            raise SystemExit(f"{r['id']}: file on disk differs from what fetch.py recorded")
        with wave.open(str(wav), "rb") as w:
            seconds = round(w.getnframes() / w.getframerate(), 2)
        kept.append({"freesound_id": r["id"], "kind": r["kind"], "split": "test", "title": r["title"],
                     "author": r["user"], "licence": LICENCE, "page": r["page"],
                     "hq_preview_mp3_sha256": m_sha, "wav16k_sha256": w_sha, "wav_seconds": seconds})
    if not kept:
        raise SystemExit("no accepted clips, leaving both CSV files unchanged")
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        outputs = [("manifest.csv", list(kept[0]), kept),
                   ("excluded.csv", ["freesound_id", "kind", "title", "why"], excluded)]
        for name, fields, records in outputs:
            with open(Path(tmp) / name, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                w.writerows(records)
        for name, _, _ in outputs:
            (Path(tmp) / name).replace(HERE / name)
    print(f"kept {len(kept)}: " + ", ".join(f"{k}={sum(1 for x in kept if x['kind'] == k)}" for k in ("car", "other", "siren"))
          + f"; excluded {len(excluded)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
