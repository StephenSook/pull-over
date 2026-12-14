#!/usr/bin/env python3
"""Fetch lane PO-ML3's new test clips (Freesound HQ previews, CC0 only).

  python3 -I ml/alarms-ml3/fetch.py ml/alarms-ml3/selection.txt <out.json>

As ml/alarms-ml2/fetch.py: for each id, reads the sound's page and keeps it only if its
licence is CC0 1.0 alone and an HQ preview exists; for a non-siren alarm (car, other) also
only if no tag names a siren, police, ambulance, emergency vehicle or fire engine. Downloads
the preview into ml/data/raw/alarm-ml3/ (gitignored), checks it is an mp3, and decodes it to
16 kHz mono PCM16 with ffmpeg: the first 30 s of an alarm, the first 60 s of a siren. Writes
what it found to <out.json>. Runs no detector. No login. Paced at about one request every 3 s.
"""
import hashlib, html, json, os, re, subprocess, sys, time, urllib.request
from pathlib import Path

UA = {"User-Agent": "Mozilla/5.0 (research client)"}
D = Path(__file__).resolve().parents[1] / "data" / "raw" / "alarm-ml3"
SECONDS = {"car": 30, "other": 30, "siren": 60}
os.makedirs(D, exist_ok=True)
rows = []
for line in open(sys.argv[1]):
    if line.startswith("#") or not line.strip():
        continue
    kind, i = line.split()
    url = f"https://freesound.org/s/{i}/"
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30)
        h = r.read().decode("utf8", "replace")
        page = r.geturl()
    except Exception as e:
        rows.append({"id": i, "kind": kind, "error": f"page {e}"})
        print(i, "page error", e, flush=True)
        time.sleep(3)
        continue
    lic = re.findall(r"creativecommons\.org/(publicdomain/zero/1\.0|licenses/[a-z\-]+/[\d.]+)", h)
    tags = sorted(set(t.lower() for t in re.findall(r'/browse/tags/([^/"]+)/', h)))
    prev = re.findall(r"https://cdn\.freesound\.org/previews/\d+/" + i + r"_\d+-hq\.mp3", h)
    title = re.search(r'<meta property="og:title" content="([^"]*)"', h)
    m = re.search(r"/people/([^/\"]+)/sounds/" + i, page) or re.search(r"/people/([^/\"]+)/sounds/" + i + "/", h)
    row = {"id": i, "kind": kind, "page": page, "title": html.unescape(title.group(1)) if title else "",
           "user": m.group(1) if m else "", "license": sorted(set(lic)), "tags": tags,
           "preview": prev[0] if prev else ""}
    bad = [t for t in tags if any(w in t for w in ("siren", "police", "ambulance", "emergency-vehicle", "firetruck",
                                                  "fire-truck", "fire-engine"))]
    if row["license"] != ["publicdomain/zero/1.0"]:
        row["excluded"] = "licence is not CC0 only"
    elif kind != "siren" and bad:
        row["excluded"] = "siren-like tag: " + ",".join(bad)
    elif not prev:
        row["excluded"] = "no hq preview found"
    else:
        time.sleep(2)
        mp3 = urllib.request.urlopen(urllib.request.Request(prev[0], headers=UA), timeout=60).read()
        if len(mp3) < 2048 or not (mp3[:3] == b"ID3" or (mp3[0] == 0xFF and (mp3[1] & 0xE0) == 0xE0)):
            row["excluded"] = "download is not an mp3"
        else:
            p = f"{D}/freesound-{i}-hq.mp3"
            open(p, "wb").write(mp3)
            w = f"{D}/freesound-{i}-16k.wav"
            rc = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", p, "-ac", "1", "-ar", "16000",
                                 "-t", str(SECONDS[kind]), "-c:a", "pcm_s16le", w]).returncode
            row["mp3_sha256"] = hashlib.sha256(mp3).hexdigest()
            row["wav_sha256"] = hashlib.sha256(open(w, "rb").read()).hexdigest() if rc == 0 else ""
            row["wav_seconds"] = round((os.path.getsize(w) - 44) / 32000, 2) if rc == 0 else 0
            if rc != 0:
                row["excluded"] = f"ffmpeg rc {rc}"
    rows.append(row)
    print(i, kind, row.get("excluded", "ok"), row["title"][:50], row["license"], flush=True)
    time.sleep(3)
json.dump(rows, open(sys.argv[2], "w"), indent=1)
print(len(rows), "rows;", sum(1 for r in rows if "excluded" not in r and "error" not in r), "kept")
