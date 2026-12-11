#!/usr/bin/env python3
"""Post-training int8 quantisation of the trained SirenNet (no retraining).

- Weights: symmetric per tensor, s_w = max|w| / 127, q = round_half_away(w / s_w).
- Activations: symmetric per tensor. Scales come from CALIBRATION windows made
  from TRAIN clips only (same mixing as training, fixed seed): s = P / 127 where
  P is the 99.99th percentile of |value| for the input and of the post-ReLU
  output of each conv layer, and of |logit| for the head.
- Bias: q_b = round_half_away(b / (s_in * s_w)), int32. For the head the average
  pool's 1/32 is folded in: q_b = round_half_away(b * 32 / (s_a3 * s_w)).
- Requantisation multiplier M = s_in * s_w / s_out (head: s_a3 * s_w / (32 * s_logit)),
  stored as (mult, shift) with mult in [2^30, 2^31): see int8_ref.choose_mult_shift.
- Input: IN_MU = mu (float32), IN_K = float32(1 / (sigma * s_in)).
The val set reports float vs int8 agreement here; held-out is scored in eval.py.

Usage: python3 -I ml/quantize.py [--run ml/runs/main]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ML = Path(__file__).resolve().parent
sys.path.insert(0, str(ML))

import numpy as np  # noqa: E402
import torch  # noqa: E402

import frontend as fe  # noqa: E402
import int8_ref as q8  # noqa: E402
from model import SirenNet, TorchFrontEnd, from_state  # noqa: E402
from train import DATA, Sampler, val_set  # noqa: E402

CAL_SEED = 99
CAL_BATCHES = 40
# Calibration percentile for activation scales. Chosen on VAL decision agreement
# (2026-12-10 sweep, run main: 99.0 -> 8997, 99.9 -> 9058, 99.99 -> 9026,
# 99.999 -> 9044, 100.0 -> 9065 of 9320 windows). 100 = max over calibration.
PCT = 100.0
# Operating threshold (fixed 2026-12-10 before candidates A and B finished training):
# siren when int8 (logit[1] - logit[0]) > T, T = smallest integer >= 0 whose window
# false-alarm rate on VAL not-siren items with no synthetic audio is <= FA_TARGET.
FA_TARGET = 0.05


def choose_threshold(margin: np.ndarray, label: np.ndarray, real: np.ndarray) -> tuple[int, float, float]:
    """(T, val window FA at T, val window recall at T) over real val windows."""
    neg, pos = margin[real & (label == 0)], margin[real & (label == 1)]
    for t in range(0, 255):
        fa = float(np.mean(neg > t))
        if fa <= FA_TARGET:
            return t, fa, float(np.mean(pos > t))
    raise SystemExit("no threshold meets the false-alarm target")


def load_float(run: Path) -> tuple[SirenNet, float, float]:
    ck = torch.load(run / "best.pt", map_location="cpu", weights_only=True)
    return from_state(ck["state"]), float(ck["mu"]), float(ck["sigma"])


def calibration_logmel(n_batches: int = CAL_BATCHES, rows: list[dict] | None = None) -> np.ndarray:
    """Calibration log-mel from train clips. rows defaults to splits.csv (a sweep passes
    rows without a left-out song)."""
    if rows is None:
        rows = list(csv.DictReader(open(DATA / "splits.csv")))
    s = Sampler(rows, CAL_SEED)
    fe_t = TorchFrontEnd()
    with torch.no_grad():
        return torch.cat([fe_t(torch.from_numpy(s.batch(256)[0])) for _ in range(n_batches)]).numpy()


def quantize(net: SirenNet, mu: float, sigma: float, cal_lm: np.ndarray) -> tuple[dict, dict]:
    xn = (cal_lm - mu) / sigma
    with torch.no_grad():
        xt = torch.from_numpy(xn).float().unsqueeze(1)
        acts = net.features(xt)
        logits = net(xt).numpy()
    s_in = float(np.percentile(np.abs(xn), PCT)) / 127.0
    s_act = [float(np.percentile(a.numpy(), PCT)) / 127.0 for a in acts]
    s_logit = float(np.percentile(np.abs(logits), PCT)) / 127.0

    p: dict = {"in_mu": np.float32(mu), "in_k": np.float32(1.0 / (sigma * s_in))}
    meta = {"s_in": s_in, "s_act": s_act, "s_logit": s_logit, "pct": PCT, "cal_windows": int(len(cal_lm)),
            "mu": mu, "sigma": sigma}
    s_prev = s_in
    for i, conv in enumerate((net.conv1, net.conv2, net.conv3), start=1):
        w = conv.weight.detach().numpy().astype(np.float64)
        b = conv.bias.detach().numpy().astype(np.float64)
        s_w = float(np.abs(w).max()) / 127.0
        p[f"conv{i}_w"] = np.clip(q8.round_half_away((w / s_w).astype(np.float32)), -127, 127).astype(np.int8)
        p[f"conv{i}_b"] = q8.round_half_away((b / (s_prev * s_w)).astype(np.float64)).astype(np.int32)
        p[f"conv{i}_mult"], p[f"conv{i}_shift"] = q8.choose_mult_shift(s_prev * s_w / s_act[i - 1])
        meta[f"conv{i}_s_w"] = s_w
        s_prev = s_act[i - 1]
    w = net.fc.weight.detach().numpy().astype(np.float64)
    b = net.fc.bias.detach().numpy().astype(np.float64)
    s_w = float(np.abs(w).max()) / 127.0
    gap_n = 4 * 8
    p["fc_w"] = np.clip(q8.round_half_away((w / s_w).astype(np.float32)), -127, 127).astype(np.int8)
    p["fc_b"] = q8.round_half_away(b * gap_n / (s_prev * s_w)).astype(np.int32)
    p["fc_mult"], p["fc_shift"] = q8.choose_mult_shift(s_prev * s_w / (gap_n * s_logit))
    meta["fc_s_w"] = s_w
    meta["gap_n"] = gap_n
    return p, meta


def agreement(net, mu, sigma, p, lm_windows: np.ndarray) -> dict:
    with torch.no_grad():
        fl = net(torch.from_numpy((lm_windows - mu) / sigma).float().unsqueeze(1)).numpy()
    qi = q8.quantize_input(lm_windows, p["in_mu"], p["in_k"])
    il = q8.forward_batch(qi, p)
    fdec, idec = fl[:, 1] > fl[:, 0], il[:, 1] > il[:, 0]
    return {"windows": int(len(fl)), "decision_agree": int(np.sum(fdec == idec)),
            "float_logits": fl, "int8_logits": il}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=str(ML / "runs" / "main"))
    args = ap.parse_args()
    run = Path(args.run)
    net, mu, sigma = load_float(run)
    p, meta = quantize(net, mu, sigma, calibration_logmel())
    np.savez(run / "qparams.npz", **{k: np.asarray(v) for k, v in p.items()})
    vx, vy, vrows = val_set(list(csv.DictReader(open(DATA / "mixes" / "manifest.csv"))))
    ag = agreement(net, mu, sigma, p, vx.reshape(-1, fe.WIN_FRAMES, fe.N_MELS))
    meta["val_windows"] = ag["windows"]
    meta["val_decision_agree"] = ag["decision_agree"]
    vyw = np.repeat(vy, 4)
    meta["val_window_acc_float"] = float(np.mean((ag["float_logits"][:, 1] > ag["float_logits"][:, 0]) == vyw))
    meta["val_window_acc_int8"] = float(np.mean((ag["int8_logits"][:, 1] > ag["int8_logits"][:, 0]) == vyw))
    im = ag["int8_logits"][:, 1].astype(int) - ag["int8_logits"][:, 0].astype(int)
    real = np.repeat(np.array([r["synthetic"] == "0" for r in vrows]), 4)
    t, fa, rec = choose_threshold(im, vyw, real)
    meta["threshold"] = {"T": t, "fa_target": FA_TARGET, "val_real_window_fa": fa, "val_real_window_recall": rec,
                         "val_real_window_fa_at_0": float(np.mean(im[real & (vyw == 0)] > 0)),
                         "val_real_window_recall_at_0": float(np.mean(im[real & (vyw == 1)] > 0))}
    meta["int"] = {k: int(v) for k, v in p.items() if k.endswith(("_mult", "_shift"))}
    meta["in_mu_f32_hex"] = float(p["in_mu"]).hex()
    meta["in_k_f32_hex"] = float(p["in_k"]).hex()
    (run / "qparams.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps({k: v for k, v in meta.items() if k != "s_act"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
