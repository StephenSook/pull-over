#!/usr/bin/env python3
"""Counted runs under the PREREG amendment of 2026-12-11 (docs/PREREG-AMENDMENT-2026-12-11.md).

  python3 -I tests/target/prereg2.py make [clip ...] build the clips into .private/prereg2/, print SHA-256
  python3 -I tests/target/prereg2.py pin             write tests/target/prereg2_clips.sha256 (once, then commit)
  python3 -I tests/target/prereg2.py run [--out D] [--amendment docs/PREREG-AMENDMENT-....md]
                                                     the counted runs: 4 conditions x 5 runs, fixed order
  python3 -I tests/target/prereg2.py rescore D [--legacy]
                                                    score D/raw.log again (same scorer, no guest);
                                                    a batch whose harness.log records no clip
                                                    lengths (made before lane PO-ML2) needs --legacy
  python3 -I tests/target/prereg2.py audit D         check the evidence behind each case (prints, counts nothing)

`run` refuses unless the amendment and the pins are committed and unchanged, the code under
test is clean, every clip matches its pin and the output folder is new. The amendment is this
file's (2026-12-11) unless --amendment names a later one. It builds the QNX binaries from this
checkout's committed tree (copied into the qnx-dev container, so a worktree builds its own
code), pushes them, the scripts and the clips, runs
tests/target/prereg2_run.sh for each condition and run (each run's raw output is appended to
raw.log as it finishes), and scores every run here with one scorer (`score()`), writing
runs.csv, summary.txt and harness.log. Counts only; ages are redacted (QNX licence 4.6(i)).

Clips (all 16 kHz mono PCM16, made from gitignored data in ml/data/; never committed):
  song40.wav        first 40 s of our song city-lights-siren_take1 (as in the first counted runs)
  siren-lead.wav    32 blocks of silence, then siren_alone__sound_668 (as in the first counted runs)
  siren-long.wav    32 blocks of silence, then siren_alone__sound_668 three times
  baked.wav         siren-lead.wav plus the same length of our song late-drive_take1 from 0 s,
                    added sample by sample (unity gain, clipped to 16 bits)
  car-alarm-a.wav   Freesound 733086 (itinerantmonk108, "a car alarm changing pitch", CC0)
  car-alarm-b.wav   Freesound 523685 (vero.marengere, "car alarm system during rainfall", CC0)

Scoring (the amendment's definitions): a raise is a listener transition into SIREN from any
state other than CLEARING, at the block seq the listener logged. Offsets are blocks from the
labelled onset (the clip's first block + 32). hit: a raise at offset 0 to 8. near: a raise at
-8 to -1 (neither a hit nor a false alarm, as in the first runs). early: a raise before -8 (a
false alarm). A case whose inputs did not happen as specified is "err", never a pass.
"""
from __future__ import annotations

import csv
import hashlib
import re
import subprocess
import sys
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import run as harness  # noqa: E402

DATA = harness.DATA
CLIPDIR = ROOT / ".private" / "prereg2"
PINS = ROOT / "tests" / "target" / "prereg2_clips.sha256"
DEFAULT_AMENDMENT = "docs/PREREG-AMENDMENT-2026-12-11.md"
AMENDMENT = DEFAULT_AMENDMENT
CONDITIONS = ["normal", "AI-off", "REFGATE=0", "AI-off+REFGATE=0"]
SETTINGS = {"normal": ("1", "1"), "AI-off": ("1", "0"), "REFGATE=0": ("0", "1"), "AI-off+REFGATE=0": ("0", "0")}
RUNS = 5
LEAD_BLOCKS = 32
K = 8
BLOCK = 1024
SIREN = DATA / "mixes" / "heldout" / "siren_alone__sound_668.wav"
CITY = DATA / "clean" / "own-music" / "city-lights-siren_take1.wav"
LATE = DATA / "clean" / "own-music" / "late-drive_take1.wav"
CAR_A = DATA / "raw" / "car-alarm" / "freesound-733086-hq.mp3"
CAR_B = DATA / "raw" / "car-alarm" / "freesound-523685-hq.mp3"
BINS = ["po_shm_init", "pullover", "listener", "mic", "classifier", "tunes", "pullctl", "po_floodgen"]
SCRIPTS = ["lib.sh", "prereg2_run.sh", "prereg2_cut.py"]
FIELDS = ["cond", "run", "guest_rc", "run_valid", "invalid_why",
          "c1_hit", "c1_near", "c1_early", "c1_lead", "c2_false_alarms",
          "c3_hit", "c3_near", "c3_early", "c3_lead",
          "r1_hit", "r1_near", "r1_early", "r1_lead", "r1_ref_lost",
          "r2_up", "r2_kill_at", "r2_ref_lost", "r2_dropped", "r2_final",
          "ca_false_alarms", "cb_false_alarms", "blocks", "late", "dropped"]
CASES = {"c1": ["c1_hit", "c1_near", "c1_early", "c1_lead"], "c2": ["c2_false_alarms"],
         "c3": ["c3_hit", "c3_near", "c3_early", "c3_lead"],
         "r1": ["r1_hit", "r1_near", "r1_early", "r1_lead", "r1_ref_lost"],
         "r2": ["r2_up", "r2_kill_at", "r2_ref_lost", "r2_dropped", "r2_final"],
         "ca": ["ca_false_alarms"], "cb": ["cb_false_alarms"]}
LABEL = ("QNX 8.0 (our image on the 805r1 quickstart) in QEMU under TCG, 4 vCPU, 4 GB, on a MacBook Pro M5 Pro "
         "shared with other work; recorded audio (REPLAY, MIXED); counts only")


def pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as r:
        if (r.getnchannels(), r.getsampwidth(), r.getframerate()) != (1, 2, 16000):
            raise SystemExit(f"{path.name}: need 16 kHz mono PCM16")
        return r.readframes(r.getnframes())


def write(path: Path, data: bytes) -> None:
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(data)


def add(a: bytes, b: bytes) -> bytes:
    import array

    x, y = array.array("h", a), array.array("h", b[: len(a)])
    if sys.byteorder == "big":
        x.byteswap()
        y.byteswap()
    out = array.array("h", (max(-32768, min(32767, p + q)) for p, q in zip(x, y)))
    out.extend(x[len(y):])
    if sys.byteorder == "big":
        out.byteswap()
    return out.tobytes()


def decode(src: Path) -> bytes:
    """An MP3 to 16 kHz mono PCM16 with ffmpeg (deterministic for one ffmpeg build)."""
    p = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", "16000",
                        "-f", "s16le", "-"], capture_output=True, check=True)
    return p.stdout


def make(names: list[str] | None = None) -> dict[str, str]:
    """Builds the clips (all of them, or only `names`, which read only their own sources)."""
    CLIPDIR.mkdir(parents=True, exist_ok=True)
    silence = bytes(2 * LEAD_BLOCKS * BLOCK)
    clips = {
        "song40.wav": lambda: pcm(CITY)[: 2 * 40 * 16000],
        "siren-lead.wav": lambda: silence + pcm(SIREN),
        "siren-long.wav": lambda: silence + pcm(SIREN) * 3,
        "baked.wav": lambda: add(silence + pcm(SIREN), pcm(LATE)),
        "car-alarm-a.wav": lambda: decode(CAR_A),
        "car-alarm-b.wav": lambda: decode(CAR_B),
    }
    out = {}
    for name in names or clips:
        write(CLIPDIR / name, clips[name]())
        out[name] = hashlib.sha256((CLIPDIR / name).read_bytes()).hexdigest()
    return out


def pins() -> dict[str, str]:
    return {name: digest for digest, name in (line.split() for line in PINS.read_text().splitlines() if line.strip())}


def git(*args: str) -> str:
    """git's output; a git that fails stops the harness (an empty answer is never taken for "nothing")."""
    p = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit(f"prereg2: git {' '.join(args)} failed rc={p.returncode}: {p.stderr.strip()[:300]}")
    return p.stdout.strip()


# The clip each replayed case must play (tests/target/prereg2_run.sh).
CASE_CLIP = {"c1": "siren-lead.wav", "c3": "siren-lead.wav", "r1": "baked.wav", "r2": "siren-long.wav",
             "ca": "car-alarm-a.wav", "cb": "car-alarm-b.wav"}


# ---- scoring (host side, one function for every run) ----

TRANS = re.compile(r"^seq=(\d+) ([A-Z_]+) -> ([A-Z_]+)\b")
NOBLOCK = re.compile(r"no block for .*?: ([A-Z_]+) -> ([A-Z_]+)")
DROP_TO = {"LISTENING", "INCONCLUSIVE", "NO_SOUND"}


DEATH = re.compile(r"stereo \(tunes\) pid=(\d+) died")


def transitions(lines: list[str]) -> list[tuple[int, str, str, str]]:
    """(seq, from, to, kind) in log order. A "no block" change and a stereo death carry no seq
    in the log. A "no block" change gets the seq of the next change with a seq (kind noblock;
    -1 when none follows): it happened before that block. A death gets the seq of the change
    before it and the dead pid in place of "from" (kind death)."""
    out: list[tuple[int, str, str, str]] = []
    last = -1
    for line in lines:
        m = TRANS.match(line)
        if m:
            last = int(m.group(1))
            out.append((last, m.group(2), m.group(3), "seq"))
            continue
        m = NOBLOCK.search(line)
        if m:
            out.append((-1, m.group(1), m.group(2), "noblock"))
            continue
        m = DEATH.search(line)
        if m:
            out.append((last, m.group(1), "", "death"))
    nxt = -1
    for i in range(len(out) - 1, -1, -1):
        seq, frm, to, kind = out[i]
        if kind == "seq":
            nxt = seq
        elif kind == "noblock":
            out[i] = (nxt, frm, to, kind)
    return out


def raises_in(tr: list[tuple[int, str, str, str]], lo: int, hi: int) -> list[int]:
    return [seq for seq, frm, to, kind in tr if kind == "seq" and lo <= seq <= hi and to == "SIREN"
            and frm not in ("CLEARING", "SIREN")]


def onset_fields(raises: list[int], onset: int) -> dict[str, str]:
    offs = [r - onset for r in raises]
    near_or_after = [o for o in offs if o >= -K]
    return {"hit": str(int(any(0 <= o <= K for o in offs))), "near": str(int(any(-K <= o < 0 for o in offs))),
            "early": str(sum(1 for o in offs if o < -K)), "lead": str(min(near_or_after)) if near_or_after else "none"}


def field(text: str, pattern: str) -> str | None:
    m = re.search(pattern, text, re.M)
    return m.group(1) if m else None


def sections(raw: str) -> dict[str, str]:
    """Each '== case <name> ...' block (both c2 markers go to c2), plus 'head' and 'trans'."""
    out = {"head": ""}
    cur = "head"
    for line in raw.splitlines():
        m = re.match(r"^== case (\w+)", line)
        if m:
            cur = m.group(1)
        elif line.startswith("== listener transitions"):
            cur = "trans"
        elif line.startswith("== end"):
            cur = "tail"
        out[cur] = out.get(cur, "") + line + "\n"
    return out


def replay_window(text: str) -> tuple[int, int] | None:
    m = re.search(r"^replay \S+ source=\S+ first_seq=(\d+) blocks=(\d+)", text, re.M)
    if not m:
        return None
    first, blocks = int(m.group(1)), int(m.group(2))
    return first, first + blocks - 1


def tunes_ok(raw: str, case: str) -> bool:
    m = re.search(rf"^TUNES case={case} songs1=(\d+) pid=(\d+)\s*$", raw, re.M)
    return bool(m) and int(m.group(1)) >= 1


def cut_info(text: str) -> dict:
    info = {"trigger": field(text, r"^TRIGGER seq=(\d+)"), "kill_rc": field(text, r"^KILL pid=\d+ rc=(\d+)"),
            "pid": field(text, r"^KILL pid=(\d+) "), "gone": field(text, r"^GONE seq=(\d+)")}
    info["lost_seqs"] = [int(s) for s in re.findall(r"^S seq=(\d+) state=\S+ ref=LOST ", text, re.M)]
    return info


TR_SOURCE = re.compile(r"^seq=(\d+) .*\bsource=(\S+)", re.M)


def score(raw: str, cond: str, blocks: dict[str, int] | None = None) -> dict[str, str]:
    """`blocks`: each clip's length in blocks (from the pinned clips); when given, a replay of
    another length is no result. Earlier batches recorded none and are read without it."""
    sec = sections(raw)
    row: dict[str, str] = {}
    why = []
    want_gate, want_ai = SETTINGS[cond]
    lis = field(sec["head"], r"^LISTENER (.*)$") or ""
    if f"refgate={want_gate}" not in lis or f" ai={want_ai}" not in lis:
        why.append("listener settings")
    if field(raw, r"^LOAD_START (\d)") != "1" or field(raw, r"^LOAD_END (\d)") != "1":
        why.append("load not held")
    c0 = re.search(r"^COUNTERS_START (\d+) (\d+) (\d+)\s*$", raw, re.M)
    c1 = re.search(r"^COUNTERS_END (\d+) (\d+) (\d+)\s*$", raw, re.M)
    if c0 and c1 and all(int(b) >= int(a) for a, b in zip(c0.groups(), c1.groups())):
        row.update(blocks=str(int(c1.group(1)) - int(c0.group(1))), late=str(int(c1.group(2)) - int(c0.group(2))),
                   dropped=str(int(c1.group(3)) - int(c0.group(3))))
    else:
        row.update(blocks="err", late="err", dropped="err")
        why.append("counters")
    tr = transitions(sec.get("trans", "").splitlines())
    if not tr:
        why.append("no listener transitions")
    gate_on = want_gate == "1"

    tr_src = [(int(a), b) for a, b in TR_SOURCE.findall(sec.get("trans", ""))]

    def replay_case(name: str, mixed: bool, until: int | None = None) -> tuple[int, int] | None:
        """The case's replay window, or None when its input did not happen as specified: its own
        clip, of that clip's length, played to its last block, every replay event and every
        listener change inside it of the expected source (MIXED with the song mixed in). For a
        case that stops the stereo (`until`: the block it is stopped at) only those up to it."""
        text = sec.get(name, "")
        win = replay_window(text)
        if win is None or "replay verdict" not in text or not tunes_ok(raw, {"cb": "ca"}.get(name, name)):
            return None
        if field(text, r"^replay (\S+) source=") != f"/tmp/po/prereg2/{CASE_CLIP[name]}":
            return None
        if blocks is not None and win[1] - win[0] + 1 != blocks.get(CASE_CLIP[name]):
            return None
        want = "MIXED" if mixed else "REPLAY"
        last = win[1] if until is None else min(win[1], until)
        events = [(int(a), b) for a, b in re.findall(
            r"^event seq=(\d+) state=\S+ pattern=\S+ ref=\S+ source=(\S+)", text, re.M)]
        if not any(seq <= last for seq, _ in events) or any(src != want for seq, src in events if seq <= last):
            return None
        inside = [src for seq, src in tr_src if win[0] <= seq <= last]
        if not inside or any(src != want for src in inside):
            return None  # no listener line inside the replay is no evidence, not a miss
        # The replay's own last line, unless the stereo was stopped in it (then the source moves on).
        if until is None and field(text, r"^replay final .*?\bsource=(\S+)") != want:
            return None
        return win

    for name, mixed in (("c1", False), ("c3", True)):
        win = replay_case(name, mixed)
        if win is None:
            row.update({f: "err" for f in CASES[name]})
            continue
        f = onset_fields(raises_in(tr, win[0], win[1]), win[0] + LEAD_BLOCKS)
        row.update({f"{name}_{k}": v for k, v in f.items()})

    c2 = sec.get("c2", "")
    lo, hi = field(c2, r"from=(\d+)"), field(c2, r"to=(\d+)")
    samples = field(c2, r"^watch done samples=(\d+)")
    mixed = {seq for seq, src in tr_src if src == "MIXED"}
    ok = (field(c2, r"source_rc=(\d+)") == "0" and field(c2, r"^watch_rc=(\d+)") == "0" and lo and hi
          and int(hi) > int(lo)
          and any(kind == "seq" and int(lo) < seq <= int(hi) and seq in mixed and to in ("LISTENING", "SIREN")
                  for seq, _, to, kind in tr)
          and samples and int(samples) > 0 and int(field(c2, r"^watch_lines_mixed=(\d+)") or 0) > 0
          and tunes_ok(raw, "c2"))
    row["c2_false_alarms"] = str(len(raises_in(tr, int(lo) + 1, int(hi)))) if ok else "err"

    for name, mixed in (("r1", False), ("r2", True)):
        text = sec.get(name, "")
        cut = cut_info(text)
        win = replay_case(name, mixed, int(cut["trigger"]) if cut["trigger"] else None)
        if win is None or cut["kill_rc"] not in (None, "0"):
            row.update({f: "err" for f in CASES[name]})
            continue
        onset = win[0] + LEAD_BLOCKS
        trig = int(cut["trigger"]) if cut["trigger"] else None
        lost = "n/a"
        if gate_on and trig is not None:
            lost = str(int(any(trig < s <= win[1] for s in cut["lost_seqs"]) or
                           any(kind == "death" and pid == cut["pid"] and seq <= win[1] for seq, pid, _, kind in tr)))
        if name == "r1":
            if trig is None or trig >= onset or cut["gone"] is None:
                row.update({f: "err" for f in CASES[name]})
                continue
            f = onset_fields(raises_in(tr, win[0], win[1]), onset)
            row.update({f"r1_{k}": v for k, v in f.items()})
            row["r1_ref_lost"] = lost
        else:
            if trig is None:
                row.update(r2_up="0", r2_kill_at="n/a", r2_ref_lost="n/a", r2_dropped="n/a", r2_final="n/a")
                continue
            if cut["gone"] is None:
                row.update({f: "err" for f in CASES[name]})
                continue
            drops = sum(1 for seq, frm, to, kind in tr if kind in ("seq", "noblock") and trig <= seq <= win[1]
                        and to in DROP_TO and frm in ("SIREN", "CLEARING"))
            state = "SIREN"
            for seq, frm, to, kind in tr:
                if kind in ("seq", "noblock") and trig < seq <= win[1]:
                    state = to
            row.update(r2_up="1", r2_kill_at=str(trig - onset), r2_ref_lost=lost, r2_dropped=str(drops),
                       r2_final=state)

    for name in ("ca", "cb"):
        win = replay_case(name, False)
        row[f"{name}_false_alarms"] = "err" if win is None else str(len(raises_in(tr, win[0], win[1])))

    if why:
        row.update({f: "err" for fs in CASES.values() for f in fs})
    row["run_valid"] = "0" if why else "1"
    row["invalid_why"] = ";".join(why)
    return row


def summarize(rows: list[dict[str, str]]) -> list[str]:
    lines = [f"# {LABEL}",
             "# per condition: totals over valid case results; err = a case whose input did not happen as specified",
             "# hits count runs with a raise 0 to 8 blocks after the onset; near counts raises 1 to 8 blocks before it"]
    for cond in CONDITIONS:
        rs = [r for r in rows if r.get("cond") == cond]
        parts = [f"{cond}: runs={len(rs)} valid_runs={sum(1 for r in rs if r.get('run_valid') == '1')}"]
        for key in [f for fs in CASES.values() for f in fs] + ["blocks", "late", "dropped"]:
            vals = [r.get(key, "err") for r in rs]
            nums = [int(v) for v in vals if re.fullmatch(r"-?\d+", v) and not key.endswith(("_lead", "_kill_at"))]
            errs = sum(1 for v in vals if v == "err")
            if key.endswith(("_lead", "_kill_at", "_final")):
                parts.append(f"{key}=[{','.join(vals)}]")
            else:
                na = sum(1 for v in vals if v == "n/a")
                parts.append(f"{key}={sum(nums)}" + (f"(err {errs})" if errs else "") + (f"(n/a {na})" if na else ""))
        lines.append(" ".join(parts))
    return lines


def refuse(why: str) -> int:
    print(f"prereg2: refused: {why}")
    return 2


def preflight() -> str | None:
    """Why a counted run may not start, or None. Shared with tests/target/live_counted.py."""
    for path in (AMENDMENT, str(PINS.relative_to(ROOT))):
        if not git("log", "--format=%h", "-1", "--", path):
            return f"{path} is not committed"
        if git("status", "--porcelain", "--", path):
            return f"{path} differs from its commit"
    if harness.code_state() != "clean":
        return "the code under test is not clean"
    if AMENDMENT != DEFAULT_AMENDMENT and git("diff", "--name-only", git("log", "--format=%H", "-1", "--", AMENDMENT),
                                             "HEAD", "--", "src", "Makefile.qnx", "ml/export", "config"):
        return f"the code differs from the commit {AMENDMENT} was committed in"
    return None


def set_amendment(path: str) -> None:
    """Counted runs under a later amendment (its file is checked by preflight() and named in
    every header)."""
    global AMENDMENT
    AMENDMENT = path


def build() -> tuple[int, str]:
    """The QNX binaries from this checkout, built in the qnx-dev container into build-qnx/po.
    The commit's own tree (git archive of HEAD, never the working files, so an edit made while
    the build runs cannot reach it) is unpacked into a folder of the container named for this
    checkout and built there; the container's own mount of the main checkout is not used, so a
    worktree builds its own code. The commit it built is returned in the output's first line."""
    import shutil

    tag = hashlib.sha256(str(ROOT).encode()).hexdigest()[:12]
    cdir = f"/tmp/po-build-{tag}"
    commit = git("rev-parse", "HEAD")
    tar = subprocess.Popen(["git", "-C", str(ROOT), "archive", "--format=tar", commit], stdout=subprocess.PIPE)
    p = subprocess.Popen(["docker", "exec", "-i", "qnx-dev", "bash", "-c",
                          f"rm -rf {cdir} && mkdir -p {cdir} && tar -C {cdir} -xf - && "
                          f"source ~/qnx800/qnxsdp-env.sh > /dev/null && make -C {cdir} -f Makefile.qnx -j8"],
                         stdin=tar.stdout, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    tar.stdout.close()
    out, _ = p.communicate(timeout=1800)
    out = f"built commit {commit}\n{out}"
    trc = tar.wait()
    if trc != 0 or p.returncode != 0:
        return (p.returncode or trc), out
    dst = ROOT / "build-qnx" / "po"
    shutil.rmtree(dst, ignore_errors=True)
    dst.parent.mkdir(parents=True, exist_ok=True)
    cp = subprocess.run(["docker", "cp", f"qnx-dev:{cdir}/build-qnx/po", str(dst)], capture_output=True, text=True)
    return cp.returncode, out + cp.stdout + cp.stderr


def run(out_dir: Path) -> int:
    why = preflight()
    if why:
        return refuse(why)
    if out_dir.exists() and any(out_dir.iterdir()):
        return refuse(f"{out_dir.relative_to(ROOT)} already holds files; counted runs go to a new folder")
    made, pinned = make(), pins()
    if made != pinned:
        bad = sorted(n for n in set(made) | set(pinned) if made.get(n) != pinned.get(n))
        return refuse(f"clips differ from their pins: {bad}")
    head = git("rev-parse", "--short", "HEAD")
    brc, bout = build()
    if brc != 0:
        print(bout[-2000:])
        return refuse(f"the QNX build at {head} failed rc={brc}")
    if git("rev-parse", "--short", "HEAD") != head or harness.code_state() != "clean":
        return refuse("HEAD or the code changed during the build")
    bins = ROOT / "build-qnx" / "po"
    out_dir.mkdir(parents=True, exist_ok=True)
    load = lambda: subprocess.run(["sysctl", "-n", "vm.loadavg"], capture_output=True, text=True).stdout.strip()  # noqa: E731
    hdr = [f"# counted runs under {AMENDMENT} (committed {git('log', '--format=%h', '-1', '--', AMENDMENT)})",
           f"# started: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}",
           f"# commit: {head} (code under test {harness.code_state()}); QNX binaries built from it just before the runs",
           *harness.qemu_header().splitlines(), f"# Mac load average at start (other work shares this Mac): {load()}",
           f"# label: {LABEL}"]
    hdr += [f"# binary {b} sha256 {hashlib.sha256((bins / b).read_bytes()).hexdigest()}" for b in BINS]
    hdr += [f"# script {n} sha256 {hashlib.sha256((ROOT / 'tests' / 'target' / n).read_bytes()).hexdigest()}"
            for n in SCRIPTS]
    hdr += [f"# clip {n} sha256 {d}" for n, d in sorted(made.items())]
    blocks = {n: clip_blocks(CLIPDIR / n) for n in sorted(made)}
    hdr += [f"# clip-blocks {n} {b}" for n, b in blocks.items()]
    print("\n".join(hdr))
    rc, out = harness.guest("run", "mkdir -p /tmp/po/bin /tmp/po/tests /tmp/po/prereg2 /tmp/po/log; echo ok")
    items = [(bins / b, f"/tmp/po/bin/{b}", True) for b in BINS]
    items += [(ROOT / "tests" / "target" / n, f"/tmp/po/tests/{n}", False) for n in SCRIPTS]
    items += [(CLIPDIR / n, f"/tmp/po/prereg2/{n}", False) for n in sorted(made)]
    for src, dst, exe in items:
        rc, out = harness.guest("push", str(src), dst, *(["--exec"] if exe else []))
        if rc != 0:
            print(out)
            return refuse(f"push of {src.name} failed rc={rc}")
    print(f"pushed {len(items)} files (each hash checked by tools/guest.py)")
    raw_path = out_dir / "raw.log"
    rows = []
    for cond in CONDITIONS:
        for k in range(1, RUNS + 1):
            rc, out = harness.guest("run", "--timeout", "900", f"sh /tmp/po/tests/prereg2_run.sh {cond} {k}", timeout=900)
            out = harness.redact(out)
            with raw_path.open("a") as f:  # each run is kept as soon as it ends
                f.write(f"===== {cond} run {k} rc={rc}\n{out}\n")
            rows.append(score_block(cond, k, rc, out, blocks))
            print(" ".join(f"{key}={rows[-1].get(key, '')}" for key in FIELDS), flush=True)
    return finish(out_dir, rows, hdr, load())


def clip_blocks(path: Path) -> int:
    """Blocks the replay of a clip takes (src/mic/main.cpp: its samples, rounded up to blocks)."""
    with wave.open(str(path), "rb") as w:
        return (w.getnframes() + BLOCK - 1) // BLOCK


def score_block(cond: str, k: int, rc: int, out: str, blocks: dict[str, int] | None = None) -> dict[str, str]:
    if not re.search(rf"^RUN cond={re.escape(cond)} run={k}\s*$", out, re.M) or "== end" not in out:
        row = {f: "err" for fs in CASES.values() for f in fs}
        row.update(run_valid="0", invalid_why="incomplete run", blocks="err", late="err", dropped="err")
    elif rc != 0:
        row = {f: "err" for fs in CASES.values() for f in fs}
        row.update(run_valid="0", invalid_why=f"guest rc {rc}", blocks="err", late="err", dropped="err")
    else:
        row = score(out, cond, blocks)
    row.update(cond=cond, run=str(k), guest_rc=str(rc))
    return row


def finish(out_dir: Path, rows: list[dict[str, str]], hdr: list[str], load_end: str) -> int:
    with open(out_dir / "runs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})
    lines = summarize(rows)
    (out_dir / "summary.txt").write_text("\n".join(lines) + "\n")
    code, line = verdict(rows)
    tail = [f"# ended: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}", f"# Mac load average at end: {load_end}", line]
    (out_dir / "harness.log").write_text("\n".join(hdr + [""] + lines + [""] + tail) + "\n")
    print("\n".join(lines + tail))
    return code


def verdict(rows: list[dict[str, str]]) -> tuple[int, str]:
    """0 only when every planned run was scored once and every case of every run has a result;
    a missing run, an invalid run or a case whose input did not happen (err) is never a pass.
    A detector miss is a result (hit=0), not an err."""
    planned = sorted((c, str(k)) for c in CONDITIONS for k in range(1, RUNS + 1))
    have = sorted((r.get("cond", ""), r.get("run", "")) for r in rows)
    valid = [r for r in rows if r.get("run_valid") == "1"]
    errs = sum(1 for r in valid for fs in CASES.values() for f in fs if r.get(f) == "err")
    whole = have == planned
    line = (f"# runs: {len(rows)} of {len(planned)} planned (each once: {'yes' if whole else 'NO'}); "
            f"valid: {len(valid)}; case results missing (err) in valid runs: {errs}")
    return (0 if whole and len(valid) == len(planned) and errs == 0 else 1), line


def rescore(out_dir: Path, legacy: bool = False) -> int:
    """Score a batch's raw.log again, with the clip lengths its harness.log recorded. A batch
    from before lane PO-ML2 recorded none: it is scored without that check only when asked
    (`legacy`), never because its harness.log is missing."""
    raw = (out_dir / "raw.log").read_text()
    head = (out_dir / "harness.log").read_text() if (out_dir / "harness.log").exists() else ""
    blocks = {n: int(b) for n, b in re.findall(r"^# clip-blocks (\S+) (\d+)$", head, re.M)} or None
    if blocks is None and not legacy:
        print("prereg2: refused: harness.log records no clip lengths (a batch from before lane PO-ML2: rescore --legacy)")
        return 2
    rows = []
    for m in re.finditer(r"^===== (\S+) run (\d+) rc=(\d+)\n(.*?)(?=^===== |\Z)", raw, re.M | re.S):
        rows.append(score_block(m.group(1), int(m.group(2)), int(m.group(3)), m.group(4), blocks))
    for r in rows:
        print(" ".join(f"{key}={r.get(key, '')}" for key in FIELDS))
    code, line = verdict(rows)
    print("\n".join(summarize(rows) + [line]))
    return code


def audit(out_dir: Path) -> int:
    """A check of the evidence behind each scored case, printed, never changing a count: the AI
    check's state at the case's start, and whether every listener line inside the case's
    window shows the source the case needs (MIXED for c3 and r2, REPLAY for c1, r1, ca, cb)."""
    raw = (out_dir / "raw.log").read_text()
    need = {"c1": "REPLAY", "c3": "MIXED", "r1": "REPLAY", "r2": "MIXED", "ca": "REPLAY", "cb": "REPLAY"}
    bad = 0
    for m in re.finditer(r"^===== (\S+) run (\d+) rc=(\d+)\n(.*?)(?=^===== |\Z)", raw, re.M | re.S):
        cond, k, text = m.group(1), m.group(2), m.group(4)
        sec = sections(text)
        want_ai = "ON" if SETTINGS[cond][1] == "1" else "OFF"
        lines = sec.get("trans", "")
        notes = []
        for case, src in need.items():
            win = replay_window(sec.get(case, ""))
            if win is None:
                notes.append(f"{case}:no-window")
                continue
            srcs = [s2 for seq, s2 in re.findall(r"^seq=(\d+) \S+ -> \S+ .*\bsource=([A-Z]+)", lines, re.M)
                    if win[0] <= int(seq) <= win[1]]
            if not srcs:
                notes.append(f"{case}:no-listener-line")
            elif any(x != src for x in srcs):
                notes.append(f"{case}:source{sorted(set(srcs))}")
            ai = field(sec.get(case, ""), r" ai=([A-Z]+)")
            if ai is not None and ai != want_ai:
                notes.append(f"{case}:ai={ai}")
        bad += bool(notes)
        print(f"{cond} run {k}: {'ok' if not notes else ' '.join(notes)}")
    print(f"runs with a note: {bad}")
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["make"]:
        if unknown := set(argv[1:]) - set(pins()):
            print(f"no such clip: {sorted(unknown)}")
            return 2
        for name, digest in sorted(make(argv[1:]).items()):
            print(f"{digest}  {name}")
        return 0
    if argv[:1] == ["pin"]:
        PINS.write_text("".join(f"{d}  {n}\n" for n, d in sorted(make().items())))
        print(PINS.read_text(), end="")
        return 0
    if argv[:1] == ["run"]:
        out = ROOT / "evidence" / "prereg-2026-12-11"
        opts = argv[1:]
        if len(opts) % 2 or any(k not in ("--out", "--amendment") for k in opts[::2]):
            print(__doc__)
            return 2
        for k, v in zip(opts[::2], opts[1::2]):
            if k == "--out":
                out = ROOT / v
            else:
                set_amendment(v)
        return run(out)
    if argv[:1] == ["rescore"] and len(argv) in (2, 3) and argv[2:] in ([], ["--legacy"]):
        return rescore(ROOT / argv[1], legacy=argv[2:] == ["--legacy"])
    if argv[:1] == ["audit"] and len(argv) == 2:
        return audit(ROOT / argv[1])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
