#!/usr/bin/env python3
"""Score the frozen model on the held-out mixes (protocol: ml/DATA-CARD.md).

Refuses to report anything unless every pin in ml/heldout.sha256 and
ml/heldout-music.sha256 matches and every held-out mix matches its manifest hash
and is built only from held-out clips. Also reports false alarms per song take,
including the val takes (labelled: those songs also have a take in training).
Writes <run>/heldout_eval.json and <run>/heldout_eval.md.

Usage: python3 -I ml/eval.py [--run ml/runs/main]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

ML = Path(__file__).resolve().parent
sys.path.insert(0, str(ML))

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
import torch  # noqa: E402

import frontend as fe  # noqa: E402
import int8_ref as q8  # noqa: E402
from model import SirenNet  # noqa: E402
from stats import wilson  # noqa: E402

DATA = ML / "data"
RATIOS = ["10", "0", "-6", "-12", "-18"]
KIND_ORDER = ["siren_alone", "siren+traffic", "siren+song", "siren+siren_song", "siren+synth_music",
              "traffic_alone", "song_alone", "traffic+song", "traffic+synth_music", "synth_music_alone"]
PIN_FILES = (("heldout.sha256", 195), ("heldout-music.sha256", 8))


def audio_kind(kind: str) -> str:
    if "synth_music" in kind:
        return "SYNTHETIC"
    return "own song" if "song" in kind else "real"


def take_of(path: str) -> str:
    return path.split("#", 1)[0]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def verify_inputs() -> list[dict]:
    pins = {}
    for name, expected in PIN_FILES:
        lines = (ML / name).read_text().splitlines()
        if len(lines) != expected:
            raise SystemExit(f"{name}: {len(lines)} lines, expected {expected}")
        for ln in lines:
            digest, rel = ln.split("  ", 1)
            pins[rel] = digest
    bad = [rel for rel, d in pins.items() if not (ML / rel).is_file() or sha(ML / rel) != d]
    if bad:
        raise SystemExit(f"held-out pins do not match ({len(bad)} bad of {len(pins)}): {bad[:5]}")
    rows = [r for r in csv.DictReader(open(DATA / "mixes" / "manifest.csv")) if r["split"] == "heldout"]
    held = {rel[len("data/"):] for rel in pins}
    for r in rows:
        if sha(DATA / r["path"]) != r["sha256"]:
            raise SystemExit(f"mix changed since it was written: {r['path']}")
        for part in (r["fg_path"], r["bg_path"]):
            if part and take_of(part) not in held:
                raise SystemExit(f"held-out mix uses a non-held-out clip: {r['path']} <- {part}")
    return rows


def val_song_rows() -> list[dict]:
    rows = [r for r in csv.DictReader(open(DATA / "mixes" / "manifest.csv"))
            if r["split"] == "val" and r["kind"] == "song_alone"]
    for r in rows:
        if sha(DATA / r["path"]) != r["sha256"]:
            raise SystemExit(f"mix changed since it was written: {r['path']}")
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=str(ML / "runs" / "main"))
    args = ap.parse_args()
    run = Path(args.run)
    rows = verify_inputs()

    ck = torch.load(run / "best.pt", map_location="cpu", weights_only=True)
    net = SirenNet()
    net.load_state_dict(ck["state"])
    net.eval()
    mu, sigma = float(ck["mu"]), float(ck["sigma"])
    p = q8.load_qparams(run / "qparams.npz")
    qmeta = json.loads((run / "qparams.json").read_text())
    s_logit = qmeta["s_logit"]
    T = int(qmeta.get("threshold", {}).get("T", 0))  # siren when int8 logit[1] - logit[0] > T

    def score(r: dict) -> dict:
        x, sr = sf.read(DATA / r["path"], dtype="int16")
        w = fe.windows(fe.log_mel(fe.pcm16_to_float(x)))[:4]
        assert sr == 16000 and len(w) == 4, r["path"]
        with torch.no_grad():
            fl = net(torch.from_numpy((w - mu) / sigma).float().unsqueeze(1)).numpy()
        il = q8.forward_batch(q8.quantize_input(w, p["in_mu"], p["in_k"]), p)
        im = il[:, 1].astype(int) - il[:, 0].astype(int)
        return {"row": r, "f": (fl[:, 1] - fl[:, 0]) > T * s_logit, "i": im > T, "i0": im > 0, "fl": fl, "il": il}

    items = [score(r) for r in rows]
    val_song_items = [score(r) for r in val_song_rows()]

    def table(key: str, level: str) -> list[dict]:
        cells = defaultdict(lambda: [0, 0])  # (kind, ratio) -> [positives called, n]
        for it in items:
            r = it["row"]
            dec = it[key]
            calls = [bool(dec.any())] if level == "item" else [bool(v) for v in dec]
            c = cells[(r["kind"], r["ratio_db"] or "-")]
            c[0] += sum(calls)
            c[1] += len(calls)
        out = []
        for kind in KIND_ORDER:
            for ratio in (["-"] if kind.endswith("alone") else RATIOS):
                k, n = cells[(kind, ratio)]
                siren = kind.startswith("siren")
                lo, hi = wilson(k, n)
                out.append({"kind": kind, "ratio_db": ratio, "n": n, "label": "siren" if siren else "not_siren",
                            "hits" if siren else "false_alarms": k, **({"misses": n - k} if siren else {}),
                            "rate": k / n if n else None, "wilson95": [lo, hi],
                            "audio": audio_kind(kind)})
        return out

    def per_take(its: list[dict], split: str) -> list[dict]:
        """int8 false alarms (no siren added) per song take: song alone and traffic+song."""
        cells = defaultdict(lambda: {"items": 0, "item_fa": 0, "windows": 0, "window_fa": 0})
        for it in its:
            r = it["row"]
            if r["kind"] == "song_alone":
                key = (take_of(r["fg_path"]), "song_alone")
            elif r["kind"] == "traffic+song":
                key = (take_of(r["bg_path"]), "traffic+song")
            else:
                continue
            c = cells[key]
            c["items"] += 1
            c["item_fa"] += int(it["i"].any())
            c["windows"] += len(it["i"])
            c["window_fa"] += int(it["i"].sum())
            c["siren_in_song"] = r["siren_in_song"] == "1"
        out = []
        for (take, kind), c in sorted(cells.items()):
            lo, hi = wilson(c["item_fa"], c["items"])
            out.append({"split": split, "take": take, "kind": kind, **c, "item_fa_wilson95": [lo, hi]})
        return out

    res = {"model_epoch": int(ck["epoch"]), "items": len(items),
           "threshold_T": T, "int8_item": table("i", "item"), "int8_item_T0": table("i0", "item"),
           "float_item": table("f", "item"),
           "int8_window": table("i", "window"), "float_window": table("f", "window"),
           "song_takes": per_take(items, "heldout") + per_take(val_song_items, "val")}
    fw = np.concatenate([it["f"] for it in items])
    iw = np.concatenate([it["i"] for it in items])
    fi = np.array([it["f"].any() for it in items])
    ii = np.array([it["i"].any() for it in items])
    fl_all = np.concatenate([it["fl"] for it in items])
    il_all = np.concatenate([it["il"] for it in items]).astype(np.float64) * s_logit
    margin_f = fl_all[:, 1] - fl_all[:, 0]
    margin_i = il_all[:, 1] - il_all[:, 0]
    res["agreement"] = {
        "windows": int(len(fw)), "window_decisions_equal": int(np.sum(fw == iw)),
        "items": int(len(fi)), "item_decisions_equal": int(np.sum(fi == ii)),
        "margin_abs_err_mean": float(np.mean(np.abs(margin_f - margin_i))),
        "margin_abs_err_max": float(np.max(np.abs(margin_f - margin_i))),
        "margin_corr": float(np.corrcoef(margin_f, margin_i)[0, 1]),
    }
    (run / "heldout_eval.json").write_text(json.dumps(res, indent=1))

    def fmt_rows(t: list[dict]) -> list[str]:
        lines = ["| kind | ratio dB | n | hits | misses | false alarms | rate | Wilson 95% | audio |",
                 "|---|---|---|---|---|---|---|---|---|"]
        for c in t:
            lines.append(f"| {c['kind']} | {c['ratio_db']} | {c['n']} | {c.get('hits', '-')} | {c.get('misses', '-')} | "
                         f"{c.get('false_alarms', '-')} | {c['rate']:.3f} | {c['wilson95'][0]:.3f} to {c['wilson95'][1]:.3f} | "
                         f"{c['audio']} |")
        return lines

    def fmt_takes(t: list[dict]) -> list[str]:
        lines = ["| split | take | siren sound in song | kind | items | item false alarms | Wilson 95% | windows | window false alarms |",
                 "|---|---|---|---|---|---|---|---|---|"]
        for c in t:
            lines.append(f"| {c['split']} | {Path(c['take']).stem} | {'yes' if c['siren_in_song'] else 'no'} | {c['kind']} | "
                         f"{c['items']} | {c['item_fa']} | {c['item_fa_wilson95'][0]:.3f} to {c['item_fa_wilson95'][1]:.3f} | "
                         f"{c['windows']} | {c['window_fa']} |")
        return lines

    a = res["agreement"]
    md = ["# Held-out results", "",
          f"Run `{run.name}`, epoch {res['model_epoch']}, {res['items']} held-out items. Offline, Python, these clips only.",
          f"Window rule: siren when int8 logit[1] - logit[0] > {T} (T chosen on val, see qparams.json; T = 0 is the first pre-registered rule). Float model: margin > {T} x s_logit.",
          "Item rule: siren if any of 4 windows is positive. Audio column: real = sireNNet clips only; own song = our generated songs (ml/DATA-CARD.md section 3), split by song; SYNTHETIC = synthetic music placeholder, not evidence about real music.",
          "", f"## int8 model (as exported), item level, T = {T}", *fmt_rows(res["int8_item"]),
          "", f"## int8 model, item level, T = 0 (first pre-registered rule)", *fmt_rows(res["int8_item_T0"]),
          "", "## float model, item level", *fmt_rows(res["float_item"]),
          "", "## int8 model, window level", *fmt_rows(res["int8_window"]),
          "", "## int8 false alarms per song take (no siren added)",
          "Held-out takes are pinned in ml/heldout-music.sha256. Val takes are NOT held-out evidence: val picked the epoch and each val song also has a take in training.",
          *fmt_takes(res["song_takes"]),
          "", "## float vs int8",
          f"- window decisions equal: {a['window_decisions_equal']} of {a['windows']}",
          f"- item decisions equal: {a['item_decisions_equal']} of {a['items']}",
          f"- siren-minus-not margin, float vs dequantised int8: mean abs error {a['margin_abs_err_mean']:.4f}, "
          f"max {a['margin_abs_err_max']:.4f}, correlation {a['margin_corr']:.5f}", ""]
    (run / "heldout_eval.md").write_text("\n".join(md))
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
