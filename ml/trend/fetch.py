#!/usr/bin/env python3
"""Fetch lane PO-TREND's pass-by recordings (Freesound HQ previews) and decode them.

    python3 -I ml/trend/fetch.py

For each row of ml/trend/selection.csv: reads the sound's page and keeps the row only if the
page still shows the licence written in the row (CC0 1.0, CC BY 3.0 or CC BY 4.0), downloads
the HQ preview into its own folder ml/data/raw/trend/<id>/ (gitignored), checks it is an mp3
and that its SHA-256 matches the row, and decodes it with ffmpeg to 16 kHz 16-bit PCM keeping
its channels (stereo16k.wav, for the ground truth). A preview already there with the pinned
SHA-256 is not downloaded again. No login. Paced at one request every 3 s. Runs no detector.
Prototype, not for real-world use.
"""
import csv, hashlib, os, re, subprocess, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
RAW = os.path.join(ROOT, "ml", "data", "raw", "trend")
UA = {"User-Agent": "Mozilla/5.0 (research client)"}


def is_mp3(data: bytes) -> bool:
    return len(data) >= 20000 and (data[:3] == b"ID3" or (data[0] == 0xFF and (data[1] & 0xE0) == 0xE0))


def main() -> int:
    bad = 0
    for row in csv.DictReader(open(os.path.join(HERE, "selection.csv"))):
        i = row["freesound_id"]
        folder = os.path.join(RAW, i)
        mp3 = os.path.join(folder, "preview.mp3")
        page = urllib.request.urlopen(urllib.request.Request(row["page"], headers=UA), timeout=30).read().decode("utf8", "replace")
        time.sleep(3)
        if row["licence_url"].split("//", 1)[1] not in page:
            print(i, "FAIL licence on the page is no longer", row["licence"])
            bad += 1
            continue
        if not (os.path.exists(mp3) and hashlib.sha256(open(mp3, "rb").read()).hexdigest() == row["hq_preview_sha256"]):
            os.makedirs(folder, exist_ok=True)
            data = urllib.request.urlopen(urllib.request.Request(row["hq_preview"], headers=UA), timeout=60).read()
            time.sleep(3)
            if not is_mp3(data):
                print(i, "FAIL the download is not an mp3")
                bad += 1
                continue
            if hashlib.sha256(data).hexdigest() != row["hq_preview_sha256"]:
                print(i, "FAIL the preview's SHA-256 differs from the pin")
                bad += 1
                continue
            open(mp3, "wb").write(data)
        wav = os.path.join(folder, "stereo16k.wav")
        rc = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", mp3, "-ar", "16000",
                             "-c:a", "pcm_s16le", wav]).returncode
        if rc != 0:
            print(i, "FAIL ffmpeg", rc)
            bad += 1
            continue
        print(i, "ok", hashlib.sha256(open(wav, "rb").read()).hexdigest())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
