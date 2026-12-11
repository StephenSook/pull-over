"""Training and scoring for the Amendment 2 sweep (ml/DATA-CARD.md). Train and val only.

Nothing here opens a held-out file. The sweep reads a data pack written by
`ml/sweep_modal.py pack`, which drops held-out rows before any audio is opened.

Training is run 2's recipe (ml/train.py) moved onto the GPU, with extra knobs:
- mixing is the same: siren (p_siren) with a background at p = 0.85; not siren is
  a foreground of traffic / one of our songs / SYNTHETIC music, with a background at
  p = neg_bg_p; backgrounds are traffic 0.35, song 0.45, SYNTHETIC music 0.2; the
  ratio is uniform in [floor, +15] dB, floor = min_db for traffic and music_min_db
  for music; then a random level, a random polarity and the clip to [-1, 1).
- pitch: the power spectrum is resampled along frequency by 2^(c/1200), c uniform
  in [-pitch_cents, +pitch_cents]; stretch: the mel frames are resampled along time
  at a rate uniform in [1 - stretch, 1 + stretch] (from 8 extra frames of audio);
- SpecAugment-style masks on the normalised log-mel (set to 0, the mean);
- dropout on the pooled vector, weight decay, label smoothing, epochs, lr, widths.
With every knob at run 2's value the batches have run 2's distribution (not its
random stream).

Scoring is the int8 model as ml/quantize.py makes it (same calibration, same
threshold rule). The int8 network runs batched in float64 (integer values only, so
exact) and is checked against ml/int8_ref.forward on sampled windows every time.
"""
from __future__ import annotations

import csv
import io
import json
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

import frontend as fe
import int8_ref as q8
import quantize as qz
import train as tr
from model import SirenNet, n_params
from stats import roc_auc

SONGS = ("windows-down", "alarm-drop")
SONG_BIT = {"windows-down": 1, "alarm-drop": 2}
R12_KINDS = ("siren+traffic", "siren+song", "siren+siren_song")
KINDS = ["siren_alone", "siren+traffic", "siren+song", "siren+siren_song", "siren+synth_music",
         "traffic_alone", "song_alone", "traffic+song", "traffic+synth_music", "synth_music_alone"]
W = fe.WIN_SAMPLES
EXTRA = 8 * fe.HOP  # 8 more frames of audio when time stretch is on
MAX_PARAMS = 20_000
STEPS_PER_EPOCH = tr.STEPS_PER_EPOCH
BATCH = tr.BATCH

NEG = {  # p_siren, not-siren foreground traffic / song (rest SYNTHETIC music), not-siren background p
    "base": (0.5, 0.40, 0.45, 0.60),
    "more": (0.5, 0.30, 0.60, 0.45),
    "most": (0.4, 0.25, 0.65, 0.35),
}
SPEC = {  # time masks, max width (frames), band masks, max width (bands)
    "none": (0, 0, 0, 0),
    "light": (1, 4, 1, 6),
    "heavy": (2, 6, 2, 10),
}


def song_of(path: str) -> str | None:
    for s in SONGS:
        if path.startswith(f"clean/own-music/{s}_take"):
            return s
    return None


# ---------------------------------------------------------------- data pack
class Pack:
    """Loaded data pack: train clips (by path), train rows, val windows, LOSO song windows."""

    def __init__(self, root: Path) -> None:
        meta = json.loads((root / "pack.json").read_text())
        z = np.load(root / "train_audio.npz")
        audio, starts, lens = z["audio"], z["starts"], z["lens"]
        self.clips = {p: audio[s : s + n] for p, s, n in zip(meta["train_paths"], starts.tolist(), lens.tolist())}
        self.rows = list(csv.DictReader(open(root / "splits_train.csv")))
        assert all(r["split"] == "train" for r in self.rows)
        v = np.load(root / "val.npz")
        self.val_lm = v["lm"]  # (items, 4, 32, 64) float32, raw log-mel
        self.val_label = v["label"].astype(np.int64)
        self.val_real = v["real"].astype(bool)
        self.val_kind = v["kind"].astype(np.int64)
        self.val_ratio = v["ratio"].astype(np.int64)  # 999 = no background
        self.val_songs = v["songs"].astype(np.int64)  # bit flags, SONG_BIT
        lz = np.load(root / "loso.npz")
        self.loso = {s: lz[s] for s in SONGS}

    def load_pcm(self, rel: str) -> np.ndarray:
        """Drop-in for train.load_pcm (float32 in [-1, 1))."""
        return self.clips[rel].astype(np.float32) / 32768.0

    def rows_without(self, song: str | None) -> list[dict]:
        return [r for r in self.rows if song is None or song_of(r["path"]) != song]


# ---------------------------------------------------------------- GPU sampler
class Pool:
    def __init__(self, clips: list[np.ndarray], dev: torch.device) -> None:
        assert clips
        lens = [len(c) for c in clips]
        self.flat = torch.from_numpy(np.concatenate(clips).astype(np.float32)).to(dev)
        self.starts = torch.tensor(np.cumsum([0] + lens[:-1]), dtype=torch.long, device=dev)
        self.lens = torch.tensor(lens, dtype=torch.long, device=dev)
        self.n = len(clips)

    def seg(self, n: int, L: int, g: torch.Generator) -> torch.Tensor:
        dev = self.flat.device
        i = torch.randint(0, self.n, (n,), generator=g, device=dev)
        room = (self.lens[i] - L + 1).clamp(min=1)
        off = (torch.rand(n, generator=g, device=dev) * room).long().clamp(max=room - 1)
        idx = (self.starts[i] + off)[:, None] + torch.arange(L, device=dev)[None, :]
        return self.flat[idx]


class GpuSampler:
    def __init__(self, pack: Pack, rows: list[dict], cfg: dict, seed: int, dev: torch.device) -> None:
        tr_rows = [r for r in rows if r["split"] == "train"]
        pick = lambda f: [pack.load_pcm(r["path"]) for r in tr_rows if f(r)]  # noqa: E731
        self.siren = Pool(pick(lambda r: r["label"] == "siren"), dev)
        self.traffic = Pool(pick(lambda r: r["class"] == "traffic"), dev)
        self.music = Pool(pick(lambda r: r["class"] == "synth_music"), dev)
        self.song = Pool(pick(lambda r: r["class"] == "song"), dev)
        self.cfg, self.dev = cfg, dev
        self.L = W + (EXTRA if cfg["stretch"] > 0 else 0)
        self.g = torch.Generator(device=dev)
        self.g.manual_seed(seed)

    def u(self, n: int) -> torch.Tensor:
        return torch.rand(n, generator=self.g, device=self.dev)

    def batch(self, n: int) -> tuple[torch.Tensor, torch.Tensor]:
        c, L, g = self.cfg, self.L, self.g
        p_siren, nt, ng, neg_bg = NEG[c["neg"]]
        y = self.u(n) < p_siren
        uf = self.u(n)[:, None]
        neg_fg = torch.where(uf < nt, self.traffic.seg(n, L, g),
                             torch.where(uf < nt + ng, self.song.seg(n, L, g), self.music.seg(n, L, g)))
        fg = torch.where(y[:, None], self.siren.seg(n, L, g), neg_fg)
        has_bg = self.u(n) < torch.where(y, torch.full_like(uf[:, 0], 0.85), torch.full_like(uf[:, 0], neg_bg))
        ub = self.u(n)
        is_t, is_g = ub < 0.35, (ub >= 0.35) & (ub < 0.80)
        bg = torch.where(is_t[:, None], self.traffic.seg(n, L, g),
                         torch.where(is_g[:, None], self.song.seg(n, L, g), self.music.seg(n, L, g)))
        lo = torch.where(is_t, torch.full_like(ub, float(c["min_db"])), torch.full_like(ub, float(c["music_min_db"])))
        r_db = lo + self.u(n) * (15.0 - lo)
        rf = fg.square().mean(1).sqrt() + 1e-9
        rb = bg.square().mean(1).sqrt() + 1e-9
        x = fg + (has_bg.float() * rf / (rb * 10 ** (r_db / 20)))[:, None] * bg
        lv_lo, lv_hi = c["level"]
        level = 10 ** ((lv_lo + self.u(n) * (lv_hi - lv_lo)) / 20)
        x = x * (level / (x.square().mean(1).sqrt() + 1e-9))[:, None]
        x = torch.where((self.u(n) < 0.5)[:, None], -x, x)
        return x.clamp(-1.0, 32767 / 32768), y.long()


class AugFrontEnd(nn.Module):
    """TorchFrontEnd (model.py) plus pitch and stretch for training. Off = identical steps."""

    def __init__(self) -> None:
        super().__init__()
        self.register_buffer("window", torch.from_numpy(fe.hann_periodic()))
        self.register_buffer("fb_t", torch.from_numpy(np.ascontiguousarray(fe.mel_filterbank().T)))

    def forward(self, x: torch.Tensor, cfg: dict, g: torch.Generator | None) -> torch.Tensor:
        fr = x.unfold(1, fe.N_FFT, fe.HOP) * self.window
        spec = torch.fft.rfft(fr, n=fe.N_FFT, dim=-1)
        power = spec.real.square() + spec.imag.square()  # (B, frames, 513)
        B, nf, nb = power.shape
        if g is not None and cfg["pitch_cents"] > 0:
            cents = (torch.rand(B, generator=g, device=x.device) * 2 - 1) * cfg["pitch_cents"]
            fac = 2 ** (cents / 1200)
            src = torch.arange(nb, device=x.device, dtype=power.dtype)[None, :] / fac[:, None]  # (B, 513)
            i0 = src.floor().long().clamp(0, nb - 1)
            i1 = (i0 + 1).clamp(max=nb - 1)
            w = (src - i0.to(src.dtype)).clamp(0, 1)
            valid = (src <= nb - 1).to(power.dtype)
            gi0 = i0[:, None, :].expand(B, nf, nb)
            gi1 = i1[:, None, :].expand(B, nf, nb)
            power = (power.gather(2, gi0) * (1 - w)[:, None, :] + power.gather(2, gi1) * w[:, None, :]) * valid[:, None, :]
        mel = power @ self.fb_t  # (B, frames, 64)
        if nf > fe.WIN_FRAMES:
            if g is not None and cfg["stretch"] > 0:
                r = 1 + (torch.rand(B, generator=g, device=x.device) * 2 - 1) * cfg["stretch"]
            else:
                r = torch.ones(B, device=x.device)
            span = (nf - 1) - (fe.WIN_FRAMES - 1) * r
            o = torch.rand(B, generator=g, device=x.device) * span if g is not None else torch.zeros(B, device=x.device)
            pos = o[:, None] + torch.arange(fe.WIN_FRAMES, device=x.device)[None, :] * r[:, None]
            i0 = pos.floor().long().clamp(0, nf - 1)
            i1 = (i0 + 1).clamp(max=nf - 1)
            w = (pos - i0.to(pos.dtype)).clamp(0, 1)[:, :, None]
            take = lambda i: mel.gather(1, i[:, :, None].expand(B, fe.WIN_FRAMES, mel.shape[2]))  # noqa: E731
            mel = take(i0) * (1 - w) + take(i1) * w
        return torch.log(mel + fe.LOG_EPS)


def spec_mask(f: torch.Tensor, cfg: dict, g: torch.Generator) -> torch.Tensor:
    n_t, t_w, n_f, f_w = SPEC[cfg["spec"]]
    B, T, M = f.shape
    keep = torch.ones_like(f)
    for _ in range(n_t):
        w = (torch.rand(B, generator=g, device=f.device) * (t_w + 1)).long()
        s = (torch.rand(B, generator=g, device=f.device) * (T - w + 1).float()).long()
        t = torch.arange(T, device=f.device)[None, :]
        keep = keep * (~((t >= s[:, None]) & (t < (s + w)[:, None])))[:, :, None].float()
    for _ in range(n_f):
        w = (torch.rand(B, generator=g, device=f.device) * (f_w + 1)).long()
        s = (torch.rand(B, generator=g, device=f.device) * (M - w + 1).float()).long()
        m = torch.arange(M, device=f.device)[None, :]
        keep = keep * (~((m >= s[:, None]) & (m < (s + w)[:, None])))[:, None, :].float()
    return f * keep


# ---------------------------------------------------------------- training
def train_one(pack: Pack, cfg: dict, leave_out: str | None, seed: int, dev: torch.device, log=print) -> dict:
    """One training (full if leave_out is None). Returns the best-epoch float model and its stats."""
    torch.manual_seed(seed)
    np.random.seed(seed)
    rows = pack.rows_without(leave_out)
    samp = GpuSampler(pack, rows, cfg, seed, dev)
    stat = GpuSampler(pack, rows, cfg, seed + 1, dev)
    fe_t = AugFrontEnd().to(dev)
    with torch.no_grad():
        lm = torch.cat([fe_t(stat.batch(BATCH)[0], cfg, stat.g) for _ in range(40)])
    mu, sigma = float(lm.mean()), float(lm.std())

    keep = np.ones(len(pack.val_label), bool) if leave_out is None else (pack.val_songs & SONG_BIT[leave_out]) == 0
    vmask_w = np.repeat(pack.val_real & keep, 4)
    vy_w = np.repeat(pack.val_label, 4)
    vx = torch.from_numpy((pack.val_lm.reshape(-1, 1, fe.WIN_FRAMES, fe.N_MELS) - mu) / sigma).float().to(dev)

    net = SirenNet(tuple(cfg["channels"]), cfg["dropout"]).to(dev)
    assert n_params(net) <= MAX_PARAMS
    opt = torch.optim.AdamW(net.parameters(), lr=cfg["lr"], weight_decay=cfg["wd"])
    steps = int(cfg.get("steps_per_epoch", STEPS_PER_EPOCH))  # smaller only in the local smoke test
    total = cfg["epochs"] * steps
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=cfg["lr"], total_steps=total, pct_start=0.1)
    lossf = nn.CrossEntropyLoss(label_smoothing=cfg["ls"])
    best, best_state, curve = (-1.0, -1), None, []
    t0 = time.time()
    for ep in range(cfg["epochs"]):
        net.train()
        run_loss = torch.zeros((), device=dev)
        for _ in range(steps):
            xb, yb = samp.batch(BATCH)
            with torch.no_grad():
                f = (fe_t(xb, cfg, samp.g) - mu) / sigma
                f = spec_mask(f, cfg, samp.g)
            loss = lossf(net(f.unsqueeze(1)), yb)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            sched.step()
            run_loss += loss.detach()
        net.eval()
        with torch.no_grad():
            vl = torch.cat([net(vx[i : i + 4096]) for i in range(0, len(vx), 4096)]).cpu().numpy()
        m = vl[:, 1] - vl[:, 0]
        auc = roc_auc(m[vmask_w & (vy_w == 1)], m[vmask_w & (vy_w == 0)])
        curve.append(round(auc, 5))
        if auc > best[0]:
            best = (auc, ep + 1)
            best_state = {k: v.detach().cpu().clone() for k, v in net.state_dict().items()}
    log(f"train leave_out={leave_out} seed={seed} best={best} {time.time() - t0:.0f}s loss={float(run_loss) / steps:.4f}")
    net_cpu = SirenNet(tuple(cfg["channels"]))
    net_cpu.load_state_dict(best_state)
    net_cpu.eval()
    return {"net": net_cpu, "mu": mu, "sigma": sigma, "epoch": best[1], "float_auc": best[0], "curve": curve,
            "params": n_params(net_cpu), "train_s": round(time.time() - t0, 1)}


# ---------------------------------------------------------------- exact int8 on a GPU
def int8_logits(q_in: np.ndarray, p: dict, dev: torch.device, chunk: int = 2048) -> np.ndarray:
    """Batched copy of int8_ref.forward. Integer values held in float64 are exact here
    (|products| <= 127 * 127, sums < 2^31 << 2^53); cuDNN is off so no Winograd/FFT paths."""
    out = []
    with torch.backends.cudnn.flags(enabled=False):
        for i in range(0, len(q_in), chunk):
            a = torch.from_numpy(q_in[i : i + chunk].astype(np.float64)).to(dev)[:, None]
            for k in (1, 2, 3):
                w = torch.from_numpy(p[f"conv{k}_w"].astype(np.float64)).to(dev)
                b = torch.from_numpy(p[f"conv{k}_b"].astype(np.int64)).to(dev)
                acc = F.conv2d(a, w, padding=1).round().to(torch.int64) + b[None, :, None, None]
                if acc.abs().max() > 2**31 - 1:
                    raise OverflowError("conv accumulator leaves int32")
                mult, shift = int(p[f"conv{k}_mult"]), int(p[f"conv{k}_shift"])
                y = ((acc * mult + (1 << (shift - 1))) >> shift).clamp(0, q8.QMAX)
                a = F.max_pool2d(y.to(torch.float64), 2)
            s = a.sum(dim=(2, 3))  # exact integers
            fw = torch.from_numpy(p["fc_w"].astype(np.float64)).to(dev)
            fb = torch.from_numpy(p["fc_b"].astype(np.int64)).to(dev)
            acc = (s @ fw.T).round().to(torch.int64) + fb[None, :]
            if acc.abs().max() > 2**31 - 1:
                raise OverflowError("fc accumulator leaves int32")
            lg = ((acc * int(p["fc_mult"]) + (1 << (int(p["fc_shift"]) - 1))) >> int(p["fc_shift"])).clamp(q8.QMIN, q8.QMAX)
            out.append(lg.cpu().numpy().astype(np.int8))
    return np.concatenate(out)


def int8_margins(lm_windows: np.ndarray, p: dict, dev: torch.device, check: int = 48, seed: int = 0) -> np.ndarray:
    """int8 logit[1] - logit[0] for raw log-mel windows (n, 32, 64); checked against int8_ref."""
    q = q8.quantize_input(lm_windows, p["in_mu"], p["in_k"])
    lg = int8_logits(q, p, dev)
    rng = np.random.default_rng(seed)
    for i in rng.choice(len(q), size=min(check, len(q)), replace=False):
        ref = q8.forward(q[int(i)], p)
        if ref.tolist() != lg[int(i)].tolist():
            raise AssertionError(f"batched int8 differs from int8_ref at window {int(i)}: {lg[int(i)]} vs {ref}")
    return lg[:, 1].astype(np.int64) - lg[:, 0].astype(np.int64)


def quantize_model(pack: Pack, res: dict, leave_out: str | None) -> tuple[dict, dict]:
    cal = qz.calibration_logmel(rows=pack.rows_without(leave_out))
    return qz.quantize(res["net"], res["mu"], res["sigma"], cal)


def val_threshold(pack: Pack, im_val_w: np.ndarray, leave_out: str | None) -> tuple[int, float, float]:
    keep = np.ones(len(pack.val_label), bool) if leave_out is None else (pack.val_songs & SONG_BIT[leave_out]) == 0
    return qz.choose_threshold(im_val_w, np.repeat(pack.val_label, 4), np.repeat(pack.val_real & keep, 4))


def full_measures(pack: Pack, im_val_w: np.ndarray, T: int) -> dict:
    """AUC and R12 (Amendment 2) plus extra val rows, for a model trained on all train clips."""
    lab_w = np.repeat(pack.val_label, 4)
    real_w = np.repeat(pack.val_real, 4)
    auc = roc_auc(im_val_w[real_w & (lab_w == 1)], im_val_w[real_w & (lab_w == 0)])
    called = (im_val_w.reshape(-1, 4) > T).any(axis=1)
    r12_kinds = np.array([KINDS.index(k) for k in R12_KINDS])
    sel = (pack.val_label == 1) & pack.val_real & (pack.val_ratio == -12) & np.isin(pack.val_kind, r12_kinds)
    out = {"AUC": auc, "R12": float(called[sel].mean()), "R12_n": int(sel.sum()), "T": T}
    for kind in ("song_alone", "traffic_alone"):
        s = pack.val_kind == KINDS.index(kind)
        out[f"val_{kind}_fa"] = f"{int(called[s].sum())}/{int(s.sum())}"
    s18 = (pack.val_label == 1) & pack.val_real & (pack.val_ratio == -18) & np.isin(pack.val_kind, r12_kinds)
    out["R18"] = float(called[s18].mean())
    return out


def loso_fa(pack: Pack, song: str, p: dict, T: int, dev: torch.device) -> tuple[float, int, int]:
    lm = pack.loso[song]
    im = int8_margins(lm.reshape(-1, fe.WIN_FRAMES, fe.N_MELS), p, dev)
    called = (im.reshape(-1, 4) > T).any(axis=1)
    return float(called.mean()), int(called.sum()), int(len(called))


def run_trial(pack: Pack, cfg: dict, seed: int, dev: torch.device, log=print) -> dict:
    """Full + LOSO-wd + LOSO-ad for one config: the Amendment 2 measures, and the full model's state."""
    t0 = time.time()
    out: dict = {"cfg": cfg, "seed": seed}
    vw = pack.val_lm.reshape(-1, fe.WIN_FRAMES, fe.N_MELS)
    for leave_out in (None, *SONGS):
        res = train_one(pack, cfg, leave_out, seed, dev, log)
        p, meta = quantize_model(pack, res, leave_out)
        im = int8_margins(vw, p, dev)
        T, fa_w, rec_w = val_threshold(pack, im, leave_out)
        tag = "full" if leave_out is None else f"loso_{leave_out}"
        rec = {"epoch": res["epoch"], "float_auc_sel": res["float_auc"], "T": T, "val_window_fa": fa_w,
               "val_window_recall": rec_w, "params": res["params"], "train_s": res["train_s"], "curve": res["curve"],
               "s_logit": meta["s_logit"]}
        if leave_out is None:
            rec.update(full_measures(pack, im, T))
            buf = io.BytesIO()
            torch.save({"state": res["net"].state_dict(), "mu": res["mu"], "sigma": res["sigma"],
                        "epoch": res["epoch"], "channels": list(cfg["channels"]), "cfg": cfg, "seed": seed}, buf)
            out["full_ckpt"] = buf.getvalue()
        else:
            fa, k, n = loso_fa(pack, leave_out, p, T, dev)
            rec.update({"song_fa": fa, "song_fa_k": k, "song_fa_n": n})
        out[tag] = rec
    out["FA_loso"] = (out["loso_windows-down"]["song_fa"] + out["loso_alarm-drop"]["song_fa"]) / 2
    out["AUC"], out["R12"] = out["full"]["AUC"], out["full"]["R12"]
    out["params"] = out["full"]["params"]
    out["fn_seconds"] = round(time.time() - t0, 1)
    return out


def score(r: dict, ref: dict) -> float:
    """Amendment 2: S = FA_loso - 0.5 (R12 - R12_ref) - 0.5 (AUC - AUC_ref); lower is better."""
    return r["FA_loso"] - 0.5 * (r["R12"] - ref["R12"]) - 0.5 * (r["AUC"] - ref["AUC"])


def eligible(r: dict, ref: dict) -> bool:
    return r["AUC"] >= ref["AUC"] - 0.005 and r["R12"] >= ref["R12"] - 0.02


def pick_winner(results: list[dict], ref: dict) -> dict | None:
    ok = [r for r in results if eligible(r, ref)]
    if not ok:
        return None
    return min(ok, key=lambda r: (score(r, ref), r["FA_loso"], -r["R12"], -r["AUC"], r["params"], r["trial"]))

