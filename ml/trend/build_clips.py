#!/usr/bin/env python3
"""Build lane PO-TREND's replay clips and write the ground truth.

    python3 -I ml/trend/build_clips.py <fresh clean dir> <prereg2 dir>

Pass-by clips (every row of selection.csv, after fetch.py): bearing_truth.py on the stereo
decode. An accepted recording is cut to [t_lo - 30 s, t_hi + 20 s] (inside the file), mixed to
mono as the replay does ((left + right) / 2), scaled by one gain for the whole clip so its
loudest 1 s (in 0.25 s steps) is -15 dBFS RMS (less if the peak would pass 0.97), and written
after 32 blocks of silence (2.048 s, as the earlier counted clips) to
ml/data/trend/clips/pass-<id>.wav. The truth is moved to the clip's own time. One gain per
clip changes no slope in dB.

Controls:
- stationary sirens (the siren does not move relative to the microphone), from ml/fresh
  (pinned in ml/fresh/fresh-heldout.sha256): s01 and s02 (museum and police tone-sequence
  sirens), s03 (a museum fire truck), s04 (inside a fire truck's cab), s05 (from the driver's
  seat, its siren region only), s12 (a Whelen siren's tones). Each is cut to the first to last
  of its regions in ml/fresh/regions.csv, then built as above (ctl-sNN.wav).
- siren-long.wav from the 2026-12-11 counted set (tests/target/prereg2_clips.sha256), as is.
- music only: song40.wav (as is), and the first 40 s of ml/fresh m01 and m16 built as above.

Writes ml/trend/truth.csv and tests/target/trend_clips.sha256. Runs no detector or trend.
Prototype, not for real-world use.
"""
import csv, hashlib, os, sys, wave

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bearing_truth  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
RAW = os.path.join(ROOT, "ml", "data", "raw", "trend")
OUT = os.path.join(ROOT, "ml", "data", "trend", "clips")
SR = 16000
LEAD = 32 * 1024
BEFORE_S = 30.0
AFTER_S = 20.0


def read(path):
    with wave.open(path, "rb") as w:
        ch = w.getnchannels()
        assert w.getframerate() == SR and w.getsampwidth() == 2
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64)
    return x.reshape(-1, ch).T, ch


def build(mono: np.ndarray, name: str) -> tuple[str, str]:
    win = SR
    hop = SR // 4
    loud = max(np.sqrt(np.mean(mono[i:i + win] ** 2)) for i in range(0, max(1, len(mono) - win + 1), hop))
    gain = (32768 * 10 ** (-15 / 20)) / loud
    peak = np.max(np.abs(mono)) * gain
    if peak > 0.97 * 32767:
        gain *= 0.97 * 32767 / peak
    y = np.concatenate([np.zeros(LEAD), mono * gain])
    pcm = np.clip(np.round(y), -32768, 32767).astype("<i2")
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return path, hashlib.sha256(open(path, "rb").read()).hexdigest()


def main() -> int:
    fresh, prereg2 = sys.argv[1], sys.argv[2]
    rows = []
    pins = []
    for row in csv.DictReader(open(os.path.join(HERE, "selection.csv"))):
        i = row["freesound_id"]
        src = os.path.join(RAW, i, "stereo16k.wav")
        x, ch = read(src)
        rec = {"clip": f"pass-{i}.wav", "kind": "pass-by", "freesound_id": i, "author": row["author"],
               "split": row["split"], "accepted": "no", "reason": "", "t_lo": "", "t_hi": "", "direction": "",
               "cut_from_s": "", "clip_seconds": "", "sha256": ""}
        if ch != 2:
            rec["reason"] = "mono: no second channel for the bearing"
            rows.append(rec)
            continue
        t = bearing_truth.truth(src)
        if not t["accepted"]:
            rec["reason"] = t["reason"]
            rows.append(rec)
            continue
        start = max(0.0, t["t_lo"] - BEFORE_S)
        end = min(t["seconds"], t["t_hi"] + AFTER_S)
        a, b = int(round(start * SR)), int(round(end * SR))
        mono = (x[0][a:b] + x[1][a:b]) / 2
        path, sha = build(mono, rec["clip"])
        shift = LEAD / SR - start
        rec.update({"accepted": "yes", "t_lo": f"{t['t_lo'] + shift:.3f}", "t_hi": f"{t['t_hi'] + shift:.3f}",
                    "direction": t["direction"], "cut_from_s": f"{start:.3f}",
                    "clip_seconds": f"{(LEAD + len(mono)) / SR:.3f}", "sha256": sha})
        rows.append(rec)
        pins.append((sha, rec["clip"]))
    fresh_pins = {}
    for line in open(os.path.join(ROOT, "ml", "fresh", "fresh-heldout.sha256")):
        sha, p = line.split()
        fresh_pins[os.path.basename(p)] = sha if "/clean/" in p else fresh_pins.get(os.path.basename(p))
    regions = {}
    for r in csv.DictReader(open(os.path.join(ROOT, "ml", "fresh", "regions.csv"))):
        lo, hi = regions.get(r["id"], (1e9, 0))
        regions[r["id"]] = (min(lo, float(r["start_s"])), max(hi, float(r["end_s"])))
    for sid, kind in [("s01", "stationary"), ("s02", "stationary"), ("s03", "stationary"), ("s04", "stationary"),
                      ("s05", "stationary"), ("s12", "stationary"), ("m01", "music"), ("m16", "music")]:
        src = os.path.join(fresh, sid + ".wav")
        if hashlib.sha256(open(src, "rb").read()).hexdigest() != fresh_pins[sid + ".wav"]:
            raise SystemExit(f"{src}: SHA-256 differs from ml/fresh/fresh-heldout.sha256")
        x, ch = read(src)
        mono = x.mean(axis=0)
        if kind == "stationary":
            lo, hi = regions[sid]
            mono = mono[int(lo * SR):int(hi * SR)]
        else:
            mono = mono[:40 * SR]
        path, sha = build(mono, f"ctl-{sid}.wav")
        rows.append({"clip": f"ctl-{sid}.wav", "kind": kind, "freesound_id": "", "author": f"ml/fresh {sid}",
                     "split": "control", "accepted": "yes", "reason": "", "t_lo": "", "t_hi": "", "direction": "",
                     "cut_from_s": f"{regions[sid][0]:.3f}" if kind == "stationary" else "0.000",
                     "clip_seconds": f"{(LEAD + len(mono)) / SR:.3f}", "sha256": sha})
        pins.append((sha, f"ctl-{sid}.wav"))
    p2 = {line.split()[1]: line.split()[0] for line in open(os.path.join(ROOT, "tests", "target", "prereg2_clips.sha256"))}
    for name, kind in [("siren-long.wav", "stationary"), ("song40.wav", "music")]:
        src = os.path.join(prereg2, name)
        sha = hashlib.sha256(open(src, "rb").read()).hexdigest()
        if sha != p2[name]:
            raise SystemExit(f"{src}: SHA-256 differs from tests/target/prereg2_clips.sha256")
        os.makedirs(OUT, exist_ok=True)
        open(os.path.join(OUT, name), "wb").write(open(src, "rb").read())
        x, _ = read(src)
        rows.append({"clip": name, "kind": kind, "freesound_id": "", "author": "prereg2 set", "split": "control",
                     "accepted": "yes", "reason": "", "t_lo": "", "t_hi": "", "direction": "", "cut_from_s": "",
                     "clip_seconds": f"{x.shape[1] / SR:.3f}", "sha256": sha})
        pins.append((sha, name))
    with open(os.path.join(HERE, "truth.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(ROOT, "tests", "target", "trend_clips.sha256"), "w") as f:
        for sha, name in pins:
            f.write(f"{sha}  {name}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
