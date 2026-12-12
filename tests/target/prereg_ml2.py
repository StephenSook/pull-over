#!/usr/bin/env python3
"""The fresh held-out negatives of lane PO-ML2 (docs/PREREG-AMENDMENT-2026-12-11-ml2.md).

  python3 -I tests/target/prereg_ml2.py make            build the clips into .private/prereg-ml2/, print SHA-256
  python3 -I tests/target/prereg_ml2.py pin             write tests/target/prereg_ml2_clips.sha256 (once, then commit)
  python3 -I tests/target/prereg_ml2.py run [--out D]   the counted passes (PLAN), fixed order
  python3 -I tests/target/prereg_ml2.py rescore D       score D/raw.log again (same scorer, no guest)

Clips (16 kHz mono PCM16, made from gitignored data in ml/data/; never committed):
  alarm-<id>.wav  32 blocks of silence, then the held-out clip <id> of ml/alarms-ml2/manifest.csv
                  (its decoded WAV, checked against the manifest's SHA-256 before use)
  song60.wav      the first 60 s of our song late-drive_take1 (the stereo's song)

`run` refuses unless the amendment, the manifest and the pins are committed and unchanged, the
code under test is clean and the same as when the amendment was committed, every clip matches
its pin and the output folder is new. It builds the QNX binaries from this checkout (as
tests/target/prereg2.py does), pushes them, the scripts and the clips to a new guest folder,
and runs tests/target/prereg_ml2_run.sh once per entry of PLAN. Each alarm is played twice per
pass: a<id> with the stereo playing but no song in the clip (REPLAY), b<id> with the stereo's
song mixed in (MIXED).

Scoring: a false alarm is a listener transition into SIREN from any state other than CLEARING
(the same rule as prereg2.py) at a block seq inside the case's replay. A case whose input did
not happen as specified is invalid ("err"), never a pass; a pass-wide problem makes all its
cases invalid. Counts only; ages are redacted (QNX licence 4.6(i)).
"""
from __future__ import annotations

import csv
import hashlib
import re
import sys
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import prereg2  # noqa: E402
import run as harness  # noqa: E402

AMENDMENT = "docs/PREREG-AMENDMENT-2026-12-11-ml2.md"
MANIFEST = ROOT / "ml" / "alarms-ml2" / "manifest.csv"
RAW = prereg2.DATA / "raw" / "alarm-ml2"
SONG = prereg2.DATA / "clean" / "own-music" / "late-drive_take1.wav"
CLIPDIR = ROOT / ".private" / "prereg-ml2"
PINS = ROOT / "tests" / "target" / "prereg_ml2_clips.sha256"
SCRIPTS = ["lib.sh", "prereg_ml2_run.sh"]
PLAN = [("normal", 1), ("normal", 2), ("normal", 3), ("AI-off", 1), ("REFGATE=0", 1)]
CODE = ("src", "Makefile.qnx", "ml/export", "config")
FIELDS = ["cond", "run", "case", "id", "kind", "situation", "valid", "false_alarms", "why"]
TR_LINE = re.compile(r"^TR seq=(\d+) [A-Z_]+ -> [A-Z_]+ .*\bsource=([A-Z]+)", re.M)


def heldout() -> list[dict[str, str]]:
    with open(MANIFEST, newline="") as f:
        return [r for r in csv.DictReader(f) if r["split"] == "heldout"]


def make() -> dict[str, str]:
    CLIPDIR.mkdir(parents=True, exist_ok=True)
    silence = bytes(2 * prereg2.LEAD_BLOCKS * prereg2.BLOCK)
    clips = {"song60.wav": prereg2.pcm(SONG)[: 2 * 60 * 16000]}
    for r in heldout():
        src = RAW / f"freesound-{r['freesound_id']}-16k.wav"
        digest = hashlib.sha256(src.read_bytes()).hexdigest()
        if digest != r["wav16k_sha256"]:
            raise SystemExit(f"{src.name}: SHA-256 {digest} is not the manifest's {r['wav16k_sha256']}")
        clips[f"alarm-{r['freesound_id']}.wav"] = silence + prereg2.pcm(src)
    out = {}
    for name, data in clips.items():
        prereg2.write(CLIPDIR / name, data)
        out[name] = hashlib.sha256((CLIPDIR / name).read_bytes()).hexdigest()
    return out


def pins() -> dict[str, str]:
    return {n: d for d, n in (line.split() for line in PINS.read_text().splitlines() if line.strip())}


def planned() -> list[str]:
    """The cases of one pass, from the committed manifest (never from whatever pins file is present)."""
    return [f"{s}{i}" for i in sorted(r["freesound_id"] for r in heldout()) for s in "ab"]


def pins_match_manifest() -> str | None:
    want = {f"alarm-{r['freesound_id']}.wav" for r in heldout()} | {"song60.wav"}
    have = set(pins())
    if not heldout():
        return "the manifest names no held-out clip"
    if have != want:
        return f"the pins do not name exactly the manifest's held-out clips and the song: {sorted(have ^ want)}"
    return None


def clip_blocks(path: Path) -> int:
    """Blocks the replay of a clip takes (src/mic/main.cpp: the clip's samples, rounded up to blocks)."""
    with wave.open(str(path), "rb") as w:
        return (w.getnframes() + prereg2.BLOCK - 1) // prereg2.BLOCK


def score(raw: str, cond: str, k: int, rc: int, gdir: str, blocks: dict[str, int]) -> list[dict[str, str]]:
    """One row per case of one pass. A pass-wide problem makes every row invalid, with the reason.
    gdir: the guest folder the pass played its clips from; blocks: each clip id's replay length."""
    sec = prereg2.sections(raw)
    want_gate, want_ai = prereg2.SETTINGS[cond]
    ai_word = "ON" if want_ai == "1" else "OFF"
    lis = prereg2.field(sec["head"], r"^LISTENER (.*)$") or ""
    why = []
    if rc != 0:
        why.append(f"guest rc {rc}")
    if not re.search(rf"^RUN cond={re.escape(cond)} run={k}\s*$", raw, re.M):
        why.append("not this pass")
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
    tr = prereg2.transitions([line[3:] for line in raw.splitlines() if line.startswith("TR ")])
    tr_src = [(int(a), b) for a, b in TR_LINE.findall(raw)]
    starts = re.findall(r"^== case (\w+) base=", raw, re.M)
    kinds = {r["freesound_id"]: r["kind"] for r in heldout()}
    rows = []
    for name, text in sec.items():
        m = re.fullmatch(r"([ab])(\d+)", name)
        if not m:
            continue
        situation, cid = m.group(1), m.group(2)
        want = "MIXED" if situation == "b" else "REPLAY"
        win = prereg2.replay_window(text)
        path = prereg2.field(text, r"^replay (\S+) source=")
        events = [(int(a), b) for a, b in re.findall(
            r"^event seq=(\d+) state=\S+ pattern=\S+ ref=\S+ source=(\S+)", text, re.M)]
        final = re.search(r"^replay final .*\bsource=(\S+) .*\btunes=(\d+) ", text, re.M)
        tunes = re.search(rf"^TUNES case={name} songs1=\d+ pid=(\d+)\s*$", raw, re.M)
        end = re.search(rf"^TUNES_END case={name} pid=(\d+)\s*$", raw, re.M)
        inside = [src for seq, src in tr_src if win and win[0] <= seq <= win[1]]
        bad = None
        if starts.count(name) > 1:
            bad = "case started twice"
        elif win is None or "replay verdict" not in text or path != f"{gdir}/alarm-{cid}.wav":
            bad = "replay of the pinned clip did not finish"
        elif blocks.get(cid) is None or win[1] - win[0] + 1 != blocks[cid]:
            bad = "replay length is not the clip's"
        elif not events or any(src != want or not win[0] <= seq <= win[1] for seq, src in events):
            bad = f"replay events not all {want} and inside the replay"
        elif not prereg2.tunes_ok(raw, name):
            bad = "stereo did not start"
        elif (not final or final.group(1) != want or not tunes or not end or end.group(1) != tunes.group(1)
              or final.group(2) != (tunes.group(1) if want_gate == "1" else "0")):
            bad = "the stereo that started the case did not last to its end"
        elif prereg2.field(text, r" ai=([A-Z]+)") != ai_word:
            bad = f"AI check not {ai_word}"
        elif not inside:
            bad = "no listener line inside the replay"
        elif any(src != want for src in inside):
            bad = f"a listener line inside the case not {want}"
        row = {"case": name, "id": cid, "kind": kinds.get(cid, "?"), "situation": situation}
        if bad or why:
            row.update(valid="0", false_alarms="err", why=";".join(why + ([bad] if bad else [])))
        else:
            row.update(valid="1", false_alarms=str(len(prereg2.raises_in(tr, win[0], win[1]))), why="")
        rows.append(row)
    for r in rows:
        r.update(cond=cond, run=str(k))
    return rows


def summarize(rows: list[dict[str, str]]) -> list[str]:
    lines = [f"# {prereg2.LABEL}; lane PO-ML2's fresh held-out non-siren alarms (ml/alarms-ml2, split heldout)",
             "# per pass: false alarms (SIREN raises inside the replay) over valid cases; a = the stereo plays, no song",
             "# in the clip (REPLAY); b = the stereo's song mixed in (MIXED); car = car alarms, other = other alarms"]
    expected = planned()
    for cond, k in PLAN:
        rs = [r for r in rows if r["cond"] == cond and r["run"] == str(k)]
        have = {r["case"] for r in rs}
        ok = [r for r in rs if r["valid"] == "1"]
        parts = [f"{cond} run {k}: planned={len(expected)} scored={len(rs)} valid={len(ok)} "
                 f"missing={sum(1 for n in expected if n not in have)}"]
        for situation in "ab":
            for kind in ("car", "other"):
                sel = [r for r in ok if r["situation"] == situation and r["kind"] == kind]
                fa = [int(r["false_alarms"]) for r in sel]
                parts.append(f"{situation}-{kind}: false_alarms={sum(fa)} in {sum(1 for x in fa if x)} of {len(sel)} clips")
        lines.append(" | ".join(parts))
    return lines


def run(out_dir: Path) -> int:
    prereg2.set_amendment(AMENDMENT)
    why = prereg2.preflight()
    for path in (AMENDMENT, str(PINS.relative_to(ROOT)), str(MANIFEST.relative_to(ROOT))):
        if not why and (not prereg2.git("log", "--format=%h", "-1", "--", path)
                        or prereg2.git("status", "--porcelain", "--", path)):
            why = f"{path} is not committed or differs from its commit"
    amend = prereg2.git("log", "--format=%H", "-1", "--", AMENDMENT)
    if not why and prereg2.git("diff", "--name-only", amend, "HEAD", "--", *CODE):
        why = "the code differs from the commit the amendment was committed in"
    why = why or pins_match_manifest()
    if why:
        return prereg2.refuse(why)
    if out_dir.exists() and any(out_dir.iterdir()):
        return prereg2.refuse(f"{out_dir.relative_to(ROOT)} already holds files")
    made, pinned = make(), pins()
    if made != pinned:
        return prereg2.refuse(f"clips differ from their pins: {sorted(set(made) ^ set(pinned)) or 'hashes'}")
    head = prereg2.git("rev-parse", "--short", "HEAD")
    brc, bout = prereg2.build()
    if brc != 0:
        print(bout[-2000:])
        return prereg2.refuse(f"the QNX build at {head} failed rc={brc}")
    if prereg2.git("rev-parse", "--short", "HEAD") != head or harness.code_state() != "clean":
        return prereg2.refuse("HEAD or the code changed during the build")
    bins = ROOT / "build-qnx" / "po"
    out_dir.mkdir(parents=True, exist_ok=True)
    gdir = f"/tmp/po/prereg-ml2-{head}"  # a new folder per build: no file from an earlier push can be played
    hdr = [f"# held-out negatives under {AMENDMENT} (committed {prereg2.git('log', '--format=%h', '-1', '--', AMENDMENT)})",
           f"# started: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}",
           f"# commit: {head} (code under test {harness.code_state()}); QNX binaries built from it just before the runs",
           *harness.qemu_header().splitlines(), f"# label: {prereg2.LABEL}", f"# guest clip folder: {gdir}",
           f"# plan: {', '.join(f'{c} run {k}' for c, k in PLAN)}"]
    hdr += [f"# binary {b} sha256 {hashlib.sha256((bins / b).read_bytes()).hexdigest()}" for b in prereg2.BINS]
    hdr += [f"# script {n} sha256 {hashlib.sha256((ROOT / 'tests' / 'target' / n).read_bytes()).hexdigest()}"
            for n in SCRIPTS]
    hdr += [f"# clip {n} sha256 {d}" for n, d in sorted(made.items())]
    blocks = {r["freesound_id"]: clip_blocks(CLIPDIR / f"alarm-{r['freesound_id']}.wav") for r in heldout()}
    hdr += [f"# clip-blocks {i} {n}" for i, n in sorted(blocks.items())]
    print("\n".join(hdr), flush=True)
    harness.guest("run", f"mkdir -p /tmp/po/bin /tmp/po/tests {gdir} /tmp/po/log; echo ok")
    items = [(bins / b, f"/tmp/po/bin/{b}", True) for b in prereg2.BINS]
    items += [(ROOT / "tests" / "target" / n, f"/tmp/po/tests/{n}", False) for n in SCRIPTS]
    items += [(PINS, f"{gdir}/clips.sha256", False)] + [(CLIPDIR / n, f"{gdir}/{n}", False) for n in sorted(made)]
    for src, dst, exe in items:
        rc, out = harness.guest("push", str(src), dst, *(["--exec"] if exe else []))
        if rc != 0:
            print(out)
            return prereg2.refuse(f"push of {src.name} failed rc={rc}")
    print(f"pushed {len(items)} files (each hash checked by tools/guest.py)", flush=True)
    rows = []
    for cond, k in PLAN:
        rc, out = harness.guest("run", "--timeout", "2400", f"sh /tmp/po/tests/prereg_ml2_run.sh {cond} {k} {gdir}",
                                timeout=2400)
        out = harness.redact(out)
        with (out_dir / "raw.log").open("a") as f:  # each pass is kept as soon as it ends
            f.write(f"===== {cond} run {k} rc={rc}\n{out}\n")
        rs = score(out, cond, k, rc, gdir, blocks)
        rows += rs
        print(f"{cond} run {k}: rc={rc} cases={len(rs)} valid={sum(1 for r in rs if r['valid'] == '1')} "
              f"false_alarms={sum(int(r['false_alarms']) for r in rs if r['valid'] == '1')}", flush=True)
    return finish(out_dir, rows, hdr)


def complete(rows: list[dict[str, str]]) -> bool:
    """Every planned case of every pass scored exactly once (valid or not)."""
    expected = sorted(planned())
    return bool(expected) and all(
        sorted(r["case"] for r in rows if r["cond"] == c and r["run"] == str(k)) == expected for c, k in PLAN)


def verdict(rows: list[dict[str, str]]) -> tuple[int, str]:
    """0 only when every planned case was scored and every one is valid; missing evidence is never a pass."""
    whole = complete(rows)
    valid = sum(1 for r in rows if r["valid"] == "1")
    line = (f"# complete={'yes' if whole else 'NO'} (every planned case of every pass scored once); "
            f"valid={valid} of {len(planned()) * len(PLAN)} planned")
    return (0 if whole and valid == len(planned()) * len(PLAN) else 1), line


def finish(out_dir: Path, rows: list[dict[str, str]], hdr: list[str]) -> int:
    with open(out_dir / "runs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})
    code, line = verdict(rows)
    lines = summarize(rows) + [line]
    (out_dir / "summary.txt").write_text("\n".join(lines) + "\n")
    (out_dir / "harness.log").write_text("\n".join(hdr + [""] + lines + [f"# ended: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}"]) + "\n")
    print("\n".join(lines))
    return code


def rescore(out_dir: Path) -> int:
    """Score a kept pass again, against what that run recorded: its guest folder, its clips' hashes
    (which must be the committed pins, which must be the manifest's held-out clips) and lengths."""
    why = pins_match_manifest()
    head = (out_dir / "harness.log").read_text() if (out_dir / "harness.log").exists() else ""
    gdir = prereg2.field(head, r"^# guest clip folder: (\S+)\s*$")
    blocks = {i: int(n) for i, n in re.findall(r"^# clip-blocks (\d+) (\d+)\s*$", head, re.M)}
    hashes = dict(re.findall(r"^# clip (\S+) sha256 ([0-9a-f]{64})\s*$", head, re.M))
    if not why and (not gdir or hashes != pins() or set(blocks) != {r["freesound_id"] for r in heldout()}):
        why = "harness.log does not record this run's guest folder, the pinned clips and their lengths"
    if why:
        return prereg2.refuse(why)
    raw = (out_dir / "raw.log").read_text()
    rows = []
    for m in re.finditer(r"^===== (\S+) run (\d+) rc=(\d+)\n(.*?)(?=^===== |\Z)", raw, re.M | re.S):
        rows += score(m.group(4), m.group(1), int(m.group(2)), int(m.group(3)), gdir, blocks)
    code, line = verdict(rows)
    print("\n".join(summarize(rows) + [line]))
    return code


def main(argv: list[str]) -> int:
    if argv[:1] == ["make"]:
        for name, digest in sorted(make().items()):
            print(f"{digest}  {name}")
        return 0
    if argv[:1] == ["pin"]:
        PINS.write_text("".join(f"{d}  {n}\n" for n, d in sorted(make().items())))
        print(PINS.read_text(), end="")
        return 0
    if argv[:1] == ["run"]:
        out = ROOT / (argv[2] if len(argv) == 3 and argv[1] == "--out" else "evidence/prereg-2026-12-11-ml2/heldout")
        return run(out)
    if argv[:1] == ["rescore"] and len(argv) == 2:
        return rescore(ROOT / argv[1])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
