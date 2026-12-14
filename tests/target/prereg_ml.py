#!/usr/bin/env python3
"""The MIXED-path counted set on the detection-lane build (docs/PREREG-AMENDMENT-2026-12-11-ml.md).

  python3 -I tests/target/prereg_ml.py run [--out D]   one pass per condition, paired
  python3 -I tests/target/prereg_ml.py rescore D       score D/raw.log again

Clips: .private/prereg-ml/ from `ml/sim_eval.py export-guest` (the detection lane's fresh
held-out set), checked against the SHA-256 list pinned in tests/target/prereg_ml_clips.sha256.
The same preflight as tests/target/prereg2.py (amendments and pins committed and unchanged,
code clean, a new output folder); the QNX binaries are built from HEAD and pushed. Each pass
runs tests/target/prereg_ml_run.sh on the guest; every case is scored here with the same
rules as prereg2.py (a raise is a listener transition into SIREN not from CLEARING; hit at
offset 0 to 8, near -8 to -1, early before -8). Counts only.
"""
from __future__ import annotations

import csv
import hashlib
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import prereg2  # noqa: E402
import run as harness  # noqa: E402

CLIPDIR = ROOT / ".private" / "prereg-ml"
PINS = ROOT / "tests" / "target" / "prereg_ml_clips.sha256"
AMENDMENT = "docs/PREREG-AMENDMENT-2026-12-11-ml.md"
SCRIPTS = ["lib.sh", "prereg_ml_run.sh"]
FIELDS = ["cond", "case", "song", "siren", "level", "valid", "hit", "near", "early", "lead", "false_alarms"]


def pins() -> dict[str, str]:
    return {n: d for d, n in (line.split() for line in PINS.read_text().splitlines() if line.strip())}


def clips() -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(CLIPDIR.glob("*.wav"))}


TR_LINE = re.compile(r"^TR seq=(\d+) [A-Z_]+ -> [A-Z_]+ .*\bsource=([A-Z]+)", re.M)
SONGS = ("m01", "n01")
WATCH = ("m01", "m16", "n01")
WATCH_MIN_BLOCKS = 560  # 40 s is 625 blocks; less than 90% of that means the watch did not cover the song


def planned(pinned: dict[str, str]) -> list[str]:
    sirens = sorted(n for n in pinned if n.startswith("siren-"))
    names = [f"{song}_" + n[len("siren-"):-len("dBFS.wav")].replace("-", "_") for song in SONGS for n in sirens]
    return names + [f"watch_{w}" for w in WATCH]


def score(raw: str, cond: str, rc: int = 0) -> list[dict[str, str]]:
    """One row per case of one pass. A pass-wide problem makes every row invalid, with the reason."""
    sec = prereg2.sections(raw)
    want_gate, want_ai = prereg2.SETTINGS[cond]
    ai_word = "ON" if want_ai == "1" else "OFF"
    lis = prereg2.field(sec["head"], r"^LISTENER (.*)$") or ""
    why = []
    if rc != 0:
        why.append(f"guest rc {rc}")
    if f"refgate={want_gate}" not in lis or f" ai={want_ai}" not in lis:
        why.append("listener settings")
    if prereg2.field(raw, r"^LOAD_START (\d)") != "1" or prereg2.field(raw, r"^LOAD_END (\d)") != "1":
        why.append("load not held")
    c0 = re.search(r"^COUNTERS_START (\d+) (\d+) (\d+)\s*$", raw, re.M)
    c1 = re.search(r"^COUNTERS_END (\d+) (\d+) (\d+)\s*$", raw, re.M)
    if not (c0 and c1 and all(int(b) >= int(a) for a, b in zip(c0.groups(), c1.groups()))):
        why.append("counters")
    if re.search(r"^TR_(GAP|FAIL)$", raw, re.M):
        why.append("listener log lines lost or unread")
    if "== end" not in raw:
        why.append("incomplete run")
    tr_lines = [line[3:] for line in raw.splitlines() if line.startswith("TR ")]
    tr = prereg2.transitions(tr_lines)
    tr_src = [(int(a), b) for a, b in TR_LINE.findall(raw)]
    starts = re.findall(r"^== case (\w+) base=", raw, re.M)
    dup = {n for n in starts if starts.count(n) > 1}

    def mixed_window(lo: int, hi: int) -> str | None:
        """Why the listener's own lines do not show the song mixed in over [lo, hi], or None."""
        inside = [src for seq, src in tr_src if lo <= seq <= hi]
        if not inside:
            return "no listener line inside the case"
        if any(src != "MIXED" for src in inside):
            return "a listener line inside the case without the song mixed in"
        return None

    rows = []
    for name, text in sec.items():
        m = re.fullmatch(r"(m01|n01)_(s\d+)_(\d+)", name)
        w = re.fullmatch(r"watch_(m01|m16|n01)", name)
        if m:
            row = {"case": name, "song": m.group(1), "siren": m.group(2), "level": f"-{m.group(3)}dBFS"}
            clip = f"siren-{m.group(2)}-{m.group(3)}dBFS.wav"
            win = prereg2.replay_window(text)
            sources = re.findall(r"^event seq=\d+ state=\S+ pattern=\S+ ref=\S+ source=(\S+)", text, re.M)
            bad = None
            if name in dup:
                bad = "case started twice"
            elif win is None or "replay verdict" not in text or f"/{clip} " not in text:
                bad = "replay of the pinned clip did not finish"
            elif not sources or any(src != "MIXED" for src in sources):
                bad = "replay events without the song mixed in"
            elif not prereg2.tunes_ok(raw, name):
                bad = "stereo did not start"
            elif prereg2.field(text, r" ai=([A-Z]+)") != ai_word:
                bad = f"AI check not {ai_word}"
            else:
                bad = mixed_window(win[0], win[1])
            if bad or why:
                row.update(valid="0", hit="err", near="err", early="err", lead="err", false_alarms="",
                           why=";".join(why + ([bad] if bad else [])))
            else:
                f = prereg2.onset_fields(prereg2.raises_in(tr, win[0], win[1]), win[0] + prereg2.LEAD_BLOCKS)
                row.update(valid="1", **f, false_alarms="")
            rows.append(row)
        elif w:
            lo, hi = prereg2.field(text, r"from=(\d+)"), prereg2.field(text, r"to=(\d+)")
            samples = prereg2.field(text, r"^watch done samples=(\d+)")
            bad = None
            if not (prereg2.field(text, r"source_rc=(\d+)") == "0" and prereg2.field(text, r"^watch_rc=(\d+)") == "0"
                    and lo and hi and samples and int(samples) > 0
                    and int(prereg2.field(text, r"^watch_lines_mixed=(\d+)") or 0) > 0):
                bad = "watch failed or saw no song mixed in"
            elif int(hi) - int(lo) < WATCH_MIN_BLOCKS:
                bad = f"watch covered {int(hi) - int(lo)} blocks"
            elif not prereg2.tunes_ok(raw, name):
                bad = "stereo did not start"
            elif prereg2.field(text, r" ai=([A-Z]+)") != ai_word:
                bad = f"AI check not {ai_word}"
            else:
                bad = mixed_window(int(lo) + 1, int(hi))
            fa = "err" if (bad or why) else str(len(prereg2.raises_in(tr, int(lo) + 1, int(hi))))
            rows.append({"case": name, "song": w.group(1), "siren": "", "level": "", "valid": "0" if fa == "err" else "1",
                         "hit": "", "near": "", "early": "", "lead": "", "false_alarms": fa,
                         "why": ";".join(why + ([bad] if bad else []))})
    for r in rows:
        r["cond"] = cond
    return rows


def summarize(rows: list[dict[str, str]], expected: list[str]) -> list[str]:
    lines = [f"# {prereg2.LABEL}; the detection lane's fresh held-out clips, song mixed in software (MIXED)",
             "# per condition and song: hits (a raise 0 to 8 blocks after the onset) over valid siren clips, near, "
             "early raises; and raises while each song played alone for 40 s"]
    for cond in prereg2.CONDITIONS:
        rs = [r for r in rows if r["cond"] == cond]
        have = {r["case"] for r in rs}
        missing = [n for n in expected if n not in have]
        lines.append(f"{cond}: planned={len(expected)} scored={len(rs)} valid={sum(1 for r in rs if r['valid'] == '1')} "
                     f"invalid={sum(1 for r in rs if r['valid'] != '1')} missing={len(missing)}")
        for song in SONGS:
            for level in ("-15dBFS", "-21dBFS"):
                sel = [r for r in rs if r["song"] == song and r["level"] == level]
                ok = [r for r in sel if r["valid"] == "1"]
                lines.append(f"{cond} {song} {level}: clips={len(sel)} valid={len(ok)} "
                             f"hits={sum(int(r['hit']) for r in ok)} near={sum(int(r['near']) for r in ok)} "
                             f"early={sum(int(r['early']) for r in ok)} leads=[{','.join(r['lead'] for r in ok)}]")
        ws = {r["song"]: r["false_alarms"] for r in rs if r["case"].startswith("watch_")}
        lines.append(f"{cond} songs alone (raises in 40 s): " + " ".join(f"{s}={ws.get(s, 'missing')}" for s in WATCH))
    return lines


def run(out_dir: Path) -> int:
    why = prereg2.preflight()
    amend = prereg2.git("log", "--format=%H", "-1", "--", AMENDMENT)
    for path in (AMENDMENT, str(PINS.relative_to(ROOT))):
        if not why and (not prereg2.git("log", "--format=%h", "-1", "--", path) or prereg2.git("status", "--porcelain", "--", path)):
            why = f"{path} is not committed or differs from its commit"
    if not why and prereg2.git("diff", "--name-only", amend, "HEAD", "--", "src"):
        why = "src/ differs from the commit the amendment was committed in"
    if why:
        return prereg2.refuse(why)
    if out_dir.exists() and any(out_dir.iterdir()):
        return prereg2.refuse(f"{out_dir.relative_to(ROOT)} already holds files")
    made, pinned = clips(), pins()
    if made != pinned:
        return prereg2.refuse(f"clips differ from their pins: {sorted(set(made) ^ set(pinned)) or 'hashes'}")
    head = prereg2.git("rev-parse", "--short", "HEAD")
    brc, bout = prereg2.build()
    if brc != 0:
        print(bout[-2000:])
        return prereg2.refuse(f"the QNX build at {head} failed rc={brc}")
    bins = ROOT / "build-qnx" / "po"
    out_dir.mkdir(parents=True, exist_ok=True)
    gdir = f"/tmp/po/prereg-ml-{head}"  # a new folder per build: no file from an earlier push can be played
    hdr = [f"# MIXED-path counted set under {AMENDMENT}", f"# started: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}",
           f"# commit: {head} (code under test {harness.code_state()}); QNX binaries built from it just before the runs",
           *harness.qemu_header().splitlines(), f"# label: {prereg2.LABEL}", f"# guest clip folder: {gdir}"]
    hdr += [f"# binary {b} sha256 {hashlib.sha256((bins / b).read_bytes()).hexdigest()}" for b in prereg2.BINS + ["po_kat"]]
    hdr += [f"# clip {n} sha256 {d}" for n, d in sorted(made.items())]
    print("\n".join(hdr), flush=True)
    harness.guest("run", f"mkdir -p /tmp/po/bin /tmp/po/tests /tmp/po/clips {gdir} /tmp/po/log; echo ok")
    items = [(bins / b, f"/tmp/po/bin/{b}", True) for b in prereg2.BINS + ["po_kat"]]
    items += [(ROOT / "tests" / "target" / n, f"/tmp/po/tests/{n}", False) for n in SCRIPTS + ["kat.sh"]]
    items += [(ROOT / "ml" / "export" / "kat.bin", "/tmp/po/clips/kat.bin", False), (PINS, f"{gdir}/clips.sha256", False)]
    items += [(CLIPDIR / n, f"{gdir}/{n}", False) for n in sorted(made)]
    for src, dst, exe in items:
        rc, out = harness.guest("push", str(src), dst, *(["--exec"] if exe else []))
        if rc != 0:
            print(out)
            return prereg2.refuse(f"push of {src.name} failed rc={rc}")
    # The model's known-answer test on this build, on the guest, before any counted pass.
    rc, out = harness.guest("run", "--timeout", "300", "sh /tmp/po/tests/kat.sh", timeout=300)
    (out_dir / "kat.log").write_text("\n".join(hdr[:3]) + f"\n# run: sh /tmp/po/tests/kat.sh\n# rc: {rc}\n\n{harness.redact(out)}\n")
    print(f"po_kat on the guest: rc={rc}", flush=True)
    if rc != 0:
        return prereg2.refuse("po_kat failed on this build; no counted pass runs")
    rows = []
    for cond in prereg2.CONDITIONS:
        rc, out = harness.guest("run", "--timeout", "2400", f"sh /tmp/po/tests/prereg_ml_run.sh {cond} {gdir}",
                                timeout=2400)
        out = harness.redact(out)
        with (out_dir / "raw.log").open("a") as f:
            f.write(f"===== {cond} rc={rc}\n{out}\n")
        rs = score(out, cond, rc)
        rows += rs
        print(f"{cond}: rc={rc} cases={len(rs)} valid={sum(1 for r in rs if r['valid'] == '1')}", flush=True)
    return finish(out_dir, rows, hdr)


def complete(rows: list[dict[str, str]], expected: list[str]) -> bool:
    want = sorted((cond, name) for cond in prereg2.CONDITIONS for name in expected)
    return (sorted((r["cond"], r["case"]) for r in rows) == want
            and all(r["valid"] == "1" for r in rows))


def finish(out_dir: Path, rows: list[dict[str, str]], hdr: list[str]) -> int:
    expected = planned(pins())
    with open(out_dir / "runs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS + ["why"])
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS + ["why"]})
    lines = summarize(rows, expected)
    (out_dir / "summary.txt").write_text("\n".join(lines) + "\n")
    (out_dir / "harness.log").write_text("\n".join(hdr + [""] + lines + [f"# ended: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}"]) + "\n")
    print("\n".join(lines))
    return 0 if complete(rows, expected) else 1


def rescore(out_dir: Path) -> int:
    raw = (out_dir / "raw.log").read_text()
    rows = []
    for m in re.finditer(r"^===== (\S+) rc=(\d+)\n(.*?)(?=^===== |\Z)", raw, re.M | re.S):
        rows += score(m.group(3), m.group(1), int(m.group(2)))
    expected = planned(pins())
    print("\n".join(summarize(rows, expected)))
    return 0 if complete(rows, expected) else 1


def main(argv: list[str]) -> int:
    if argv[:1] == ["run"]:
        out = ROOT / (argv[2] if len(argv) == 3 and argv[1] == "--out" else "evidence/prereg-2026-12-11-ml/mixed")
        return run(out)
    if argv[:1] == ["rescore"] and len(argv) == 2:
        return rescore(ROOT / argv[1])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
