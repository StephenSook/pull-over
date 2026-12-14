#!/usr/bin/env python3
"""Detection under music, offline on the host: tools/po_sim.cpp on labelled mixes.

Prototype, not for real-world use. Host only: no QNX, no timing. Lead times are counted in
64 ms blocks of the input, never measured on a clock.

Each item is what the guest's counted case 3 does (tests/target/prereg_run.sh): the stereo's
song reaches the microphone 80 samples (5 ms) after the listener's reference window (the
MIXED path: mic reads the stereo 128 ms + 5 ms back, the listener 128 ms back), a siren
clip starts at block 32 (ONSET), and a hit is a warning raised within K = 8 blocks of it.

Sets
  dev    tuning and checking only (DATA-CARD amendment 3). Sirens: sireNNet train ("tune")
         and val ("check") originals. Songs: our songs' train takes (tune) and val takes
         (check). Never the old held-out clips, never the fresh set.
  fresh  the fresh held-out set (ml/fresh/), scored once, by docs/PREREG-ML-FRESH.md.

Commands (run from the repo root with ml/.venv/bin/python -I)
  build  <set> --clean DIR      make the items (WAVs under ml/data/sim/<set>/, gitignored)
  bins   --base SHA             compile po_sim for the base commit and for this tree
  run    <set> [--final]        run every condition, write results.jsonl
  report <results.jsonl>        tables (Wilson 95% intervals) as Markdown

Definitions (fixed in docs/PREREG-ML-FRESH.md before the fresh run):
  lead      the item's first SIREN block minus ONSET (the guest harness's rule)
  hit       0 <= lead <= K
  early     lead < -K: a false alarm before the siren (counted apart from misses)
  miss      neither (no warning, a warning after K, or a first warning within K before ONSET)
  negative  a song alone: a false alarm is any warning raised in the item
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import csv
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path
from statistics import median

ML = Path(__file__).resolve().parent
ROOT = ML.parent
sys.path.insert(0, str(ML))

import numpy as np  # noqa: E402

from stats import wilson  # noqa: E402

SR = 16000
B = 1024
ONSET = 32
K = 8
DELAY = 80          # samples: the MIXED path's 5 ms (src/mic/main.cpp kMixDelayNs - listener kRefDelayNs)
TAIL = 16           # blocks of song after the siren
SONG_DB = -15.0     # the song in the microphone, dBFS RMS (the guest's case-3 song measured -14.6)
RATIOS = (10, 0, -6, -12, -18)  # siren to music, dB (RMS over the siren's span)
NEG_S = 10.0        # seconds per song-alone item
# "Air" items: the song reaches the mic 300 ms after the reference, through a stand-in for a
# small speaker and a room (speaker()), as when a phone or laptop plays it. Longer lead-in.
AIR_DELAY = 4800    # samples (300 ms) beyond the reference
AIR_LEAD = 192      # blocks of song before the siren (12.3 s)
AIR_NEG_S = 20.0    # seconds per air song-alone item
AIR_SETTLE = 160    # blocks: air false alarms are also counted from this block on
AIR_RATIOS = (0, -6)
SIM = ML / "data" / "sim"
FRESH = ML / "fresh"
FRESH_CLEAN = ML / "data" / "fresh" / "clean"
SEED = 20261211


# ---- audio ---------------------------------------------------------------------------------
def read_wav(p: Path) -> np.ndarray:
    with wave.open(str(p), "rb") as w:
        if w.getframerate() != SR or w.getsampwidth() != 2:
            raise SystemExit(f"{p}: need 16 kHz 16-bit")
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64) / 32768.0
        if w.getnchannels() == 2:
            x = x.reshape(-1, 2).mean(axis=1)
    return x


def write_wav(p: Path, x: np.ndarray, clamp: bool) -> None:
    q = np.round(x * 32768.0)
    if not clamp and (q.max() > 32767 or q.min() < -32768):
        raise SystemExit(f"{p}: would clip")
    q = np.clip(q, -32768, 32767).astype("<i2")
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(q.tobytes())


def rms_db(x: np.ndarray) -> float:
    e = float(np.mean(x * x))
    return 10 * math.log10(e) if e > 0 else -200.0


def gain_to(x: np.ndarray, db: float) -> float:
    return 10 ** ((db - rms_db(x)) / 20)


# ---- items ---------------------------------------------------------------------------------
def blocks_for(n_samples: int) -> int:
    return ONSET + math.ceil(n_samples / B) + TAIL


def song_window(song: np.ndarray, off: int, n: int) -> tuple[np.ndarray, np.ndarray]:
    """(what the mic hears, the listener's reference) for n samples from song offset off."""
    return song[off - DELAY:off - DELAY + n], song[off:off + n]


def make_positive(x: np.ndarray, song: np.ndarray, off: int, ratio: float, mode: str):
    n = blocks_for(len(x)) * B
    mic_song, ref_song = song_window(song, off, n)
    span = slice(ONSET * B, ONSET * B + len(x))
    gs = gain_to(mic_song[span], SONG_DB)
    gx = gain_to(x, SONG_DB + ratio)
    mic = gs * mic_song
    mic[span] += gx * x
    ref = gs * ref_song
    if mode == "headroom":
        c = min(1.0, 0.99 / max(np.abs(mic).max(), 1e-9), 0.99 / max(np.abs(ref).max(), 1e-9))
        mic, ref = mic * c, ref * c
    return mic, ref


def make_alone(x: np.ndarray, song: np.ndarray, off: int):
    n = blocks_for(len(x)) * B
    _, ref_song = song_window(song, off, n)
    mic = np.zeros(n)
    span = slice(ONSET * B, ONSET * B + len(x))
    mic[span] = gain_to(x, SONG_DB) * x
    ref = gain_to(ref_song, SONG_DB) * ref_song
    c = min(1.0, 0.99 / max(np.abs(mic).max(), 1e-9), 0.99 / max(np.abs(ref).max(), 1e-9))
    return mic * c, ref * c


def speaker(x: np.ndarray) -> np.ndarray:
    """A fixed stand-in for a small speaker and a room: a high-pass and two reflections."""
    from scipy.signal import lfilter

    y = lfilter([1.0, -1.0], [1.0, -0.92], x)
    z = y.copy()
    z[37:] += 0.35 * y[:-37]
    z[113:] += 0.2 * y[:-113]
    return z


def air_window(song: np.ndarray, off: int, n: int) -> tuple[np.ndarray, np.ndarray]:
    """(the mic: the song AIR_DELAY + DELAY samples late, through speaker()), the reference)."""
    pad = 4096  # filter warm-up, dropped
    lag = AIR_DELAY + DELAY
    src = song[off - lag - pad:off - lag + n]
    return speaker(src)[pad:], song[off:off + n]


def make_air_positive(x: np.ndarray, song: np.ndarray, off: int, ratio: float):
    n = (AIR_LEAD + math.ceil(len(x) / B) + TAIL) * B
    mic_song, ref_song = air_window(song, off, n)
    span = slice(AIR_LEAD * B, AIR_LEAD * B + len(x))
    gs = gain_to(mic_song[span], SONG_DB)
    mic = gs * mic_song
    mic[span] += gain_to(x, SONG_DB + ratio) * x
    ref = gain_to(ref_song[span], SONG_DB) * ref_song
    c = min(1.0, 0.99 / max(np.abs(mic).max(), 1e-9), 0.99 / max(np.abs(ref).max(), 1e-9))
    return mic * c, ref * c


def make_air_negative(song: np.ndarray, off: int):
    n = int(AIR_NEG_S * SR) // B * B
    mic_song, ref_song = air_window(song, off, n)
    mic = gain_to(mic_song, SONG_DB) * mic_song
    ref = gain_to(ref_song, SONG_DB) * ref_song
    c = min(1.0, 0.99 / max(np.abs(mic).max(), 1e-9), 0.99 / max(np.abs(ref).max(), 1e-9))
    return mic * c, ref * c


def air_offset(rng: np.random.Generator, song: np.ndarray, n: int) -> int:
    lo = AIR_DELAY + DELAY + 4096
    hi = len(song) - n
    if hi <= lo:
        raise SystemExit("song too short for an air item")
    for _ in range(50):
        off = int(rng.integers(lo, hi))
        if rms_db(song[off:off + n]) > -50:
            return off
    raise SystemExit("no non-silent offset found")


def make_negative(song: np.ndarray, off: int):
    n = int(NEG_S * SR) // B * B
    mic_song, ref_song = song_window(song, off, n)
    gs = gain_to(mic_song, SONG_DB)
    mic, ref = gs * mic_song, gs * ref_song
    c = min(1.0, 0.99 / max(np.abs(mic).max(), 1e-9), 0.99 / max(np.abs(ref).max(), 1e-9))
    return mic * c, ref * c


def pick_offset(rng: np.random.Generator, song: np.ndarray, n: int, span: slice | None) -> int:
    """A seeded offset whose music is not near-silent over the span that matters."""
    hi = len(song) - n
    if hi <= DELAY:
        raise SystemExit("song too short for the item")
    for _ in range(50):
        off = int(rng.integers(DELAY, hi))
        seg = song[off - DELAY:off - DELAY + n]
        if rms_db(seg[span] if span else seg) > -50:
            return off
    raise SystemExit("no non-silent offset found")


# ---- sets ----------------------------------------------------------------------------------
def dev_sources(clean: Path) -> dict:
    rows = list(csv.DictReader(open(clean.parent / "splits.csv", newline="")))
    sirens = {"tune": [], "check": []}
    for r in rows:
        if r["class"] in ("ambulance", "firetruck", "police") and r["augmented"] == "0":
            part = {"train": "tune", "val": "check"}.get(r["split"])
            if part:
                sirens[part].append(clean.parent / r["path"])
    songs = {"tune": [clean / "own-music" / f"{s}_take1.wav" for s in ("windows-down", "alarm-drop")],
             "check": [clean / "own-music" / f"{s}_take2.wav" for s in ("windows-down", "alarm-drop")]}
    return {"sirens": sirens, "songs": songs}


def build_dev(clean: Path) -> list[dict]:
    src = dev_sources(clean)
    rng = np.random.default_rng(SEED)
    out = SIM / "dev"
    out.mkdir(parents=True, exist_ok=True)
    items = []
    for part, cap in (("tune", 90), ("check", 75)):
        sirens = sorted(src["sirens"][part])
        sirens = [sirens[i] for i in sorted(rng.choice(len(sirens), size=min(cap, len(sirens)), replace=False))]
        songs = {p.stem: read_wav(p) for p in src["songs"][part]}
        names = sorted(songs)
        for i, sp in enumerate(sirens):
            x = read_wav(sp)
            sname = names[i % len(names)]
            song = songs[sname]
            n = blocks_for(len(x)) * B
            span = slice(ONSET * B, ONSET * B + len(x))
            off = pick_offset(rng, song, n, span)
            tag = f"{part}_{sp.parent.name}_{sp.stem}"
            group = "siren_song" if "alarm-drop" in sname else "song"
            for ratio in RATIOS:
                for mode in ("headroom", "clamp"):
                    mic, ref = make_positive(x, song, off, ratio, mode)
                    items.append(save(out, f"{tag}__{sname}__{ratio:+d}__{mode}", mic, ref, mode == "clamp",
                                      kind="pos", part=part, group=group, ratio=ratio, mode=mode,
                                      siren=sp.name, song=sname, off=off))
            mic, ref = make_alone(x, song, off)
            items.append(save(out, f"{tag}__alone", mic, ref, False, kind="alone", part=part, group="alone",
                              siren=sp.name, song=sname, off=off))
        add_air(out, items, rng, part, [(sp, read_wav(sp)) for sp in sirens[::3]], songs, names,
                lambda sname: "siren_song" if "alarm-drop" in sname else "song")
        n = int(NEG_S * SR) // B * B
        for sname in names:
            song = songs[sname]
            for j, off in enumerate(range(DELAY, len(song) - n, n)):
                if rms_db(song[off - DELAY:off - DELAY + n]) <= -50:
                    continue
                mic, ref = make_negative(song, off)
                group = "siren_song" if "alarm-drop" in sname else "song"
                items.append(save(out, f"{part}_neg_{sname}_{j:02d}", mic, ref, False, kind="neg", part=part,
                                  group=group, song=sname, off=off))
    write_manifest(out, items)
    return items


def add_air(out: Path, items: list, rng, part: str, sirens: list, songs: dict, names: list, group_of) -> None:
    """Air items: each siren with one song at AIR_RATIOS, and one song-alone item per song."""
    for i, (tag, x) in enumerate(sirens):
        sname = names[i % len(names)]
        n = (AIR_LEAD + math.ceil(len(x) / B) + TAIL) * B
        off = air_offset(rng, songs[sname], n)
        label = tag.stem if isinstance(tag, Path) else tag
        for ratio in AIR_RATIOS:
            mic, ref = make_air_positive(x, songs[sname], off, ratio)
            items.append(save(out, f"{part}_air_{label}__{sname}__{ratio:+d}", mic, ref, False, kind="pos", air=True,
                              onset=AIR_LEAD, part=part, group="air_" + group_of(sname), ratio=ratio,
                              mode="headroom", siren=label, song=sname, off=off))
    n = int(AIR_NEG_S * SR) // B * B
    for sname in names:
        off = air_offset(rng, songs[sname], n)
        mic, ref = make_air_negative(songs[sname], off)
        items.append(save(out, f"{part}_air_neg_{sname}", mic, ref, False, kind="neg", air=True, part=part,
                          group="air_" + group_of(sname), song=sname, off=off))


def fresh_regions() -> dict[str, list[tuple[float, float]]]:
    regions: dict[str, list[tuple[float, float]]] = {}
    for r in csv.DictReader(open(FRESH / "regions.csv", newline="")):
        regions.setdefault(r["id"], []).append((float(r["start_s"]), float(r["end_s"])))
    return regions


def fresh_segments(seg_s: float = 3.0, cap: int = 8) -> list[tuple[str, int]]:
    """(siren id, start sample) for non-overlapping seg_s segments inside labelled regions."""
    out = []
    for sid, regs in sorted(fresh_regions().items()):
        got = 0
        for a, b in sorted(regs):
            t = a
            while t + seg_s <= b + 1e-9 and got < cap:
                out.append((sid, int(round(t * SR))))
                t += seg_s
                got += 1
    return out


def build_fresh() -> list[dict]:
    meta = json.loads((FRESH / "commons.json").read_text(encoding="utf-8"))
    role = {m["id"]: m["role"] for m in meta}
    songs = {i: read_wav(FRESH_CLEAN / f"{i}.wav") for i, r in role.items() if r in ("song", "siren_song")}
    regular = sorted(i for i, r in role.items() if r == "song")
    siren_songs = sorted(i for i, r in role.items() if r == "siren_song")
    rng = np.random.default_rng(SEED + 1)
    out = SIM / "fresh"
    out.mkdir(parents=True, exist_ok=True)
    items = []
    order = list(rng.permutation(regular))
    k = 0
    seg_n = 3 * SR
    for sid, start in fresh_segments():
        x = read_wav(FRESH_CLEAN / f"{sid}.wav")[start:start + seg_n]
        n = blocks_for(len(x)) * B
        span = slice(ONSET * B, ONSET * B + len(x))
        pairs = []
        for _ in range(2):
            pairs.append(order[k % len(order)])
            k += 1
        pairs += siren_songs
        for sname in pairs:
            song = songs[sname]
            off = pick_offset(rng, song, n, span)
            group = "siren_song" if sname in siren_songs else "song"
            for ratio in RATIOS:
                for mode in ("headroom", "clamp"):
                    mic, ref = make_positive(x, song, off, ratio, mode)
                    items.append(save(out, f"{sid}_{start}__{sname}__{ratio:+d}__{mode}", mic, ref, mode == "clamp",
                                      kind="pos", part="fresh", group=group, ratio=ratio, mode=mode,
                                      siren=f"{sid}@{start / SR:.1f}s", song=sname, off=off))
        song = songs[pairs[0]]
        off = pick_offset(rng, song, n, None)
        mic, ref = make_alone(x, song, off)
        items.append(save(out, f"{sid}_{start}__alone", mic, ref, False, kind="alone", part="fresh", group="alone",
                          siren=f"{sid}@{start / SR:.1f}s", song=pairs[0], off=off))
    air_sirens = []
    for sid, start in fresh_segments():
        air_sirens.append((f"{sid}_{start}", read_wav(FRESH_CLEAN / f"{sid}.wav")[start:start + seg_n]))
    add_air(out, items, rng, "fresh", air_sirens, songs, order, lambda sname: "song")
    add_air(out, items, rng, "fresh", [], songs, siren_songs, lambda sname: "siren_song")
    n = int(NEG_S * SR) // B * B
    for sname in regular + siren_songs:
        song = songs[sname]
        starts = np.linspace(DELAY, len(song) - n - 1, 6).astype(int)
        for j, off in enumerate(starts):
            if rms_db(song[off - DELAY:off - DELAY + n]) <= -50:
                continue
            mic, ref = make_negative(song, int(off))
            group = "siren_song" if sname in siren_songs else "song"
            items.append(save(out, f"neg_{sname}_{j}", mic, ref, False, kind="neg", part="fresh", group=group,
                              song=sname, off=int(off)))
    write_manifest(out, items)
    return items


def save(out: Path, name: str, mic: np.ndarray, ref: np.ndarray, clamp: bool, **info) -> dict:
    mp, rp = out / f"{name}.mic.wav", out / f"{name}.ref.wav"
    write_wav(mp, mic, clamp)
    write_wav(rp, ref, clamp)
    return {"name": name, "mic": mp.name, "ref": rp.name, **info}


def write_manifest(out: Path, items: list[dict]) -> None:
    with open(out / "items.jsonl", "w") as f:
        for it in items:
            f.write(json.dumps(it) + "\n")
    h = hashlib.sha256()
    for it in items:
        for k in ("mic", "ref"):
            h.update((out / it[k]).read_bytes())
    (out / "items.sha256").write_text(h.hexdigest() + "\n")
    print(f"{len(items)} items in {out}, content sha256 {h.hexdigest()}")


def export_guest(out: Path) -> None:
    """Clips for the guest's MIXED-path runs (lane PO-Q1), from the fresh set, with SHA-256.

    For each siren recording, its first 3.0 s segment: 32 blocks of silence, then the
    segment at -15 dBFS RMS (0 dB against the songs) and at -21 dBFS RMS (-6 dB). Three
    songs (m01 vocal rock, m16 trap, n01 the siren-sound piece): 40 s from the middle, at
    -15 dBFS RMS over the 40 s. The guest's mic adds the stereo at full level (MIXED), so
    these are the levels the listener hears, clamped where they pass full scale.
    """
    out.mkdir(parents=True, exist_ok=True)
    lines = []
    seen = set()
    for sid, start in fresh_segments():
        if sid in seen:
            continue
        seen.add(sid)
        x = read_wav(FRESH_CLEAN / f"{sid}.wav")[start:start + 3 * SR]
        for db in (-15, -21):
            y = np.concatenate([np.zeros(ONSET * B), gain_to(x, db) * x])
            c = min(1.0, 0.99 / max(np.abs(y).max(), 1e-9))
            name = f"siren-{sid}-{abs(db)}dBFS.wav"
            write_wav(out / name, y * c, False)
            lines.append(f"{hashlib.sha256((out / name).read_bytes()).hexdigest()}  {name}")
    for sid in ("m01", "m16", "n01"):
        s = read_wav(FRESH_CLEAN / f"{sid}.wav")
        mid = len(s) // 2 - 20 * SR
        y = s[mid:mid + 40 * SR]
        y = gain_to(y, SONG_DB) * y
        c = min(1.0, 0.99 / max(np.abs(y).max(), 1e-9))
        name = f"song-{sid}-40s.wav"
        write_wav(out / name, y * c, False)
        lines.append(f"{hashlib.sha256((out / name).read_bytes()).hexdigest()}  {name}")
    (out / "guest-clips.sha256").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


# ---- binaries ------------------------------------------------------------------------------
CXX = os.environ.get("CXX", "c++")
FLAGS = ["-std=c++20", "-O2", "-DNDEBUG", "-Wall", "-Wextra", "-Werror"]


def hop_of(tree: Path) -> int:
    text = (tree / "src" / "classifier" / "main.cpp").read_text()
    for line in text.splitlines():
        if "kWindowHopFrames" in line and "constexpr" in line:
            return int(line.split("=")[1].split(";")[0].strip())
    raise SystemExit(f"{tree}: no kWindowHopFrames")


def build_bin(tree: Path, out: Path) -> None:
    srcs = sorted(str(p) for p in (tree / "src" / "core").glob("*.cpp"))
    cmd = [CXX, *FLAGS, f"-I{tree / 'src'}", f"-I{tree / 'ml' / 'export'}", str(ROOT / "tools" / "po_sim.cpp"),
           *srcs, "-o", str(out)]
    subprocess.run(cmd, check=True)


def bins(base: str) -> None:
    out = SIM / "bin"
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        arch = subprocess.run(["git", "-C", str(ROOT), "archive", base, "src", "ml/export"], capture_output=True,
                              check=True).stdout
        subprocess.run(["tar", "-x", "-C", td], input=arch, check=True)
        build_bin(Path(td), out / "po_sim_base")
        base_hop = hop_of(Path(td))
    build_bin(ROOT, out / "po_sim_lane")
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", "src", "tools/po_sim.cpp",
                            "ml/export"], capture_output=True, text=True, check=True).stdout.strip()
    info = {"base": base, "base_hop": base_hop, "lane": head, "lane_dirty": bool(dirty), "lane_hop": hop_of(ROOT),
            "cxx": subprocess.run([CXX, "--version"], capture_output=True, text=True).stdout.splitlines()[0],
            "flags": FLAGS}
    (out / "bins.json").write_text(json.dumps(info, indent=1) + "\n")
    print(json.dumps(info))


# ---- runs ----------------------------------------------------------------------------------
def conditions(binfo: dict, final: bool) -> list[dict]:
    out = []
    for code in ("base", "lane"):
        hop = binfo[f"{code}_hop"]
        for gate in ("on", "off"):
            for ai in ("on", "off"):
                for mode in ("headroom", "clamp"):
                    out.append({"code": code, "gate": gate, "ai": ai, "mode": mode, "drop": 0.0, "hop": hop})
        for ai in ("on", "off"):
            out.append({"code": code, "gate": "on", "ai": ai, "mode": "headroom", "drop": 0.1, "hop": hop})
    return out


def applies(cond: dict, it: dict) -> bool:
    if it.get("air"):
        return cond["gate"] == "on" and cond["mode"] == "headroom" and cond["drop"] == 0
    if it["kind"] == "pos":
        return cond["mode"] == it["mode"]
    return cond["mode"] == "headroom"  # alone and negative items have no clamped variant


def run_one(binp: Path, d: Path, it: dict, cond: dict, seed: int) -> dict:
    onset = it.get("onset", ONSET) if it["kind"] != "neg" else -1
    cmd = [str(binp), "--mic", str(d / it["mic"]), "--onset", str(onset), "--hop", str(cond["hop"])]
    if it.get("air"):
        cmd += ["--settle", str(AIR_SETTLE)]
    if cond["gate"] == "on":
        cmd += ["--ref", str(d / it["ref"])]
    if cond["ai"] == "on":
        cmd += ["--ai"]
    if cond["drop"] > 0:
        cmd += ["--drop", str(cond["drop"]), "--seed", str(seed)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit(f"po_sim failed ({p.returncode}): {' '.join(cmd)}\n{p.stderr}")
    return json.loads(p.stdout.strip().splitlines()[-1])


def run(set_name: str, final: bool, out_path: Path | None, only: str | None = None, fast: bool = False) -> Path:
    d = SIM / set_name
    if set_name == "fresh":
        if not final:
            raise SystemExit("the fresh set is scored once, by docs/PREREG-ML-FRESH.md: pass --final")
        chk = subprocess.run([sys.executable, "-I", str(ML / "fetch_fresh.py"), "check"])
        if chk.returncode != 0:
            raise SystemExit("fresh pins do not match: refusing to score")
    binfo = json.loads((SIM / "bin" / "bins.json").read_text())
    if final and binfo["lane_dirty"]:
        raise SystemExit("the lane binary was built from uncommitted code: commit, rebuild bins, then run")
    items = [json.loads(line) for line in open(d / "items.jsonl")]
    if not items:
        raise SystemExit(f"{d / 'items.jsonl'} is empty")
    conds = conditions(binfo, final)
    if only:  # development only: one binary (label=path) on the lane's conditions
        if final:
            raise SystemExit("--only is for development runs")
        label, path = only.split("=", 1)
        conds = [dict(c, code=label, path=path) for c in conds if c["code"] == "lane"]
    if os.environ.get("PO_SIM_HOP"):  # development only: try another classifier hop
        if final:
            raise SystemExit("PO_SIM_HOP is for development runs")
        conds = [dict(c, hop=int(os.environ["PO_SIM_HOP"])) for c in conds]
    if fast:
        if final:
            raise SystemExit("--fast is for development runs")
        conds = [c for c in conds if c["mode"] == "headroom" and c["drop"] == 0 and c["gate"] == "on"]
    jobs = []
    for ci, cond in enumerate(conds):
        binp = Path(cond.pop("path")) if "path" in cond else SIM / "bin" / f"po_sim_{cond['code']}"
        for ii, it in enumerate(items):
            if applies(cond, it):
                jobs.append((binp, it, cond, SEED + ii))
    if not jobs:
        raise SystemExit("no jobs match the selected conditions")
    out_path = out_path or (d / "results.jsonl")
    if final and out_path.exists():
        raise SystemExit(f"{out_path} exists: the fresh set is scored once")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    # At most PO_SIM_JOBS (default 4) runs at once: the Mac stays usable. Run under nice -n 10.
    with tempfile.TemporaryDirectory(dir=out_path.parent) as tmp:
        pending = Path(tmp) / "results.jsonl"
        with cf.ThreadPoolExecutor(max_workers=int(os.environ.get("PO_SIM_JOBS", "4"))) as ex, pending.open("w") as f:
            futs = {ex.submit(run_one, b, d, it, c, s): (it, c) for b, it, c, s in jobs}
            for fu in cf.as_completed(futs):
                it, c = futs[fu]
                res = fu.result()
                f.write(json.dumps({"item": it["name"], **{k: it.get(k) for k in ("kind", "part", "group", "ratio")},
                                    **c, **res}) + "\n")
        if final:
            os.link(pending, out_path)  # Never replace a final result published by another run.
        else:
            pending.replace(out_path)
    print(f"{len(jobs)} runs in {time.time() - t0:.0f} s -> {out_path}")
    return out_path


# ---- report --------------------------------------------------------------------------------
def outcome(r: dict) -> str:
    if r["kind"] == "neg":
        return "fa" if r["warnings"] > 0 else "ok"
    f = r["first_siren"]
    if f < 0:
        return "miss"
    lead = f - r["onset"]
    if lead < -K:
        return "early"
    return "hit" if 0 <= lead <= K else "miss"


def pct(k: int, n: int) -> str:
    lo, hi = wilson(k, n)
    return f"{k}/{n} ({100 * k / n:.0f}%, {100 * lo:.0f} to {100 * hi:.0f})" if n else "0/0"


def load_results(path: Path) -> list[dict]:
    """results.jsonl as written by run, or the committed results.csv (evidence/ml/fresh-*)."""
    if path.suffix != ".csv":
        return [json.loads(line) for line in open(path)]
    ints = ("ratio", "hop", "onset", "blocks", "first_siren", "warnings", "late_warnings", "hints", "windows",
            "ref_dropped", "bulk")
    rows = []
    for r in csv.DictReader(open(path, newline="")):
        for k in ints:
            r[k] = int(r[k]) if r.get(k, "") not in ("", None) else None
        r["drop"] = float(r["drop"])
        rows.append(r)
    return rows


def report(path: Path, part: str | None = None) -> str:
    rows = load_results(path)
    if part:
        rows = [r for r in rows if r["part"] == part]
    lines = []
    key = lambda r: (r["code"], r["gate"], r["ai"], r["mode"], r["drop"])  # noqa: E731
    conds = sorted({key(r) for r in rows}, key=lambda c: (c[4], c[3], c[1], c[2], c[0]))
    groups = sorted({r["group"] for r in rows if r["kind"] == "pos"})
    for group in groups:
        lines.append(f"\n### Siren under music: {group} (hits within {K} blocks, Wilson 95%)\n")
        lines.append("| code | gate | AI | mix | ref drop | " + " | ".join(f"{q:+d} dB" for q in RATIOS) +
                     " | all | early FA | median lead |")
        lines.append("|" + "---|" * (8 + len(RATIOS)))
        for c in conds:
            sel = [r for r in rows if r["kind"] == "pos" and r["group"] == group and key(r) == c]
            if not sel:
                continue
            cells = []
            for q in RATIOS:
                s = [r for r in sel if r["ratio"] == q]
                cells.append(pct(sum(outcome(r) == "hit" for r in s), len(s)))
            hits = [r for r in sel if outcome(r) == "hit"]
            leads = [r["first_siren"] - r["onset"] for r in hits]
            med = f"{median(leads):g}" if leads else "-"
            lines.append(f"| {c[0]} | {c[1]} | {c[2]} | {c[3]} | {c[4]:g} | " + " | ".join(cells) +
                         f" | {pct(len(hits), len(sel))} | {sum(outcome(r) == 'early' for r in sel)} | {med} |")
    lines.append(f"\n### Siren alone (hits within {K} blocks)\n")
    lines.append("| code | gate | AI | ref drop | hits | median lead |")
    lines.append("|---|---|---|---|---|---|")
    for c in conds:
        sel = [r for r in rows if r["kind"] == "alone" and key(r) == c]
        if sel:
            hits = [r for r in sel if outcome(r) == "hit"]
            leads = [r["first_siren"] - r["onset"] for r in hits]
            med = f"{median(leads):g}" if leads else "-"
            lines.append(f"| {c[0]} | {c[1]} | {c[2]} | {c[4]:g} | {pct(len(hits), len(sel))} | "
                         f"{med} |")
    lines.append(f"\n### Songs alone ({NEG_S:g} s items): items with a false alarm\n")
    ng = sorted({r["group"] for r in rows if r["kind"] == "neg" and not r["group"].startswith("air")})
    lines.append("| code | gate | AI | ref drop | " + " | ".join(ng) + " | warnings raised |")
    lines.append("|" + "---|" * (5 + len(ng)))
    for c in conds:
        sel = [r for r in rows if r["kind"] == "neg" and not r["group"].startswith("air") and key(r) == c]
        if sel:
            cells = [pct(sum(outcome(r) == "fa" for r in sel if r["group"] == g), sum(r["group"] == g for r in sel))
                     for g in ng]
            lines.append(f"| {c[0]} | {c[1]} | {c[2]} | {c[4]:g} | " + " | ".join(cells) +
                         f" | {sum(r['warnings'] for r in sel)} |")
    air = [r for r in rows if r["kind"] == "neg" and r["group"].startswith("air")]
    if air:
        lines.append(f"\n### Air songs alone ({AIR_NEG_S:g} s, the song {AIR_DELAY} samples late through a speaker"
                     f" stand-in): items with a false alarm, any time and from block {AIR_SETTLE} on\n")
        lines.append("| code | gate | AI | any time | from block " + str(AIR_SETTLE) + " |")
        lines.append("|---|---|---|---|---|")
        for c in conds:
            sel = [r for r in air if key(r) == c]
            if sel:
                lines.append(f"| {c[0]} | {c[1]} | {c[2]} | {pct(sum(r['warnings'] > 0 for r in sel), len(sel))} | "
                             f"{pct(sum(r.get('late_warnings', 0) > 0 for r in sel), len(sel))} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("set", choices=("dev", "fresh"))
    b.add_argument("--clean", type=Path, default=ML / "data" / "clean")
    bb = sub.add_parser("bins")
    bb.add_argument("--base", required=True)
    r = sub.add_parser("run")
    r.add_argument("set", choices=("dev", "fresh"))
    r.add_argument("--final", action="store_true")
    r.add_argument("--out", type=Path)
    r.add_argument("--only", help="development: LABEL=PATH runs one binary on the lane's conditions")
    r.add_argument("--fast", action="store_true", help="development: headroom mix, gate on, no drops")
    eg = sub.add_parser("export-guest")
    eg.add_argument("out", type=Path)
    rp = sub.add_parser("report")
    rp.add_argument("results", type=Path)
    rp.add_argument("--part")
    a = ap.parse_args()
    if a.cmd == "build":
        build_dev(a.clean) if a.set == "dev" else build_fresh()
    elif a.cmd == "bins":
        bins(a.base)
    elif a.cmd == "export-guest":
        export_guest(a.out)
    elif a.cmd == "run":
        run(a.set, a.final, a.out, a.only, a.fast)
    else:
        print(report(a.results, a.part))
    return 0


if __name__ == "__main__":
    sys.exit(main())
