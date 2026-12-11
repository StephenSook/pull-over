#!/usr/bin/env python3
"""Fetch and decode the fresh held-out set (ml/fresh/, DATA-CARD amendment 3).

Every file comes from Wikimedia Commons. For each row of ml/fresh/sources.csv this
script asks the Commons API for the file's URL, size, SHA-1, licence and author,
downloads the original upload, refuses it unless the size and SHA-1 match what
Commons publishes, and decodes it to 16 kHz mono 16-bit PCM with ffmpeg (float
decode at the native rate, mean of the channels, scipy resample_poly to 16 kHz).

Nothing downloaded is ever executed; ffmpeg only reads it. Run with -I.

  fetch : ml/.venv/bin/python -I ml/fetch_fresh.py fetch
          writes ml/fresh/commons.json (licence evidence per row, committed) and
          ml/data/fresh/raw/<id>.<ext> (gitignored)
  decode: ml/.venv/bin/python -I ml/fetch_fresh.py decode
          writes ml/data/fresh/clean/<id>.wav (gitignored)
  pins  : ml/.venv/bin/python -I ml/fetch_fresh.py pins
          writes ml/fresh/fresh-heldout.sha256 (raw and decoded files)
  check : ml/.venv/bin/python -I ml/fetch_fresh.py check
          exits 1 unless every pinned file is present and unchanged
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from fractions import Fraction
from pathlib import Path

ML = Path(__file__).resolve().parent
FRESH = ML / "fresh"
SOURCES = FRESH / "sources.csv"
META = FRESH / "commons.json"
PINS = FRESH / "fresh-heldout.sha256"
DATA = ML / "data" / "fresh"
RAW = DATA / "raw"
CLEAN = DATA / "clean"
API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "PullOverEval/1.0 (research; fetches openly licensed audio for an offline evaluation)"}
PACE_S = 10.0
SR = 16000
FREE = re.compile(r"^(Public domain|CC0|CC BY(-SA)? [0-9.]+)$")


def rows() -> list[dict]:
    with open(SOURCES, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def api(params: dict) -> dict:
    q = urllib.parse.urlencode(dict(params, format="json", formatversion="2"))
    req = urllib.request.Request(f"{API}?{q}", headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def strip(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html)).strip()


def fetch() -> int:
    rs = rows()
    meta: dict[str, dict] = {}
    titles = [r["title"] for r in rs]
    for i in range(0, len(titles), 20):
        d = api({"action": "query", "titles": "|".join(titles[i:i + 20]), "prop": "imageinfo",
                 "iiprop": "url|size|sha1|mime|extmetadata",
                 "iiextmetadatafilter": "LicenseShortName|LicenseUrl|Artist|Credit|ImageDescription|DateTimeOriginal"})
        for p in d["query"]["pages"]:
            if "imageinfo" not in p:
                raise SystemExit(f"{p['title']}: not found on Commons")
            ii = p["imageinfo"][0]
            em = ii.get("extmetadata", {})
            meta[p["title"]] = {
                "title": p["title"], "url": ii["url"], "descriptionurl": ii["descriptionurl"],
                "size": ii["size"], "sha1": ii["sha1"], "mime": ii["mime"],
                "licence": strip(em.get("LicenseShortName", {}).get("value", "")),
                "licence_url": strip(em.get("LicenseUrl", {}).get("value", "")),
                "author": strip(em.get("Artist", {}).get("value", ""))[:300],
                "credit": strip(em.get("Credit", {}).get("value", ""))[:300],
                "description": strip(em.get("ImageDescription", {}).get("value", ""))[:600],
                "date": strip(em.get("DateTimeOriginal", {}).get("value", "")),
            }
        time.sleep(PACE_S)
    out = []
    RAW.mkdir(parents=True, exist_ok=True)
    bad = 0
    for r in rs:
        m = meta.get(r["title"])
        if m is None:
            # The API can normalise a title (underscores, Unicode); match on the URL name instead.
            raise SystemExit(f"{r['title']}: no metadata returned")
        if not FREE.match(m["licence"]):
            print(f"{r['id']}: licence {m['licence']!r} is not on the allowed list; skipped")
            bad += 1
            continue
        ext = Path(urllib.parse.urlparse(m["url"]).path).suffix.lower()
        dest = RAW / f"{r['id']}{ext}"
        if not (dest.exists() and dest.stat().st_size == m["size"] and sha1(dest) == m["sha1"]):
            part = dest.with_suffix(dest.suffix + ".part")
            download(m["url"], part)
            if part.stat().st_size != m["size"] or sha1(part) != m["sha1"]:
                part.unlink()
                print(f"{r['id']}: size or SHA-1 differs from Commons; refused")
                bad += 1
                continue
            part.rename(dest)
            time.sleep(PACE_S)
        out.append({"id": r["id"], "role": r["role"], "file": dest.name, "sha256": sha256(dest),
                    "retrieved": time.strftime("%Y-%m-%d"), **m})
        print(f"ok {r['id']} {m['licence']} {m['size']} bytes {r['title']}")
    META.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"fetched {len(out)} of {len(rs)}; {bad} refused")
    return 1 if bad else 0


def download(url: str, part: Path) -> None:
    """One file. On HTTP 429 wait as the server asks (Retry-After) and try again, at most 5 times."""
    for attempt in range(1, 6):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=120) as resp, open(part, "wb") as w:
                for chunk in iter(lambda: resp.read(1 << 20), b""):
                    w.write(chunk)
            return
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 5:
                raise
            wait = int(e.headers.get("Retry-After") or 0) or 30 * attempt
            print(f"HTTP 429; waiting {wait} s (attempt {attempt})")
            time.sleep(wait)


def decode() -> int:
    import numpy as np
    from scipy.signal import resample_poly

    CLEAN.mkdir(parents=True, exist_ok=True)
    meta = json.loads(META.read_text(encoding="utf-8"))
    for m in meta:
        src = RAW / m["file"]
        probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                                "stream=sample_rate,channels", "-of", "json", str(src)],
                               capture_output=True, text=True, check=True)
        st = json.loads(probe.stdout)["streams"][0]
        rate, ch = int(st["sample_rate"]), int(st["channels"])
        pcm = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(src), "-map", "0:a:0",
                              "-f", "f32le", "-acodec", "pcm_f32le", "-"], capture_output=True, check=True).stdout
        x = np.frombuffer(pcm, dtype="<f4").reshape(-1, ch).astype(np.float64).mean(axis=1)
        frac = Fraction(SR, rate)
        y = resample_poly(x, frac.numerator, frac.denominator) if rate != SR else x
        q = np.clip(np.round(y * 32768.0), -32768, 32767).astype("<i2")
        write_wav(CLEAN / f"{m['id']}.wav", q)
        print(f"{m['id']}: {rate} Hz x{ch} -> {len(q) / SR:.2f} s")
    return 0


def write_wav(path: Path, q) -> None:
    import wave

    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(q.tobytes())


def pins() -> int:
    meta = json.loads(META.read_text(encoding="utf-8"))
    lines = []
    for m in meta:
        for p in (RAW / m["file"], CLEAN / f"{m['id']}.wav"):
            lines.append(f"{sha256(p)}  {p.relative_to(ML).as_posix()}")
    PINS.write_text("\n".join(lines) + "\n")
    print(f"pinned {len(lines)} files")
    return 0


def check() -> int:
    bad = 0
    n = 0
    for line in PINS.read_text().splitlines():
        h, rel = line.split("  ", 1)
        p = ML / rel
        n += 1
        if not p.is_file() or sha256(p) != h:
            print(f"FAIL {rel}")
            bad += 1
    print(f"fresh pins: {n - bad} of {n} match")
    return 1 if bad or n == 0 else 0


def sha1(p: Path) -> str:
    return digest(p, "sha1")


def sha256(p: Path) -> str:
    return digest(p, "sha256")


def digest(p: Path, algo: str) -> str:
    h = hashlib.new(algo)
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    fn = {"fetch": fetch, "decode": decode, "pins": pins, "check": check}.get(cmd)
    if fn is None:
        print(__doc__)
        sys.exit(2)
    sys.exit(fn())
