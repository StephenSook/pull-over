#!/usr/bin/env python3
"""Lane PO-ML3's counted sets: build 3 against the steady-tone candidate, on new clips
(docs/PREREG.md, section "Amendment 2026-12-12: lane PO-ML3").

  python3 -I tests/target/prereg_ml3.py make            build the new clips into .private/prereg-ml3/, print SHA-256
  python3 -I tests/target/prereg_ml3.py pin             write the two pin files (once, then commit)
  python3 -I tests/target/prereg_ml3.py run [--out D]   the counted guest passes (PLAN), both builds
  python3 -I tests/target/prereg_ml3.py rescore D       score D/raw.log again (same scorers, no guest)

New clips (16 kHz mono PCM16, made from gitignored data; never committed):
  alarms/alarm-<id>.wav            32 blocks of silence, then the new alarm <id> of
                                   ml/alarms-ml3/manifest.csv (its decoded WAV, checked against
                                   the manifest's SHA-256 before use)
  alarms/song60.wav                the first 60 s of our song late-drive_take1 (the stereo's song)
  sirens/siren-s<id>-<L>dBFS.wav   32 blocks of silence, then 3.0 s of the new siren <id> from its
                                   first labelled region in
                                   ml/alarms-ml3/siren_regions.csv (onsets()), at -L dBFS RMS (L 15, 21)
  sirens/song-<s>-40s.wav          the MIXED set's songs (m01, m16, n01), byte for byte the files
                                   pinned in tests/target/prereg_ml_clips.sha256
Pins: tests/target/prereg_ml3_alarms.sha256 and tests/target/prereg_ml3_sirens.sha256. The
existing sets use their own committed pins (prereg_ml_clips.sha256, prereg2_clips.sha256).

Builds: "b3" is build 3 (BASE, main); "ml3" is the candidate, the commit the amendment was
committed in (the code must not have changed since). Each is built in the qnx-dev container
from `git archive` of its commit and pushed to its own guest folder; before each pass the
pass's build is copied into /tmp/po/bin and each program's SHA-256 is checked on the guest.

`run` refuses unless the amendment, the manifest, the siren regions and the pins are committed and
unchanged, the code under test is clean and the same as when the amendment was committed,
every clip matches its pin and the output folder is new. Scoring is the existing scorers':
a raise is a listener transition into SIREN not from CLEARING (or SIREN); a hit is a raise 0 to
8 blocks after the onset; a false alarm is a raise inside a non-siren alarm's replay. A case
whose input did not happen as specified is invalid, never a pass. Counts only; ages are
redacted (QNX licence 4.6(i)).
"""
from __future__ import annotations

import csv
import hashlib
import re
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import prereg2  # noqa: E402
import prereg_ml  # noqa: E402
import run as harness  # noqa: E402


def input_path(relative: str) -> Path:
    local = ROOT / relative
    return local if local.exists() else Path.home() / "dev" / "pull-over" / relative


AMENDMENT = "docs/PREREG.md"
SECTION = "## Amendment 2026-12-12: lane PO-ML3"
BASE = "199d12a"  # build 3: main when this lane started
MANIFEST = ROOT / "ml" / "alarms-ml3" / "manifest.csv"
REGIONS = ROOT / "ml" / "alarms-ml3" / "siren_regions.csv"
RAW = input_path("ml/data/raw/alarm-ml3")
SONG = input_path("ml/data/clean/own-music/late-drive_take1.wav")
CLIPDIR = ROOT / ".private" / "prereg-ml3"
PINS = {"alarms": ROOT / "tests" / "target" / "prereg_ml3_alarms.sha256",
        "sirens": ROOT / "tests" / "target" / "prereg_ml3_sirens.sha256"}
OLD_ML = input_path(".private/prereg-ml")  # pinned by prereg_ml.PINS
OLD_P2 = input_path(".private/prereg2")    # pinned by prereg2.PINS
SCRIPTS = ["lib.sh", "prereg_ml3_run.sh", "prereg_ml_run.sh", "prereg2_run.sh", "prereg2_cut.py"]
CODE = ("src", "Makefile.qnx", "ml/export", "config")
SR = 16000
LEVELS = (15, 21)
SEGMENT_S = 3.0
LABEL = ("QNX 8.0 (our image on the 805r1 quickstart) in QEMU under TCG, 2 vCPU, 2 GB (guest po-b), on a MacBook "
         "Pro M5 Pro shared with other work; recorded audio only (REPLAY, or MIXED when the stereo's song is added "
         "in software); counts only")
BUILDS = ("b3", "ml3")
# (set, condition, run): every entry runs once per build, build 3 first.
PLAN = ([("alarms", c, 1) for c in ("normal", "AI-off", "REFGATE=0")]
        + [("sirens", c, 1) for c in ("normal", "AI-off")]
        + [("alone", c, 1) for c in ("normal", "AI-off")]
        + [("old_mixed", c, 1) for c in ("normal", "AI-off")]
        + [("software", c, k) for c in ("normal", "AI-off") for k in (1, 2, 3)])
TR_LINE = re.compile(r"^TR seq=(\d+) [A-Z_]+ -> [A-Z_]+ .*\bsource=([A-Z]+)", re.M)
FIELDS = ["build", "set", "cond", "run", "case", "id", "kind", "situation", "song", "level", "valid",
          "false_alarms", "hit", "near", "early", "lead", "why"]


# ---- clips ---------------------------------------------------------------------------------
def manifest() -> list[dict[str, str]]:
    with open(MANIFEST, newline="") as f:
        return list(csv.DictReader(f))


def alarms() -> list[dict[str, str]]:
    return [r for r in manifest() if r["kind"] in ("car", "other")]


def onsets() -> list[dict[str, str]]:
    """Per new siren (manifest order), the start of its first labelled region of at least
    SEGMENT_S seconds (ml/alarms-ml3/siren_regions.csv, labelled by eye before any detector
    ran). A siren with no such region is not in the test."""
    with open(REGIONS, newline="") as f:
        regs = list(csv.DictReader(f))
    out = []
    for r in manifest():
        if r["kind"] != "siren":
            continue
        ok = sorted(float(g["start_s"]) for g in regs if g["freesound_id"] == r["freesound_id"]
                    and float(g["end_s"]) - float(g["start_s"]) >= SEGMENT_S - 1e-9)
        if ok:
            out.append({"freesound_id": r["freesound_id"], "onset_s": str(ok[0])})
    return out


def checked(fid: str) -> Path:
    row = next(r for r in manifest() if r["freesound_id"] == fid)
    src = RAW / f"freesound-{fid}-16k.wav"
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    if digest != row["wav16k_sha256"]:
        raise SystemExit(f"{src.name}: SHA-256 {digest} is not the manifest's {row['wav16k_sha256']}")
    return src


def gain_to(x, db: float) -> float:
    import numpy as np
    rms = float(np.sqrt(np.mean(x * x)))
    return 10 ** (db / 20) / max(rms, 1e-12)


def make() -> dict[str, dict[str, str]]:
    import numpy as np
    silence = bytes(2 * prereg2.LEAD_BLOCKS * prereg2.BLOCK)
    sets: dict[str, dict[str, bytes]] = {"alarms": {"song60.wav": prereg2.pcm(SONG)[: 2 * 60 * SR]}, "sirens": {}}
    for r in alarms():
        sets["alarms"][f"alarm-{r['freesound_id']}.wav"] = silence + prereg2.pcm(checked(r["freesound_id"]))
    for o in onsets():
        x = np.frombuffer(prereg2.pcm(checked(o["freesound_id"])), dtype="<i2").astype(float) / 32768
        start = int(round(float(o["onset_s"]) * SR))
        seg = x[start:start + int(SEGMENT_S * SR)]
        if len(seg) < int(SEGMENT_S * SR):
            raise SystemExit(f"siren {o['freesound_id']}: fewer than {SEGMENT_S} s after its onset")
        for level in LEVELS:
            y = np.concatenate([np.zeros(prereg2.LEAD_BLOCKS * prereg2.BLOCK), gain_to(seg, -level) * seg])
            y = y * min(1.0, 0.99 / max(float(np.abs(y).max()), 1e-9))
            pcm = np.clip(np.round(y * 32767), -32768, 32767).astype("<i2").tobytes()
            sets["sirens"][f"siren-s{o['freesound_id']}-{level}dBFS.wav"] = pcm
    old = prereg_ml.pins()
    for s in ("m01", "m16", "n01"):
        name = f"song-{s}-40s.wav"
        data = (OLD_ML / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != old.get(name):
            raise SystemExit(f"{OLD_ML / name}: not the file pinned in {prereg_ml.PINS.name}")
        sets["sirens"][name] = data  # copied whole, header included
    out: dict[str, dict[str, str]] = {}
    for kind, clips in sets.items():
        d = CLIPDIR / kind
        d.mkdir(parents=True, exist_ok=True)
        for p in d.glob("*.wav"):
            p.unlink()
        out[kind] = {}
        for name, data in clips.items():
            if name.startswith("song-"):
                (d / name).write_bytes(data)
            else:
                prereg2.write(d / name, data)
            out[kind][name] = hashlib.sha256((d / name).read_bytes()).hexdigest()
    return out


def pins(kind: str) -> dict[str, str]:
    return {n: d for d, n in (line.split() for line in PINS[kind].read_text().splitlines() if line.strip())}


def pins_match_lists() -> str | None:
    want = {"alarms": {f"alarm-{r['freesound_id']}.wav" for r in alarms()} | {"song60.wav"},
            "sirens": {f"siren-s{o['freesound_id']}-{lv}dBFS.wav" for o in onsets() for lv in LEVELS}
            | {f"song-{s}-40s.wav" for s in ("m01", "m16", "n01")}}
    for kind, names in want.items():
        if set(pins(kind)) != names:
            return f"{PINS[kind].name} does not name exactly the listed clips: {sorted(set(pins(kind)) ^ names)}"
    if not alarms() or not onsets():
        return "the manifest or the onsets list is empty"
    return None


def file_digests(d: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.glob("*.wav"))}


def clip_blocks(path: Path) -> int:
    with wave.open(str(path), "rb") as w:
        return (w.getnframes() + prereg2.BLOCK - 1) // prereg2.BLOCK


# ---- scoring -------------------------------------------------------------------------------
def pass_problems(raw: str, cond: str, k: int, rc: int, header: str) -> list[str]:
    """Problems that make every case of a pass invalid (the same checks as prereg_ml2.py)."""
    sec = prereg2.sections(raw)
    want_gate, want_ai = prereg2.SETTINGS[cond]
    lis = prereg2.field(sec["head"], r"^LISTENER (.*)$") or ""
    why = []
    if rc != 0:
        why.append(f"guest rc {rc}")
    if not re.search(header, raw, re.M):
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
    return why


def score_replays(raw: str, cond: str, k: int, rc: int, gdir: str, blocks: dict[str, int], mode: str) -> list[dict]:
    """The new alarms (mode alarms: a<id>, b<id>) or the new sirens alone (mode alone: a_<sid>_<L>)."""
    why = pass_problems(raw, cond, k, rc, rf"^RUN cond={re.escape(cond)} run={k} mode={mode}\s*$")
    want_gate, want_ai = prereg2.SETTINGS[cond]
    ai_word = "ON" if want_ai == "1" else "OFF"
    sec = prereg2.sections(raw)
    tr = prereg2.transitions([line[3:] for line in raw.splitlines() if line.startswith("TR ")])
    tr_src = [(int(a), b) for a, b in TR_LINE.findall(raw)]
    starts = re.findall(r"^== case (\w+) base=", raw, re.M)
    kinds = {r["freesound_id"]: r["kind"] for r in manifest()}
    rows = []
    for name, text in sec.items():
        if mode == "alarms":
            m = re.fullmatch(r"([ab])(\d+)", name)
            if not m:
                continue
            situation, cid = m.group(1), m.group(2)
            clip, want, level = f"alarm-{cid}.wav", ("MIXED" if situation == "b" else "REPLAY"), ""
        else:
            m = re.fullmatch(r"a_s(\d+)_(\d+)", name)
            if not m:
                continue
            situation, cid, level = "alone", m.group(1), m.group(2)
            clip, want = f"siren-s{cid}-{level}dBFS.wav", "REPLAY"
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
        elif win is None or "replay verdict" not in text or path != f"{gdir}/{clip}":
            bad = "replay of the pinned clip did not finish"
        elif blocks.get(clip) is None or win[1] - win[0] + 1 != blocks[clip]:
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
        row = {"case": name, "id": cid, "kind": kinds.get(cid, "?"), "situation": situation, "level": level}
        if bad or why:
            row.update(valid="0", why=";".join(why + ([bad] if bad else [])))
            row.update({"false_alarms": "err"} if mode == "alarms" else
                       {"hit": "err", "near": "err", "early": "err", "lead": "err"})
        else:
            raises = prereg2.raises_in(tr, win[0], win[1])
            row.update(valid="1", why="")
            if mode == "alarms":
                row["false_alarms"] = str(len(raises))
            else:
                row.update(prereg2.onset_fields(raises, win[0] + prereg2.LEAD_BLOCKS))
        rows.append(row)
    return rows


def score_mixed(raw: str, cond: str, rc: int) -> list[dict]:
    """The MIXED cases (prereg_ml_run.sh): the existing scorer, unchanged."""
    rows = prereg_ml.score(raw, cond, rc)
    for r in rows:
        r["situation"] = "watch" if r["case"].startswith("watch_") else "mixed"
        r["id"] = r.get("siren", "")
    return rows


def score_software(raw: str, cond: str, k: int, rc: int, blocks: dict[str, int]) -> list[dict]:
    """The software set (prereg2_run.sh): the existing scorer, one row per case the merge rule
    reads. A case is valid only in a valid run and with a result (never `err`)."""
    row = prereg2.score_block(cond, k, rc, raw, blocks)
    run_ok = row.get("run_valid") == "1"
    out = []
    for case in ("c1", "c3"):
        got = {f: row.get(f"{case}_{f}", "err") for f in ("hit", "near", "early", "lead")}
        ok = run_ok and "err" not in got.values()
        out.append({"case": case, "situation": "alone" if case == "c1" else "mixed", "valid": "1" if ok else "0",
                    **got, "why": "" if ok else (row.get("invalid_why") or f"{case} err")})
    for case in ("c2", "ca", "cb"):
        fa = row.get(f"{case}_false_alarms", "err")
        ok = run_ok and fa != "err"
        out.append({"case": case, "situation": "negative", "valid": "1" if ok else "0", "false_alarms": fa,
                    "why": "" if ok else (row.get("invalid_why") or f"{case} err")})
    return out


def score_pass(set_name: str, cond: str, k: int, rc: int, raw: str, gdirs: dict[str, str],
               blocks: dict[str, int]) -> list[dict]:
    if set_name == "alarms":
        rows = score_replays(raw, cond, k, rc, gdirs["alarms"], blocks, "alarms")
    elif set_name == "alone":
        rows = score_replays(raw, cond, k, rc, gdirs["sirens"], blocks, "alone")
    elif set_name in ("sirens", "old_mixed"):
        rows = score_mixed(raw, cond, rc)
    else:
        rows = score_software(raw, cond, k, rc, blocks)
    for r in rows:
        r.update(set=set_name, cond=cond, run=str(k))
    return rows


def expected(set_name: str) -> list[str]:
    if set_name == "alarms":
        return sorted(f"{s}{r['freesound_id']}" for r in alarms() for s in "ab")
    if set_name == "alone":
        return sorted(f"a_s{o['freesound_id']}_{lv}" for o in onsets() for lv in LEVELS)
    if set_name == "sirens":
        return sorted(prereg_ml.planned(pins("sirens")))
    if set_name == "old_mixed":
        return sorted(prereg_ml.planned(prereg_ml.pins()))
    return ["c1", "c2", "c3", "ca", "cb"]


# ---- summary and the merge rule --------------------------------------------------------------
def n(x: str) -> int:
    return int(x) if x not in ("", "err", "none") else 0


def summarize(rows: list[dict]) -> list[str]:
    lines = [f"# {LABEL}",
             "# per build, set and condition: valid cases of planned; hits (a raise 0 to 8 blocks after the onset);",
             "# false alarms (raises inside a non-siren replay, or while a song plays alone)"]
    for set_name, cond, k in PLAN:
        for b in BUILDS:
            rs = [r for r in rows if r["build"] == b and r["set"] == set_name and r["cond"] == cond and r["run"] == str(k)]
            ok = [r for r in rs if r["valid"] == "1"]
            exp = expected(set_name)
            head = f"{b} {set_name} {cond} run {k}: planned={len(exp)} scored={len(rs)} valid={len(ok)}"
            if set_name == "alarms":
                parts = []
                for situation in "ab":
                    for kind in ("car", "other"):
                        sel = [r for r in ok if r["situation"] == situation and r["kind"] == kind]
                        fa = [n(r["false_alarms"]) for r in sel]
                        parts.append(f"{situation}-{kind}: false_alarms={sum(fa)} in {sum(1 for x in fa if x)} of {len(sel)}")
                lines.append(head + " | " + " | ".join(parts))
            elif set_name in ("alone",):
                lines.append(head + f" | hits={sum(n(r['hit']) for r in ok)} near={sum(n(r['near']) for r in ok)} "
                             f"early={sum(n(r['early']) for r in ok)}")
            elif set_name in ("sirens", "old_mixed"):
                sir = [r for r in ok if r["situation"] == "mixed"]
                ws = {r["song"]: r["false_alarms"] for r in rs if r["situation"] == "watch"}
                lines.append(head + f" | hits={sum(n(r['hit']) for r in sir)} of {len(sir)} near="
                             f"{sum(n(r['near']) for r in sir)} early={sum(n(r['early']) for r in sir)} | songs alone: "
                             + " ".join(f"{s}={ws.get(s, 'missing')}" for s in ("m01", "m16", "n01")))
            else:
                by = {r["case"]: r for r in rs}
                lines.append(head + " | " + " ".join(
                    f"{c}={'hit' if by.get(c, {}).get('hit') == '1' else by.get(c, {}).get('hit', 'missing')}"
                    for c in ("c1", "c3")) + " " + " ".join(
                    f"{c}_fa={by.get(c, {}).get('false_alarms', 'missing')}" for c in ("c2", "ca", "cb")))
    return lines


def tally(rows: list[dict], build: str) -> dict[str, int]:
    """The merge rule's quantities for one build, over valid cases (docs/PREREG.md, lane PO-ML3)."""
    mine = [r for r in rows if r["build"] == build and r["valid"] == "1"]
    def hits(sets: tuple[str, ...], situation: str | None = None) -> int:
        return sum(n(r.get("hit", "")) for r in mine if r["set"] in sets
                   and (situation is None or r["situation"] == situation))
    return {
        "alarm_false_alarms": sum(n(r.get("false_alarms", "")) for r in mine if r["set"] == "alarms"),
        "fresh_siren_hits": hits(("sirens",), "mixed") + hits(("alone",)),
        "software_alone_hits": sum(n(r.get("hit", "")) for r in mine if r["set"] == "software" and r["case"] == "c1"),
        "software_mixed_hits": sum(n(r.get("hit", "")) for r in mine if r["set"] == "software" and r["case"] == "c3"
                                   and r["cond"] in ("normal", "AI-off")),
        "old_mixed_hits": hits(("old_mixed",), "mixed"),
        "songs_alone_false_alarms": sum(n(r.get("false_alarms", "")) for r in mine
                                        if r["set"] in ("sirens", "old_mixed") and r["situation"] == "watch"),
        "valid": len(mine),
    }


def planned_total() -> int:
    return sum(len(expected(s)) for s, _, _ in PLAN)


def verdict(rows: list[dict]) -> tuple[int, list[str]]:
    """The merge rule. 0: the candidate passes; 1: build 3 stays (rule failed, or the runs are not
    complete and valid, which is never a pass)."""
    t = {b: tally(rows, b) for b in BUILDS}
    total = planned_total()
    want = sorted((s, c, str(k), name) for s, c, k in PLAN for name in expected(s))
    complete = all(sorted((r["set"], r["cond"], r["run"], r["case"]) for r in rows if r["build"] == b) == want
                   and t[b]["valid"] == total for b in BUILDS)
    a, c = t["b3"], t["ml3"]
    checks = [
        ("every planned case of both builds scored and valid", complete),
        ("new alarms: candidate false alarms strictly fewer", c["alarm_false_alarms"] < a["alarm_false_alarms"]),
        ("new sirens: candidate hits not fewer", c["fresh_siren_hits"] >= a["fresh_siren_hits"]),
        ("software set siren alone (c1): hits not fewer", c["software_alone_hits"] >= a["software_alone_hits"]),
        ("software set siren under song, gate on (c3): hits not fewer", c["software_mixed_hits"] >= a["software_mixed_hits"]),
        ("MIXED set (gate on): hits not fewer", c["old_mixed_hits"] >= a["old_mixed_hits"]),
        ("songs alone: raises no more", c["songs_alone_false_alarms"] <= a["songs_alone_false_alarms"]),
    ]
    lines = [f"# planned cases per build: {total}"]
    lines += [f"# {b}: " + " ".join(f"{k}={v}" for k, v in t[b].items()) for b in BUILDS]
    lines += [f"# merge rule: {'yes' if ok else 'NO'}  {what}" for what, ok in checks]
    passed = all(ok for _, ok in checks)
    lines.append(f"# merge rule result: {'PASS (the candidate may merge)' if passed else 'FAIL (build 3 stays)'}")
    return (0 if passed else 1), lines


# ---- the counted run -----------------------------------------------------------------------
def build_at(commit: str, dst: Path) -> tuple[int, str]:
    """prereg2.build() for any commit: its git archive, built in the container, copied to dst."""
    tag = hashlib.sha256(f"{ROOT}:{commit}".encode()).hexdigest()[:12]
    cdir = f"/tmp/po-build-{tag}"
    tar = subprocess.Popen(["git", "-C", str(ROOT), "archive", "--format=tar", commit], stdout=subprocess.PIPE)
    p = subprocess.Popen(["docker", "exec", "-i", "qnx-dev", "bash", "-c",
                          f"rm -rf {cdir} && mkdir -p {cdir} && tar -C {cdir} -xf - && "
                          f"source ~/qnx800/qnxsdp-env.sh > /dev/null && make -C {cdir} -f Makefile.qnx -j8"],
                         stdin=tar.stdout, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    tar.stdout.close()
    out, _ = p.communicate(timeout=1800)
    out = f"built commit {commit}\n{out}"
    if tar.wait() != 0 or p.returncode != 0:
        return (p.returncode or 1), out
    shutil.rmtree(dst, ignore_errors=True)
    dst.parent.mkdir(parents=True, exist_ok=True)
    cp = subprocess.run(["docker", "cp", f"qnx-dev:{cdir}/build-qnx/po", str(dst)], capture_output=True, text=True)
    return cp.returncode, out + cp.stdout + cp.stderr


def preflight() -> str | None:
    paths = [AMENDMENT, *(str(p.relative_to(ROOT)) for p in PINS.values()),
             str(MANIFEST.relative_to(ROOT)), str(REGIONS.relative_to(ROOT))]
    for path in paths:
        if not prereg2.git("log", "--format=%h", "-1", "--", path):
            return f"{path} is not committed"
        if prereg2.git("status", "--porcelain", "--", path):
            return f"{path} differs from its commit"
    if SECTION not in (ROOT / AMENDMENT).read_text():
        return f"{AMENDMENT} has no section {SECTION!r}"
    if harness.code_state() != "clean":
        return "the code under test is not clean"
    amend = prereg2.git("log", "--format=%H", "-1", "--", AMENDMENT)
    if prereg2.git("diff", "--name-only", amend, "HEAD", "--", *CODE):
        return "the code differs from the commit the amendment was committed in"
    return pins_match_lists()


def run(out_dir: Path) -> int:
    why = preflight()
    if why:
        return prereg2.refuse(why)
    if out_dir.exists() and any(out_dir.iterdir()):
        return prereg2.refuse(f"{out_dir.relative_to(ROOT)} already holds files")
    made = make()
    for kind in PINS:
        if made[kind] != pins(kind):
            return prereg2.refuse(f"{kind} clips differ from their pins")
    old_ml, old_p2 = file_digests(OLD_ML), file_digests(OLD_P2)
    if any(old_ml.get(n2) != d for n2, d in prereg_ml.pins().items()) or \
            any(old_p2.get(n2) != d for n2, d in prereg2.pins().items()):
        return prereg2.refuse("the existing sets' clips differ from their committed pins")
    head = prereg2.git("rev-parse", "--short", "HEAD")
    commits = {"b3": prereg2.git("rev-parse", "--short", BASE), "ml3": head}
    bins = {}
    for b, commit in commits.items():
        dst = ROOT / "build-qnx" / f"po-{b}"
        brc, bout = build_at(commit, dst)
        if brc != 0:
            print(bout[-2000:])
            return prereg2.refuse(f"the QNX build of {b} at {commit} failed rc={brc}")
        bins[b] = dst
    if prereg2.git("rev-parse", "--short", "HEAD") != head or harness.code_state() != "clean":
        return prereg2.refuse("HEAD or the code changed during the build")
    out_dir.mkdir(parents=True, exist_ok=True)
    gdirs = {"alarms": f"/tmp/po/ml3-alarms-{head}", "sirens": f"/tmp/po/ml3-sirens-{head}",
             "old_mixed": f"/tmp/po/ml3-oldmixed-{head}"}
    blocks = {name: clip_blocks(CLIPDIR / kind / name) for kind in PINS for name in pins(kind)}
    blocks.update({name: clip_blocks(OLD_P2 / name) for name in prereg2.pins()})
    hdr = [f"# lane PO-ML3 counted sets under {AMENDMENT}, {SECTION[3:]} "
           f"(committed {prereg2.git('log', '--format=%h', '-1', '--', AMENDMENT)})",
           f"# started: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}",
           f"# builds: b3 = {commits['b3']} (build 3), ml3 = {commits['ml3']} (code under test "
           f"{harness.code_state()}); QNX binaries built from each commit's git archive just before the runs",
           *harness.qemu_header().splitlines(), f"# label: {LABEL}",
           "# guest folders: " + " ".join(f"{k}={v}" for k, v in gdirs.items()) + " software=/tmp/po/prereg2",
           "# plan (each entry for b3, then ml3): " + ", ".join(f"{s} {c} run {k}" for s, c, k in PLAN)]
    for b in BUILDS:
        hdr += [f"# binary {b}/{x} sha256 {hashlib.sha256((bins[b] / x).read_bytes()).hexdigest()}" for x in prereg2.BINS]
    hdr += [f"# script {s} sha256 {hashlib.sha256((ROOT / 'tests' / 'target' / s).read_bytes()).hexdigest()}"
            for s in SCRIPTS]
    hdr += [f"# clip {kind}/{name} sha256 {d}" for kind in PINS for name, d in sorted(made[kind].items())]
    hdr += [f"# clip-blocks {name} {b2}" for name, b2 in sorted(blocks.items())]
    print("\n".join(hdr), flush=True)
    harness.guest("run", "mkdir -p /tmp/po/bin /tmp/po/bin-b3 /tmp/po/bin-ml3 /tmp/po/tests /tmp/po/prereg2 "
                         f"/tmp/po/log {' '.join(gdirs.values())}; echo ok")
    items = [(bins[b] / x, f"/tmp/po/bin-{b}/{x}", True) for b in BUILDS for x in prereg2.BINS]
    items += [(ROOT / "tests" / "target" / s, f"/tmp/po/tests/{s}", False) for s in SCRIPTS]
    items += [(PINS["alarms"], f"{gdirs['alarms']}/clips.sha256", False),
              (PINS["sirens"], f"{gdirs['sirens']}/clips.sha256", False),
              (prereg_ml.PINS, f"{gdirs['old_mixed']}/clips.sha256", False)]
    items += [(CLIPDIR / "alarms" / x, f"{gdirs['alarms']}/{x}", False) for x in sorted(made["alarms"])]
    items += [(CLIPDIR / "sirens" / x, f"{gdirs['sirens']}/{x}", False) for x in sorted(made["sirens"])]
    items += [(OLD_ML / x, f"{gdirs['old_mixed']}/{x}", False) for x in sorted(prereg_ml.pins())]
    items += [(OLD_P2 / x, f"/tmp/po/prereg2/{x}", False) for x in sorted(prereg2.pins())]
    for src, dst, exe in items:
        rc, out = harness.guest("push", str(src), dst, *(["--exec"] if exe else []))
        if rc != 0:
            print(out)
            return prereg2.refuse(f"push of {src.name} failed rc={rc}")
    print(f"pushed {len(items)} files (each hash checked by tools/guest.py)", flush=True)
    want = {b: {x: hashlib.sha256((bins[b] / x).read_bytes()).hexdigest() for x in prereg2.BINS} for b in BUILDS}
    rows: list[dict] = []
    for set_name, cond, k in PLAN:
        for b in BUILDS:
            # The pass's build into /tmp/po/bin (only the programs the scripts start), each checked by hash.
            names = " ".join(prereg2.BINS)
            sel = (f"cd /tmp/po/bin-{b} && cp {names} /tmp/po/bin/ && cd /tmp/po/bin && python3 -c \"import hashlib,sys;"
                   "[print('BIN_SHA256',n,hashlib.sha256(open(n,'rb').read()).hexdigest()) for n in sys.argv[1:]]\" "
                   f"{names}")
            rc, out = harness.guest("run", sel)
            got = dict(re.findall(r"^BIN_SHA256 (\S+) ([0-9a-f]{64})\s*$", out, re.M))
            if rc != 0 or got != want[b]:
                print(out)
                return prereg2.refuse(f"could not put build {b} in /tmp/po/bin (rc={rc})")
            if set_name in ("alarms", "alone"):
                d = gdirs["alarms" if set_name == "alarms" else "sirens"]
                cmd = f"sh /tmp/po/tests/prereg_ml3_run.sh {cond} {k} {d} {set_name}"
            elif set_name in ("sirens", "old_mixed"):
                cmd = f"sh /tmp/po/tests/prereg_ml_run.sh {cond} {gdirs[set_name]}"
            else:
                cmd = f"sh /tmp/po/tests/prereg2_run.sh {cond} {k}"
            rc, out = harness.guest("run", "--timeout", "3000", cmd, timeout=3000)
            out = harness.redact(out)
            with (out_dir / "raw.log").open("a") as f:  # each pass is kept as soon as it ends
                f.write(f"===== {b} {set_name} {cond} run {k} rc={rc} listener={got['listener']}\n{out}\n")
            rs = score_pass(set_name, cond, k, rc, out, gdirs, blocks)
            for r in rs:
                r["build"] = b
            rows += rs
            print(f"{b} {set_name} {cond} run {k}: rc={rc} cases={len(rs)} "
                  f"valid={sum(1 for r in rs if r['valid'] == '1')}", flush=True)
    return finish(out_dir, rows, hdr)


def finish(out_dir: Path, rows: list[dict], hdr: list[str]) -> int:
    with open(out_dir / "runs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})
    code, rule = verdict(rows)
    lines = summarize(rows) + rule
    (out_dir / "summary.txt").write_text("\n".join(lines) + "\n")
    (out_dir / "harness.log").write_text("\n".join(hdr + [""] + lines + [f"# ended: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}"]) + "\n")
    print("\n".join(lines))
    return code


def rescore(out_dir: Path) -> int:
    head = (out_dir / "harness.log").read_text() if (out_dir / "harness.log").exists() else ""
    gline = prereg2.field(head, r"^# guest folders: (.*)$") or ""
    gdirs = dict(re.findall(r"(\w+)=(\S+)", gline))
    blocks = {name: int(b) for name, b in re.findall(r"^# clip-blocks (\S+) (\d+)\s*$", head, re.M)}
    if not gdirs or not blocks:
        return prereg2.refuse("harness.log does not record this run's guest folders and clip lengths")
    raw = (out_dir / "raw.log").read_text()
    rows = []
    for m in re.finditer(r"^===== (\S+) (\S+) (\S+) run (\d+) rc=(\d+) listener=\S+\n(.*?)(?=^===== |\Z)",
                         raw, re.M | re.S):
        rs = score_pass(m.group(2), m.group(3), int(m.group(4)), int(m.group(5)), m.group(6), gdirs, blocks)
        for r in rs:
            r["build"] = m.group(1)
        rows += rs
    code, rule = verdict(rows)
    print("\n".join(summarize(rows) + rule))
    return code


def main(argv: list[str]) -> int:
    if argv[:1] == ["make"]:
        for kind, clips in make().items():
            for name, digest in sorted(clips.items()):
                print(f"{digest}  {kind}/{name}")
        return 0
    if argv[:1] == ["pin"]:
        made = make()
        for kind, path in PINS.items():
            path.write_text("".join(f"{d}  {name}\n" for name, d in sorted(made[kind].items())))
            print(path.read_text(), end="")
        return 0
    if argv[:1] == ["run"]:
        out = ROOT / (argv[2] if len(argv) == 3 and argv[1] == "--out" else "evidence/prereg-2026-12-12-ml3/guest")
        return run(out)
    if argv[:1] == ["rescore"] and len(argv) == 2:
        return rescore(ROOT / argv[1])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
