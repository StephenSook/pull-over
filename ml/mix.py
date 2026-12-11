#!/usr/bin/env python3
"""Write the fixed val and held-out mixes and their manifest (licence on every row).

Mix rule (ml/DATA-CARD.md, "Evaluation protocol"):
- fg and bg are trimmed to the shorter length; rms is over the whole trimmed clip.
- bg is scaled so 20*log10(rms(fg)/rms(bg)) == ratio_db. Any noise recorded inside
  the fg clip counts as fg.
- The sum is scaled to MIX_RMS_DBFS; if its peak then passes PEAK, it is scaled
  down to PEAK. Stored as 16 kHz mono int16.
- For one fg clip and one background type, the same bg clip is used at every
  ratio, so the ratio is the only thing that changes.

Songs (our own generated tracks, ml/DATA-CARD.md section 3) are cut into
non-overlapping 3.0 s segments from the start; a segment quieter than
SONG_MIN_DBFS RMS (silence, fades) is not used anywhere.

Item kinds (label in brackets):
  siren_alone [siren], siren+traffic [siren], siren+song [siren],
  siren+siren_song [siren]  (bg is a song with a siren sound in it),
  traffic_alone [not_siren], song_alone [not_siren], traffic+song [not_siren],
  and the SYNTHETIC placeholder kinds siren+synth_music [siren],
  synth_music_alone [not_siren], traffic+synth_music [not_siren].

Usage: python3 -I ml/mix.py
"""
from __future__ import annotations

import csv
import hashlib
import sys
from pathlib import Path

ML = Path(__file__).resolve().parent
sys.path.insert(0, str(ML))

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

SEED = 20261211
SONG_SEED = 20261212
RATIOS_DB = (10, 0, -6, -12, -18)
MIX_RMS_DBFS = -26.0
PEAK = 0.99
SEG = 48000  # 3.0 s at 16 kHz
SONG_MIN_DBFS = -50.0
DATA = ML / "data"
OUT = DATA / "mixes"


def load(rel: str) -> np.ndarray:
    x, sr = sf.read(DATA / rel, dtype="int16")
    assert sr == 16000 and x.ndim == 1, rel
    return x.astype(np.float64) / 32768.0


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x * x)))


def finish(x: np.ndarray) -> tuple[np.ndarray, float]:
    g = (10 ** (MIX_RMS_DBFS / 20)) / max(rms(x), 1e-12)
    y = x * g
    pk = float(np.max(np.abs(y)))
    if pk > PEAK:
        g *= PEAK / pk
        y = x * g
    return np.clip(np.round(y * 32768.0), -32768, 32767).astype(np.int16), g


def mix(fg: np.ndarray, bg: np.ndarray, ratio_db: float) -> np.ndarray:
    n = min(len(fg), len(bg))
    fg, bg = fg[:n], bg[:n]
    scale = rms(fg) / (max(rms(bg), 1e-12) * 10 ** (ratio_db / 20))
    return fg + bg * scale


def song_segments(r: dict) -> list[dict]:
    """3.0 s segments of one song take, loud enough to use. Each carries its audio."""
    x = load(r["path"])
    out = []
    for i in range(len(x) // SEG):
        a = x[i * SEG : (i + 1) * SEG]
        if 20 * np.log10(max(rms(a), 1e-12)) >= SONG_MIN_DBFS:
            out.append({**r, "path": f"{r['path']}#seg{i:02d}", "stem": f"{Path(r['path']).stem}_seg{i:02d}", "_audio": a})
    return out


def main() -> int:
    rows = list(csv.DictReader(open(DATA / "splits.csv")))
    out_rows = []
    skipped_quiet = {}
    for split in ("val", "heldout"):
        sirens = [r for r in rows if r["split"] == split and r["label"] == "siren" and r["augmented"] == "0"]
        traffic = [r for r in rows if r["split"] == split and r["class"] == "traffic"]
        music = [r for r in rows if r["split"] == split and r["class"] == "synth_music"]
        rng = np.random.default_rng(SEED + (0 if split == "val" else 1))

        def emit(kind, label, fg, bg, ratio, audio):
            pcm, gain = finish(audio)
            fstem = fg.get("stem") or Path(fg["path"]).stem
            bstem = (bg.get("stem") or Path(bg["path"]).stem) if bg else ""
            name = f"{kind}__{fstem}" + (f"__{bstem}__{ratio:+d}dB" if bg else "")
            rel = f"mixes/{split}/{name}.wav"
            (DATA / rel).parent.mkdir(parents=True, exist_ok=True)
            sf.write(DATA / rel, pcm, 16000, subtype="PCM_16")
            synthetic = int(fg["synthetic"] == "1" or (bg is not None and bg["synthetic"] == "1"))
            out_rows.append({
                "path": rel, "split": split, "kind": kind, "label": label,
                "ratio_db": "" if bg is None else ratio,
                "fg_path": fg["path"], "fg_class": fg["class"], "fg_licence": fg["licence"],
                "bg_path": bg["path"] if bg else "", "bg_class": bg["class"] if bg else "",
                "bg_licence": bg["licence"] if bg else "",
                "licence": fg["licence"] + (" + " + bg["licence"] if bg else ""),
                "synthetic": synthetic,
                "siren_in_song": int(fg.get("siren_in_song") == "1" or (bg is not None and bg.get("siren_in_song") == "1")),
                "gain": f"{gain:.6g}",
                "sha256": hashlib.sha256((DATA / rel).read_bytes()).hexdigest(),
            })

        # Unchanged from the first protocol (same seed, same order, same files).
        for s in sirens:
            emit("siren_alone", "siren", s, None, 0, load(s["path"]))
            for bgkind, pool in (("traffic", traffic), ("synth_music", music)):
                bg = pool[int(rng.integers(0, len(pool)))]
                for r in RATIOS_DB:
                    emit(f"siren+{bgkind}", "siren", s, bg, r, mix(load(s["path"]), load(bg["path"]), r))
        for t in traffic:
            emit("traffic_alone", "not_siren", t, None, 0, load(t["path"]))
            bg = music[int(rng.integers(0, len(music)))]
            for r in RATIOS_DB:
                emit("traffic+synth_music", "not_siren", t, bg, r, mix(load(t["path"]), load(bg["path"]), r))
        for m in music:
            emit("synth_music_alone", "not_siren", m, None, 0, load(m["path"]))

        # Our own songs (added 2026-12-10 after the music pin, commit 3be46a0).
        srng = np.random.default_rng(SONG_SEED + (0 if split == "val" else 1))
        takes = [r for r in rows if r["split"] == split and r["class"] == "song"]
        segs = {r["path"]: song_segments(r) for r in takes}
        for r in takes:
            n_all = len(load(r["path"])) // SEG
            skipped_quiet[r["path"]] = n_all - len(segs[r["path"]])
        plain = [g for r in takes if r["siren_in_song"] == "0" for g in segs[r["path"]]]
        sirenish = [g for r in takes if r["siren_in_song"] == "1" for g in segs[r["path"]]]
        everything = plain + sirenish
        for s in sirens:
            for kind, pool in (("siren+song", plain), ("siren+siren_song", sirenish)):
                bg = pool[int(srng.integers(0, len(pool)))]
                for r in RATIOS_DB:
                    emit(kind, "siren", s, bg, r, mix(load(s["path"]), bg["_audio"], r))
        for t in traffic:
            bg = everything[int(srng.integers(0, len(everything)))]
            for r in RATIOS_DB:
                emit("traffic+song", "not_siren", t, bg, r, mix(load(t["path"]), bg["_audio"], r))
        for g in everything:
            emit("song_alone", "not_siren", g, None, 0, g["_audio"])

    with open(OUT / "manifest.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0]))
        w.writeheader()
        w.writerows(out_rows)
    from collections import Counter
    c = Counter((r["split"], r["kind"]) for r in out_rows)
    for k in sorted(c):
        print(k, c[k])
    print("quiet song segments skipped:", skipped_quiet)
    print("rows", len(out_rows), "all have licence:", all(r["licence"] for r in out_rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
