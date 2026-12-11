#!/usr/bin/env python3
"""Amendment 2 sweep (ml/DATA-CARD.md): trials on Modal GPUs, with a cost guard in code.

Local steps (the ml venv, run from the repo root):
  ml/.venv/bin/python -I ml/sweep_modal.py pack     # data pack: train clips, val windows, train-song items
  ml/.venv/bin/python -I ml/sweep_modal.py ref      # AUC_ref and R12_ref of the shipped run-2 model (val only)
  ml/.venv/bin/python -I ml/sweep_modal.py smoke    # 1 tiny training per fold on the CPU, to test the code
  ml/.venv/bin/python -I ml/sweep_modal.py table    # sweep table, winner, confirmation verdict
Modal steps (the modal CLI):
  modal run ml/sweep_modal.py --phase sweep         # trials 0..31, seed 7; guard stops launching at $4.50
  modal run ml/sweep_modal.py --phase confirm --winner N   # winner and B0 with seeds 8 and 9; guard $6.00

The pack drops held-out rows from splits.csv and manifest.csv before any audio file is
opened, so nothing in the sweep can read held-out data. Results go to ml/runs/sweep/
(gitignored). The cost guard estimates each call as container seconds times Modal's
published per-second prices (read 2026-12-10 at modal.com/pricing) for what the
function requests: one L4, CPU_CORES physical cores and MEM_GIB GiB.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import csv
import json
import random
import sys
import time
from pathlib import Path

ML = Path(__file__).resolve().parent
OUT = ML / "runs" / "sweep"
PACK = ML / "data" / "sweep"
PACK_FILES = ("pack.json", "train_audio.npz", "splits_train.csv", "val.npz", "loso.npz")
CODE_FILES = ("frontend.py", "model.py", "train.py", "quantize.py", "int8_ref.py", "stats.py", "mix.py", "sweep_lib.py")
# The shipped run-2 model. In a worktree whose ml/data links to the main checkout, its runs/ sit beside that data.
RUN2 = (ML / "data").resolve().parent / "runs" / "B_auc_m15"

# Modal published prices, USD per second (modal.com/pricing, read 2026-12-10).
PRICE_L4 = 0.000206
PRICE_CPU_CORE = 0.0000131
PRICE_MEM_GIB = 0.00000222
CPU_CORES = 2.0
MEM_GIB = 8
RATE = PRICE_L4 + CPU_CORES * PRICE_CPU_CORE + MEM_GIB * PRICE_MEM_GIB  # USD per container second
BOOT_S = 60.0  # container start and image load, not inside the function's own timer
GUARD_SWEEP = 4.50  # stop launching sweep trials at this estimated total
GUARD_ALL = 6.00  # launch nothing after this estimated total
TIMEOUT_S = 3600
SEED = 7
CONFIRM_SEEDS = (8, 9)
N_TRIALS = 32

# ---------------------------------------------------------------- trials (fixed before training)
BASE = {"channels": [8, 16, 32], "min_db": -15, "music_min_db": -15, "level": [-46, -10], "pitch_cents": 0,
        "stretch": 0.0, "neg": "base", "spec": "none", "dropout": 0.0, "wd": 1e-4, "ls": 0.0, "epochs": 60,
        "lr": 3e-3}  # trial 0 = B0, run 2's recipe
ONE_FACTOR = [
    {"channels": [16, 32, 48]}, {"channels": [12, 24, 32]}, {"neg": "more"}, {"neg": "most"},
    {"spec": "light"}, {"spec": "heavy"}, {"pitch_cents": 100, "stretch": 0.08}, {"music_min_db": -9},
    {"level": [-52, -6]}, {"dropout": 0.25}, {"wd": 1e-2}, {"ls": 0.1}, {"epochs": 90}, {"lr": 5e-3},
]
COMBOS = [
    {"channels": [16, 32, 48], "neg": "most", "spec": "light", "pitch_cents": 100, "stretch": 0.08,
     "dropout": 0.1, "ls": 0.05},
    {"channels": [12, 24, 48], "neg": "more", "spec": "heavy", "pitch_cents": 50, "stretch": 0.05,
     "music_min_db": -12, "wd": 1e-3},
]
GRID = {
    "channels": [[8, 16, 32], [12, 24, 32], [16, 32, 32], [12, 24, 48], [16, 32, 48]],
    "min_db": [-18, -15, -12],
    "music_min_db": [-18, -15, -12, -9],
    "level": [[-46, -10], [-52, -6], [-40, -14]],
    "pitch_cents": [0, 50, 100],
    "stretch": [0.0, 0.05, 0.08],
    "neg": ["base", "more", "most"],
    "spec": ["none", "light", "heavy"],
    "dropout": [0.0, 0.1, 0.25],
    "wd": [1e-4, 1e-3, 1e-2],
    "ls": [0.0, 0.05, 0.1],
    "epochs": [40, 60, 90],
    "lr": [2e-3, 3e-3, 5e-3],
}
GRID_SEED = 20261213


def params_of(ch: list[int]) -> int:
    c1, c2, c3 = ch
    return (9 * c1 + c1) + (9 * c1 * c2 + c2) + (9 * c2 * c3 + c3) + (2 * c3 + 2)


def trials() -> list[dict]:
    out = [dict(BASE)] + [{**BASE, **d} for d in ONE_FACTOR] + [{**BASE, **d} for d in COMBOS]
    rng = random.Random(GRID_SEED)
    while len(out) < N_TRIALS:
        c = {k: rng.choice(v) for k, v in GRID.items()}
        if c not in out:
            out.append(c)
    for c in out:
        assert params_of(c["channels"]) <= 20_000
    return out


def tag_of(trial: int, seed: int) -> str:
    return f"t{trial:02d}_s{seed}"


# ---------------------------------------------------------------- ledger and guard
def load_results() -> dict[str, dict]:
    res = {}
    for f in sorted(OUT.glob("*/result.json")):
        res[f.parent.name] = json.loads(f.read_text())
    return res


def spent_estimate() -> float:
    total = 0.0
    for f in sorted(OUT.glob("*/cost.json")):
        total += json.loads(f.read_text())["est_usd"]
    return total


FOLDS = ("full", "loso_windows-down", "loso_alarm-drop")


def projected(cfg: dict, results: dict[str, dict]) -> float:
    """Conservative cost guess for one call: the slowest seconds per epoch seen so far for this
    width (x1.5 if the width has not run yet), x1.3, plus the largest fixed time seen and boot."""
    rs = [r for r in results.values() if "cost" in r]
    if not rs:
        return RATE * 1800.0

    def per_epoch(r: dict) -> float:
        return max(r[k]["train_s"] for k in FOLDS) / r["cfg"]["epochs"]

    same = [per_epoch(r) for r in rs if r["cfg"]["channels"] == cfg["channels"]]
    pe = max(same) if same else 1.5 * max(per_epoch(r) for r in rs)
    fixed = max(r["container_seconds"] - sum(r[k]["train_s"] for k in FOLDS) for r in rs)
    return RATE * (1.3 * 3 * cfg["epochs"] * pe + fixed + BOOT_S)


def record_cost(tag: str, seconds: float, ok: bool) -> float:
    est = RATE * (seconds + BOOT_S)
    d = OUT / tag
    d.mkdir(parents=True, exist_ok=True)
    (d / "cost.json").write_text(json.dumps({"tag": tag, "container_seconds": round(seconds, 1), "boot_s": BOOT_S,
                                             "rate_usd_per_s": RATE, "est_usd": est, "ok": ok}, indent=1))
    return est


def save_result(tag: str, out: dict, seconds: float) -> None:
    d = OUT / tag
    d.mkdir(parents=True, exist_ok=True)
    (d / "best.pt").write_bytes(out.pop("full_ckpt"))
    est = record_cost(tag, seconds, True)
    out["cost"] = {"container_seconds": round(seconds, 1), "est_usd": est}
    (d / "result.json").write_text(json.dumps(out, indent=1))


# ---------------------------------------------------------------- Modal
try:
    import modal
except ImportError:  # the local venv steps do not need it
    modal = None

if modal is not None:
    app = modal.App("pull-over-ml-sweep")
    image = modal.Image.debian_slim(python_version="3.13").pip_install(
        "torch==2.15.0", "numpy==2.5.5", "scipy==1.18.1", "soundfile==0.14.0")
    for name in CODE_FILES:
        image = image.add_local_file(ML / name, f"/root/ml/{name}")
    for name in PACK_FILES:
        image = image.add_local_file(PACK / name, f"/root/ml/data/sweep/{name}")

    @app.function(image=image, gpu="L4", cpu=CPU_CORES, memory=MEM_GIB * 1024, timeout=TIMEOUT_S, retries=0)
    def trial_fn(cfg: dict, seed: int, tag: str) -> dict:
        t0 = time.time()
        sys.path.insert(0, "/root/ml")
        import torch

        import sweep_lib as sl
        import train as tr

        pack = sl.Pack(Path("/root/ml/data/sweep"))
        tr.load_pcm = pack.load_pcm  # calibration's CPU Sampler reads clips from the pack
        out = sl.run_trial(pack, cfg, seed, torch.device("cuda"), log=lambda m: print(f"[{tag}] {m}", flush=True))
        out["gpu"] = torch.cuda.get_device_name(0)
        out["torch"] = str(torch.__version__)  # a plain str: the local side has no torch to unpickle TorchVersion
        out["container_seconds"] = round(time.time() - t0, 1)
        ckpt = out.pop("full_ckpt")
        out = json.loads(json.dumps(out))  # plain types only: the local side has no torch or numpy
        out["full_ckpt"] = ckpt
        return out

    @app.local_entrypoint()
    def main(phase: str = "sweep", winner: int = -1, max_parallel: int = 8) -> None:
        OUT.mkdir(parents=True, exist_ok=True)
        ts = trials()
        if phase == "smoke":
            jobs, guard = [("smoke_gpu", {**BASE, "epochs": 2}, SEED, -1)], GUARD_ALL
        elif phase == "sweep":
            jobs, guard = [(tag_of(i, SEED), c, SEED, i) for i, c in enumerate(ts)], GUARD_SWEEP
        elif phase == "confirm":
            assert 0 < winner < len(ts), "pass --winner N (the trial picked by the table step)"
            jobs = [(tag_of(i, s), ts[i], s, i) for s in CONFIRM_SEEDS for i in (winner, 0)]
            guard = GUARD_ALL
        else:
            raise SystemExit(f"unknown phase {phase}")
        done = load_results()
        jobs = [j for j in jobs if j[0] not in done]
        log = open(OUT / "guard.log", "a")

        def note(msg: str) -> None:
            line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
            print(line, flush=True)
            log.write(line + "\n")
            log.flush()

        note(f"phase {phase}: {len(jobs)} jobs, guard ${guard:.2f}, spent so far ${spent_estimate():.3f}, rate ${RATE:.8f}/s")
        inflight: dict[cf.Future, tuple] = {}
        stopped = False
        with cf.ThreadPoolExecutor(max_workers=max_parallel) as ex:
            queue = list(jobs)
            while queue or inflight:
                while queue and len(inflight) < max_parallel and not stopped:
                    tag, cfg, seed, trial = queue[0]
                    results = load_results()
                    proj_inflight = sum(projected(j[1], results) for j in inflight.values())
                    need = spent_estimate() + proj_inflight + projected(cfg, results)
                    if need > guard:
                        note(f"GUARD: not launching {tag}: spent+inflight+next = ${need:.3f} > ${guard:.2f}")
                        stopped = True
                        break
                    queue.pop(0)
                    note(f"launch {tag} (trial {trial}, seed {seed}); projected total ${need:.3f}")
                    fut = ex.submit(trial_fn.remote, {**cfg, "trial": trial}, seed, tag)
                    inflight[fut] = (tag, cfg, seed, trial, time.time())
                if not inflight:
                    break
                finished, _ = cf.wait(list(inflight), return_when=cf.FIRST_COMPLETED)
                for fut in finished:
                    tag, cfg, seed, trial, t_sub = inflight.pop(fut)
                    try:
                        out = fut.result()
                        out["trial"], out["tag"] = trial, tag
                        save_result(tag, out, out["container_seconds"])
                        note(f"done {tag}: FA_loso {out['FA_loso']:.4f} AUC {out['AUC']:.4f} R12 {out['R12']:.4f} "
                             f"T {out['full']['T']} {out['container_seconds']:.0f}s; spent ${spent_estimate():.3f}")
                    except Exception as e:  # noqa: BLE001 - recorded, and charged at local wall time
                        est = record_cost(f"{tag}__failed_{int(time.time())}", time.time() - t_sub, False)  # kept apart from a later retry
                        note(f"FAILED {tag}: {type(e).__name__}: {e}; charged ${est:.3f} (local wall time)")
        note(f"phase {phase} finished; estimated total ${spent_estimate():.3f}; stopped by guard: {stopped}")


# ---------------------------------------------------------------- local steps (ml venv)
def _lib():
    sys.path.insert(0, str(ML))
    import sweep_lib as sl
    import train as tr

    return sl, tr


def build_pack() -> int:
    import hashlib

    import numpy as np
    import soundfile as sf

    sys.path.insert(0, str(ML))
    import frontend as fe
    import mix
    import sweep_lib as sl
    import train as tr

    data = ML / "data"
    PACK.mkdir(parents=True, exist_ok=True)
    # Held-out rows are dropped here, before any audio file is opened.
    rows = [r for r in csv.DictReader(open(data / "splits.csv")) if r["split"] in ("train", "val")]
    mrows = [r for r in csv.DictReader(open(data / "mixes" / "manifest.csv")) if r["split"] == "val"]
    for r in rows + mrows:
        assert "heldout" not in r["path"], r["path"]
    trows = [r for r in rows if r["split"] == "train"]
    clips = []
    for r in trows:
        x, sr = sf.read(data / r["path"], dtype="int16")
        assert sr == 16000 and x.ndim == 1, r["path"]
        clips.append(x)
    lens = np.array([len(c) for c in clips], np.int64)
    starts = np.concatenate([[0], np.cumsum(lens)[:-1]]).astype(np.int64)
    np.savez(PACK / "train_audio.npz", audio=np.concatenate(clips), starts=starts, lens=lens)
    with open(PACK / "splits_train.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(trows[0]))
        w.writeheader()
        w.writerows(trows)

    tr.DATA = data
    vx, vy, vrows = tr.val_set(mrows)
    songs = []
    for r in vrows:
        bits = 0
        for part in (r["fg_path"], r["bg_path"]):
            s = sl.song_of(part.split("#", 1)[0]) if part else None
            bits |= sl.SONG_BIT[s] if s else 0
        songs.append(bits)
    np.savez(PACK / "val.npz", lm=vx.astype(np.float32), label=vy.astype(np.int8),
             real=np.array([r["synthetic"] == "0" for r in vrows]),
             kind=np.array([sl.KINDS.index(r["kind"]) for r in vrows], np.int8),
             ratio=np.array([int(r["ratio_db"]) if r["ratio_db"] else 999 for r in vrows], np.int16),
             songs=np.array(songs, np.uint8))

    # Song-alone items of the two non-held-out songs, made exactly as ml/mix.py makes them.
    mix.DATA = data
    val_song_alone = {r["fg_path"]: r for r in mrows if r["kind"] == "song_alone"}
    loso, controls, counts = {}, 0, {}
    for song in sl.SONGS:
        wins = []
        for take in (1, 2):
            r = next(x for x in rows if x["path"] == f"clean/own-music/{song}_take{take}.wav")
            segs = mix.song_segments(r)
            counts[f"{song}_take{take}"] = len(segs)
            for g in segs:
                pcm, _ = mix.finish(g["_audio"])
                if r["split"] == "val":  # positive control: must equal the stored val mix byte for byte
                    ref, sr = sf.read(data / val_song_alone[g["path"]]["path"], dtype="int16")
                    assert np.array_equal(ref, pcm), g["path"]
                    controls += 1
                w = fe.windows(fe.log_mel(fe.pcm16_to_float(pcm)))[:4]
                assert len(w) == 4
                wins.append(w)
        loso[song] = np.stack(wins).astype(np.float32)
    assert controls == len(val_song_alone), (controls, len(val_song_alone))
    np.savez(PACK / "loso.npz", **loso)

    meta = {"train_paths": [r["path"] for r in trows], "train_clips": len(trows), "val_items": int(len(vy)),
            "val_windows": int(len(vy) * 4), "loso_items": {s: int(len(v)) for s, v in loso.items()},
            "song_segments": counts, "val_song_alone_byte_equal": controls}
    (PACK / "pack.json").write_text(json.dumps(meta, indent=1))
    meta["sha256"] = {n: hashlib.sha256((PACK / n).read_bytes()).hexdigest() for n in PACK_FILES}
    print(json.dumps({k: v for k, v in meta.items() if k != "train_paths"}, indent=1))
    return 0


def compute_ref() -> int:
    import numpy as np
    import torch

    sl, tr = _lib()
    import int8_ref as q8
    from model import from_state
    from stats import roc_auc

    import frontend as fe

    pack = sl.Pack(PACK)
    p = q8.load_qparams(RUN2 / "qparams.npz")
    qm = json.loads((RUN2 / "qparams.json").read_text())
    T_shipped = int(qm["threshold"]["T"])
    im = sl.int8_margins(pack.val_lm.reshape(-1, fe.WIN_FRAMES, fe.N_MELS), p, torch.device("cpu"))
    T, fa, rec = sl.val_threshold(pack, im, None)
    ref = sl.full_measures(pack, im, T_shipped)
    # Positive controls: the pack's val set and this int8 path reproduce run 2's own val numbers.
    ck = torch.load(RUN2 / "best.pt", map_location="cpu", weights_only=True)
    net = from_state(ck["state"])
    with torch.no_grad():
        vl = net(torch.from_numpy((pack.val_lm.reshape(-1, 1, 32, 64) - ck["mu"]) / ck["sigma"]).float()).numpy()
    m = vl[:, 1] - vl[:, 0]
    real_w, lab_w = np.repeat(pack.val_real, 4), np.repeat(pack.val_label, 4)
    float_auc = roc_auc(m[real_w & (lab_w == 1)], m[real_w & (lab_w == 0)])
    ctrl = {"T_rederived": T, "T_shipped": T_shipped, "val_window_fa": fa, "val_window_fa_shipped": qm["threshold"]["val_real_window_fa"],
            "val_window_recall": rec, "val_window_recall_shipped": qm["threshold"]["val_real_window_recall"],
            "float_auc": float_auc, "float_auc_run2_log": json.loads((RUN2 / "config.json").read_text())["best_val_score"]}
    ok = (T == T_shipped and abs(fa - ctrl["val_window_fa_shipped"]) < 1e-12
          and abs(rec - ctrl["val_window_recall_shipped"]) < 1e-12 and abs(float_auc - ctrl["float_auc_run2_log"]) < 2e-3)
    out = {"AUC": ref["AUC"], "R12": ref["R12"], "measures": ref, "controls": ctrl, "controls_ok": ok, "run": str(RUN2)}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "ref.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
    return 0 if ok else 1


def smoke() -> int:
    import torch

    sl, tr = _lib()
    pack = sl.Pack(PACK)
    tr.load_pcm = pack.load_pcm
    cfg = {**trials()[15], "epochs": 1, "steps_per_epoch": 3, "trial": -1}  # widest config, every knob on
    out = sl.run_trial(pack, cfg, SEED, torch.device("cpu"))
    out.pop("full_ckpt")
    print(json.dumps({k: out[k] for k in ("FA_loso", "AUC", "R12", "params", "fn_seconds")}, indent=1))
    print(json.dumps({k: {kk: vv for kk, vv in out[k].items() if kk != "curve"} for k in ("full", "loso_windows-down", "loso_alarm-drop")}, indent=1))
    return 0


def table() -> int:
    sl, _ = _lib()
    ref = json.loads((OUT / "ref.json").read_text())
    assert ref["controls_ok"], "reference controls failed"
    res = load_results()
    ts = trials()
    sweep = [r for t, r in res.items() if t.startswith("t") and t.endswith(f"_s{SEED}")]
    lines = [f"Reference (shipped run 2, val, T = {ref['measures']['T']}): AUC_ref {ref['AUC']:.4f}, R12_ref {ref['R12']:.4f}.", "",
             "| trial | params | FA_wd | FA_ad | FA_loso | val AUC | R12 | T | S | eligible | setting |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(sweep, key=lambda r: r["trial"]):
        wd, ad = r["loso_windows-down"], r["loso_alarm-drop"]
        diff = {k: v for k, v in ts[r["trial"]].items() if BASE.get(k) != v}
        lines.append(f"| {r['trial']} | {r['params']} | {wd['song_fa_k']}/{wd['song_fa_n']} | {ad['song_fa_k']}/{ad['song_fa_n']} | "
                     f"{r['FA_loso']:.4f} | {r['AUC']:.4f} | {r['R12']:.4f} | {r['full']['T']} | {sl.score(r, ref):.4f} | "
                     f"{'yes' if sl.eligible(r, ref) else 'no'} | {json.dumps(diff) if diff else 'B0 (run 2 recipe)'} |")
    w = sl.pick_winner(sweep, ref)
    lines += ["", f"Trials finished: {len(sweep)} of {len(ts)}. Winner: {'none eligible' if w is None else w['trial']}."]
    if w is not None:
        lines.append(f"Next step if the winner is not B0: modal run ml/sweep_modal.py --phase confirm --winner {w['trial']}")
        conf = {}
        for trial in (w["trial"], 0):
            got = [res.get(tag_of(trial, s)) for s in (SEED, *CONFIRM_SEEDS)]
            if all(got):
                conf[trial] = {k: sum(g[k] for g in got) / 3 for k in ("FA_loso", "AUC", "R12")}
        if len(conf) == 2 and w["trial"] != 0:
            a, b = conf[w["trial"]], conf[0]
            c1 = a["FA_loso"] <= 0.75 * b["FA_loso"] and a["FA_loso"] <= b["FA_loso"] - 0.05
            c2 = a["AUC"] >= ref["AUC"] - 0.005 and a["R12"] >= ref["R12"] - 0.02
            lines += ["", "Confirmation (means over seeds 7, 8, 9):",
                      f"- winner {w['trial']}: FA_loso {a['FA_loso']:.4f}, AUC {a['AUC']:.4f}, R12 {a['R12']:.4f}",
                      f"- B0: FA_loso {b['FA_loso']:.4f}, AUC {b['AUC']:.4f}, R12 {b['R12']:.4f}",
                      f"- condition 1 (FA_loso <= 0.75 x B0 and <= B0 - 0.05): {'pass' if c1 else 'FAIL'}",
                      f"- condition 2 (AUC >= AUC_ref - 0.005 and R12 >= R12_ref - 0.02): {'pass' if c2 else 'FAIL'}",
                      f"- ship: {'YES' if c1 and c2 else 'NO, run 2 stays'}"]
            for trial in (w["trial"], 0):
                for s in (SEED, *CONFIRM_SEEDS):
                    g = res[tag_of(trial, s)]
                    lines.append(f"  - trial {trial} seed {s}: FA_wd {g['loso_windows-down']['song_fa_k']}/{g['loso_windows-down']['song_fa_n']}, "
                                 f"FA_ad {g['loso_alarm-drop']['song_fa_k']}/{g['loso_alarm-drop']['song_fa_n']}, FA_loso {g['FA_loso']:.4f}, "
                                 f"AUC {g['AUC']:.4f}, R12 {g['R12']:.4f}, T {g['full']['T']}")
    spent = spent_estimate()
    lines += ["", f"Estimated Modal cost of every call so far (smoke included): ${spent:.3f}."]
    text = "\n".join(lines) + "\n"
    (OUT / "table.md").write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=("pack", "ref", "smoke", "table", "trials"))
    a = ap.parse_args()
    if a.step == "trials":
        for i, c in enumerate(trials()):
            print(i, params_of(c["channels"]), json.dumps(c))
        sys.exit(0)
    sys.exit({"pack": build_pack, "ref": compute_ref, "smoke": smoke, "table": table}[a.step]())
