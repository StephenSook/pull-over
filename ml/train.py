#!/usr/bin/env python3
"""Train the float SirenNet on train clips only (val picks the epoch).

Training examples are 1.056 s windows mixed on the fly from TRAIN clips:
- siren (p = 0.5): a siren clip (original or augmented twin) plus, with p = 0.85,
  a background at a ratio drawn uniformly from [--min-ratio-db, +15] dB (default -21);
- not siren: a foreground of traffic (p = 0.4), one of our songs (p = 0.45) or
  SYNTHETIC music (p = 0.15), plus, with p = 0.6, a background;
- a background is traffic (p = 0.35), one of our songs (p = 0.45) or SYNTHETIC
  music (p = 0.2). A song is picked by take (uniform), then a random offset, so
  alarm-drop's siren synth is a not-siren example when it plays alone.
Every window then gets a random level of -46 to -10 dBFS RMS, clipped to [-1, 1).
Held-out clips are never read here.

The saved checkpoint is the epoch with the best val score: --select auc (default)
uses window ROC AUC on val items with no synthetic audio (threshold-free, not
tilted by the val class mix); --select acc uses pooled val window accuracy (the
rule of the first run, ml/runs/main).

Usage: python3 -I ml/train.py [--epochs 60] [--out ml/runs/x] [--min-ratio-db -21] [--select auc]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

ML = Path(__file__).resolve().parent
sys.path.insert(0, str(ML))

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
import torch  # noqa: E402
from torch import nn  # noqa: E402

import frontend as fe  # noqa: E402
from model import SirenNet, TorchFrontEnd, n_params  # noqa: E402
from stats import roc_auc  # noqa: E402

DATA = ML / "data"
SEED = 7
BATCH = 256
STEPS_PER_EPOCH = 200
W = fe.WIN_SAMPLES


def load_pcm(rel: str) -> np.ndarray:
    x, sr = sf.read(DATA / rel, dtype="int16")
    assert sr == fe.SAMPLE_RATE and x.ndim == 1
    return x.astype(np.float32) / 32768.0


class Sampler:
    def __init__(self, rows: list[dict], seed: int, min_db: float = -21.0) -> None:
        self.min_db = min_db
        tr = [r for r in rows if r["split"] == "train"]
        self.siren = [load_pcm(r["path"]) for r in tr if r["label"] == "siren"]
        self.traffic = [load_pcm(r["path"]) for r in tr if r["class"] == "traffic"]
        self.music = [load_pcm(r["path"]) for r in tr if r["class"] == "synth_music"]
        self.songs = [load_pcm(r["path"]) for r in tr if r["class"] == "song"]
        self.rng = np.random.default_rng(seed)
        assert self.siren and self.traffic and self.music and self.songs

    def seg(self, pool: list[np.ndarray]) -> np.ndarray:
        x = pool[self.rng.integers(len(pool))]
        o = self.rng.integers(0, len(x) - W + 1)
        return x[o : o + W]

    def add(self, fg: np.ndarray, bg: np.ndarray) -> np.ndarray:
        r_db = self.rng.uniform(self.min_db, 15.0)
        rf = np.sqrt(np.mean(fg * fg)) + 1e-9
        rb = np.sqrt(np.mean(bg * bg)) + 1e-9
        return fg + bg * (rf / (rb * 10 ** (r_db / 20)))

    def pick(self, p_traffic: float, p_song: float) -> np.ndarray:
        u = self.rng.random()
        pool = self.traffic if u < p_traffic else self.songs if u < p_traffic + p_song else self.music
        return self.seg(pool)

    def example(self) -> tuple[np.ndarray, int]:
        rng = self.rng
        if rng.random() < 0.5:
            y, x = 1, self.seg(self.siren)
            if rng.random() < 0.85:
                x = self.add(x, self.pick(0.35, 0.45))
        else:
            y = 0
            x = self.pick(0.4, 0.45)
            if rng.random() < 0.6:
                x = self.add(x, self.pick(0.35, 0.45))
        level = 10 ** (rng.uniform(-46.0, -10.0) / 20)
        x = x * (level / (np.sqrt(np.mean(x * x)) + 1e-9))
        if rng.random() < 0.5:
            x = -x
        return np.clip(x, -1.0, 32767 / 32768).astype(np.float32), y

    def batch(self, n: int) -> tuple[np.ndarray, np.ndarray]:
        xs, ys = zip(*(self.example() for _ in range(n)))
        return np.stack(xs), np.array(ys, dtype=np.int64)


def val_set(rows_mix: list[dict]) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    """Val mixes through the numpy reference front end: (items, 4, 32, 64)."""
    feats, labels, keep = [], [], []
    for r in rows_mix:
        if r["split"] != "val":
            continue
        w = fe.windows(fe.log_mel(load_pcm(r["path"])))[:4]
        assert len(w) == 4, r["path"]
        feats.append(w)
        labels.append(1 if r["label"] == "siren" else 0)
        keep.append(r)
    return np.stack(feats), np.array(labels), keep


def check_splits(rows: list[dict], mix_rows: list[dict]) -> None:
    """Compare manifest identities without opening held-out audio."""
    paths, hashes = {}, {}
    for row in rows + mix_rows:
        split = row["split"]
        if split not in ("train", "val", "heldout"):
            continue
        path, digest = row["path"], row["sha256"]
        if paths.setdefault(path, split) != split or hashes.setdefault(digest, split) != split:
            raise ValueError(f"{path}: audio appears in multiple splits")
    for mix in mix_rows:
        for source in (mix["fg_path"], mix["bg_path"]):
            if source and paths.get(source.partition("#seg")[0]) != mix["split"]:
                raise ValueError(f"{mix['path']}: {source} is outside the {mix['split']} split")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--out", default=str(ML / "runs" / "main"))
    ap.add_argument("--lr", type=float, default=3e-3)
    ap.add_argument("--min-ratio-db", type=float, default=-21.0)
    ap.add_argument("--select", choices=("auc", "acc"), default="auc")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    torch.manual_seed(SEED)
    np.random.seed(SEED)
    dev = torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    rows = list(csv.DictReader(open(DATA / "splits.csv")))
    mix_rows = list(csv.DictReader(open(DATA / "mixes" / "manifest.csv")))
    check_splits(rows, mix_rows)

    sampler = Sampler(rows, SEED, args.min_ratio_db)
    fe_t = TorchFrontEnd().to(dev)

    # Normalisation constants from 40 training batches (fixed seed, separate sampler).
    stat_s = Sampler(rows, SEED + 1, args.min_ratio_db)
    with torch.no_grad():
        lm = torch.cat([fe_t(torch.from_numpy(stat_s.batch(BATCH)[0]).to(dev)).cpu() for _ in range(40)])
    mu, sigma = float(lm.mean()), float(lm.std())

    vx, vy, vrows = val_set(mix_rows)
    vx_t = torch.from_numpy((vx.reshape(-1, 1, fe.WIN_FRAMES, fe.N_MELS) - mu) / sigma).float().to(dev)
    vy_w = np.repeat(vy, 4)
    real_w = np.repeat(np.array([r["synthetic"] == "0" for r in vrows]), 4)

    net = SirenNet().to(dev)
    opt = torch.optim.AdamW(net.parameters(), lr=args.lr, weight_decay=1e-4)
    total = args.epochs * STEPS_PER_EPOCH
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=args.lr, total_steps=total, pct_start=0.1)
    lossf = nn.CrossEntropyLoss()
    log, best = [], (-1.0, -1)
    cfg = {"seed": SEED, "batch": BATCH, "steps_per_epoch": STEPS_PER_EPOCH, "epochs": args.epochs,
           "lr": args.lr, "mu": mu, "sigma": sigma, "params": n_params(net), "device": str(dev),
           "torch": torch.__version__, "numpy": np.__version__,
           "min_ratio_db": args.min_ratio_db, "select": args.select}
    print(json.dumps(cfg))
    for ep in range(args.epochs):
        t0, net_loss = time.time(), 0.0
        net.train()
        for _ in range(STEPS_PER_EPOCH):
            xb, yb = sampler.batch(BATCH)
            with torch.no_grad():
                f = (fe_t(torch.from_numpy(xb).to(dev)) - mu) / sigma
            logits = net(f.unsqueeze(1))
            loss = lossf(logits, torch.from_numpy(yb).to(dev))
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
            net_loss += loss.item()
        net.eval()
        with torch.no_grad():
            vl = torch.cat([net(vx_t[i : i + 2048]) for i in range(0, len(vx_t), 2048)]).cpu().numpy()
        vpred_w = (vl[:, 1] > vl[:, 0]).astype(int)
        vacc_w = float(np.mean(vpred_w == vy_w))
        vpred_i = vpred_w.reshape(-1, 4).max(axis=1)
        vacc_i = float(np.mean(vpred_i == vy))
        margin = vl[:, 1] - vl[:, 0]
        vauc = roc_auc(margin[real_w & (vy_w == 1)], margin[real_w & (vy_w == 0)])
        rec = {"epoch": ep + 1, "loss": net_loss / STEPS_PER_EPOCH, "val_window_acc": vacc_w,
               "val_item_acc_any": vacc_i, "val_window_auc_real": vauc, "s": round(time.time() - t0, 1)}
        log.append(rec)
        print(json.dumps(rec), flush=True)
        score = vauc if args.select == "auc" else vacc_w
        if score > best[0]:
            best = (score, ep + 1)
            torch.save({"state": net.state_dict(), "mu": mu, "sigma": sigma, "epoch": ep + 1}, out / "best.pt")
    cfg["best_epoch"], cfg["best_val_score"] = best[1], best[0]
    (out / "config.json").write_text(json.dumps(cfg, indent=1))
    (out / "log.json").write_text(json.dumps(log, indent=1))
    print("best", best)
    return 0


if __name__ == "__main__":
    sys.exit(main())
