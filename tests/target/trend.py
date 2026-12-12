#!/usr/bin/env python3
"""Lane PO-TREND's runs on QNX (docs/PREREG-AMENDMENT-2026-12-12-trend.md).

  python3 -I tests/target/trend.py run <out dir> --sock <guest serial.sock>
  python3 -I tests/target/trend.py score <out dir>

`run` refuses unless the amendment is committed and unchanged, the code under test is clean,
every clip matches its pin and <out dir> is new. It builds the QNX binaries from `git archive`
of HEAD in the qnx-dev container (all, plus the mutant listener_trendleak), pushes them, the
scripts and the clips to the guest, and runs tests/target/trend_run.sh three times with the
same clips in the same order:
  on    PO_TREND=1; the bridge's state frames are read on the Mac the whole pass (frames.jsonl)
  off   PO_TREND=0
  leak  the planted mutant with PO_TREND=1 (the red run of the safety comparison)
Each pass's output is kept in raw-<mode>.log as soon as it ends (ages redacted).

`score` reads those logs only (no guest): each clip's state and trend on every block, from the
listener's own lines (block seq), scored with ml/trend/score.py on the held-out pass-bys and
the controls; the safety comparison (on against off: the same state changes at the same blocks
and the same side, on every clip; leak against off must differ on at least one clip, or the
comparison proved nothing); and the frames (no frame shows a trend word outside SIREN and
CLEARING). Writes clips.csv and summary.txt. Counts only, no timings (QNX licence 4.6(i)).
Prototype, not for real-world use.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import subprocess
import sys
import threading
import time
import urllib.request
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
sys.path.insert(0, str(ROOT / "ml" / "trend"))
import run as harness  # noqa: E402
import score as scorer  # noqa: E402

AMENDMENT = "docs/PREREG-AMENDMENT-2026-12-12-trend.md"
TREND_PINS = ROOT / "tests" / "target" / "trend_clips.sha256"
TREND_DIR = ROOT / "ml" / "data" / "trend" / "clips"
P2_PINS = ROOT / "tests" / "target" / "prereg2_clips.sha256"
P2_DIR = Path.home() / "dev" / "pull-over" / ".private" / "prereg2"
TRUTH = ROOT / "ml" / "trend" / "truth.csv"
BINS = ["po_shm_init", "pullover", "listener", "listener_trendleak", "mic", "pullctl", "bridge"]
SCRIPTS = ["lib.sh", "trend_run.sh"]
MODES = ["on", "off", "leak"]
CODE_PATHS = ["src", "tests/target", "ml/trend", "Makefile.qnx", "CMakeLists.txt", AMENDMENT]
BRIDGE_URL = "http://127.0.0.1:8092/state"  # guest po-b's 8080
LABEL = ("QNX 8.0 (the 805r1 quickstart image with our processes) in QEMU under TCG, 2 vCPU, 2 GB, on a MacBook "
         "Pro shared with other work; recorded audio (REPLAY); counts only")


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True).stdout.strip()


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pinned() -> dict[str, Path]:
    """name -> local file, every one checked against its pin. Order: held-out pass-bys,
    controls, dev pass-bys, then the 2026-12-11 set's clips not already in the trend set."""
    truth = {r["clip"]: r for r in csv.DictReader(TRUTH.open())}
    files: dict[str, Path] = {}
    for pins, folder in ((TREND_PINS, TREND_DIR), (P2_PINS, P2_DIR)):
        for line in pins.read_text().splitlines():
            digest, name = line.split()
            if name in files:
                continue
            p = folder / name
            if not p.exists() or sha(p) != digest:
                raise SystemExit(f"refused: {name} is missing or differs from {pins.name}")
            files[name] = p

    def rank(name: str) -> tuple[int, str]:
        r = truth.get(name)
        if r and r["kind"] == "pass-by" and r["split"] == "held-out":
            return (0, name)
        if r and r["kind"] != "pass-by":
            return (1, name)
        if r and r["kind"] == "pass-by":
            return (2, name)
        return (3, name)

    return {n: files[n] for n in sorted(files, key=rank)}


def blocks_of(path: Path) -> int:
    with wave.open(str(path), "rb") as w:
        return -(-w.getnframes() // 1024)


def guest(sock: str, *args: str, timeout: int = 600) -> tuple[int, str]:
    p = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "guest.py"), "--sock", sock, *args],
                       capture_output=True, text=True, timeout=timeout + 60)
    return p.returncode, p.stdout + p.stderr


def build() -> tuple[int, str, Path]:
    """git archive of HEAD, built in the qnx-dev container (all, plus the mutant)."""
    import shutil

    tag = hashlib.sha256(str(ROOT).encode()).hexdigest()[:12]
    cdir = f"/tmp/po-build-{tag}"
    commit = git("rev-parse", "HEAD")
    tar = subprocess.Popen(["git", "-C", str(ROOT), "archive", "--format=tar", commit], stdout=subprocess.PIPE)
    p = subprocess.Popen(["docker", "exec", "-i", "qnx-dev", "bash", "-c",
                          f"rm -rf {cdir} && mkdir -p {cdir} && tar -C {cdir} -xf - && "
                          f"source ~/qnx800/qnxsdp-env.sh > /dev/null && make -C {cdir} -f Makefile.qnx -j8 && "
                          f"make -C {cdir} -f Makefile.qnx build-qnx/po/listener_trendleak"],
                         stdin=tar.stdout, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    tar.stdout.close()
    out, _ = p.communicate(timeout=1800)
    if tar.wait() != 0 or p.returncode != 0:
        return (p.returncode or 1), out, Path()
    dst = ROOT / "build-qnx" / "po"
    shutil.rmtree(dst, ignore_errors=True)
    dst.parent.mkdir(parents=True, exist_ok=True)
    cp = subprocess.run(["docker", "cp", f"qnx-dev:{cdir}/build-qnx/po", str(dst)], capture_output=True, text=True)
    return cp.returncode, f"built commit {commit}\n{out}{cp.stdout}{cp.stderr}", dst


class Frames(threading.Thread):
    """The bridge's state frames on the Mac, as they arrive, numbered in order."""

    def __init__(self, path: Path):
        super().__init__(daemon=True)
        self.path, self.stop, self.count, self.errors = path, threading.Event(), 0, 0

    def run(self) -> None:
        with self.path.open("a") as f:
            while not self.stop.is_set():
                try:
                    with urllib.request.urlopen(BRIDGE_URL, timeout=5) as r:
                        for raw in r:
                            if self.stop.is_set():
                                return
                            line = raw.decode("utf-8", "replace").strip()
                            if line.startswith("data: "):
                                self.count += 1
                                obj = json.loads(line[6:])
                                obj.pop("since_ms", None)
                                obj.pop("age_ms", None)
                                f.write(json.dumps({"n": self.count, "frame": obj}) + "\n")
                                f.flush()
                except (OSError, ValueError):
                    self.errors += 1
                    time.sleep(1)


def preflight() -> str | None:
    if not (ROOT / AMENDMENT).exists():
        return f"{AMENDMENT} is missing"
    if not git("log", "--format=%h", "-1", "--", AMENDMENT):
        return f"{AMENDMENT} is not committed"
    if git("status", "--porcelain", "--", *CODE_PATHS):
        return "the code under test or the amendment has changes that are not committed"
    return None


def run(out_dir: Path, sock: str) -> int:
    why = preflight()
    if why:
        print(f"refused: {why}")
        return 2
    if out_dir.exists() and any(out_dir.iterdir()):
        print(f"refused: {out_dir} already holds files; runs go to a new folder")
        return 2
    clips = pinned()  # the console login comes from .private/guest.env (tools/guest.py reads it)
    head = git("rev-parse", "--short", "HEAD")
    brc, bout, bins = build()
    if brc != 0:
        print(bout[-3000:])
        print(f"refused: the QNX build at {head} failed rc={brc}")
        return 2
    if git("rev-parse", "--short", "HEAD") != head or git("status", "--porcelain", "--", *CODE_PATHS):
        print("refused: HEAD or the code changed during the build")
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    gdir = Path(sock).parent
    qemu = subprocess.run(["ps", "-o", "command=", "-p", (gdir / "qemu.pid").read_text().strip()],
                          capture_output=True, text=True).stdout.strip()
    kernel = qemu.split()[qemu.split().index("-kernel") + 1] if "-kernel" in qemu else ""
    hdr = [f"# runs under {AMENDMENT} (committed {git('log', '--format=%h', '-1', '--', AMENDMENT)})",
           f"# started: {time.strftime('%Y-%m-%d %H:%M %Z')}",
           f"# commit: {head}; QNX binaries built from it (git archive) just before the runs",
           f"# guest: {gdir.name}; qemu_cmd: {qemu}",
           f"# boot image: {kernel} sha256={sha(gdir / kernel) if kernel else 'unknown'}",
           f"# label: {LABEL}"]
    hdr += [f"# binary {b} sha256 {sha(bins / b)}" for b in BINS]
    hdr += [f"# script {n} sha256 {sha(ROOT / 'tests' / 'target' / n)}" for n in SCRIPTS]
    hdr += [f"# clip {n} sha256 {sha(p)} blocks {blocks_of(p)}" for n, p in clips.items()]
    (out_dir / "header.txt").write_text("\n".join(hdr) + "\n")
    print("\n".join(hdr[:6]), flush=True)
    rc, out = guest(sock, "run", "--", "mkdir -p /tmp/po/bin /tmp/po/tests /tmp/po/cfg /tmp/po/trend /tmp/po/log; echo ok")
    if rc != 0:
        print(out)
        return 2
    items = [(bins / b, f"/tmp/po/bin/{b}", True) for b in BINS]
    items += [(ROOT / "tests" / "target" / n, f"/tmp/po/tests/{n}", False) for n in SCRIPTS]
    items += [(ROOT / "config" / "secpol" / "slm-types.txt", "/tmp/po/cfg/slm-types.txt", False)]
    items += [(p, f"/tmp/po/trend/{n}", False) for n, p in clips.items()]
    for src, dst, exe in items:
        rc, out = guest(sock, "push", str(src), dst, *(["--exec"] if exe else []))
        if rc != 0:
            print(out)
            print(f"refused: push of {src.name} failed rc={rc}")
            return 2
    print(f"pushed {len(items)} files (each hash checked by tools/guest.py)", flush=True)
    names = " ".join(clips)
    seconds = sum(blocks_of(p) for p in clips.values()) * 1024 // 16000
    for mode in MODES:
        frames = Frames(out_dir / "frames.jsonl") if mode == "on" else None
        if frames:
            frames.start()
        timeout = seconds * 3 + 600
        rc, out = guest(sock, "run", "--timeout", str(timeout), "--", f"sh /tmp/po/tests/trend_run.sh {mode} {names}",
                        timeout=timeout)
        if frames:
            frames.stop.set()
            frames.join(timeout=10)
        out = harness.redact(out)
        (out_dir / f"raw-{mode}.log").write_text(f"===== mode {mode} guest_rc={rc}\n{out}\n")
        extra = f" frames={frames.count} frame_read_errors={frames.errors}" if frames else ""
        print(f"pass {mode} guest_rc={rc}{extra}", flush=True)
    return score(out_dir)


TR = re.compile(r"^seq=(\d+) (([A-Z_]+) -> ([A-Z_]+)\b.*)$")
TRD = re.compile(r"^seq=(\d+) trend=([a-z]+)$")


def clip_sections(raw: str) -> dict[str, str]:
    out = {}
    for m in re.finditer(r"^== clip (\S+)\n(.*?)^== end clip \1$", raw, re.M | re.S):
        out[m.group(1)] = m.group(2)
    return out


def per_block(text: str) -> dict:
    """The clip's replay header, side, and its own blocks' (state, trend), or a reason it is invalid."""
    m = re.search(r"^replay \S+ source=REPLAY first_seq=(\d+) blocks=(\d+)$", text, re.M)
    rc = re.search(r"^replay_rc=(\d+)$", text, re.M)
    side = re.search(r"^SIDE ([a-z]*)$", text, re.M)
    if not m or not rc:
        return {"invalid": "no replay header or rc"}
    first, n = int(m.group(1)), int(m.group(2))
    if rc.group(1) == "3":
        return {"invalid": "replay rc 3 (no audio reached the listener)"}
    changes: dict[int, tuple[str, str, str]] = {}
    trends: dict[int, str] = {}
    for line in text.splitlines():
        t = TR.match(line)
        if t and first <= int(t.group(1)) < first + n:
            changes[int(t.group(1)) - first] = (t.group(3), t.group(4), t.group(2))
        d = TRD.match(line)
        if d and first <= int(d.group(1)) < first + n:
            trends[int(d.group(1)) - first] = d.group(2)
    if not changes:
        return {"invalid": "no listener line inside the clip"}
    # Before the clip's first change the state is that change's "from" (the listener logs
    # every change it makes on a block; a change made with no block is not in these lines,
    # so a mismatch below makes the clip invalid rather than guessed).
    state, trend, blocks = changes[min(changes)][0], "unknown", []
    for k in range(n):
        if k in changes:
            if changes[k][0] != state:
                return {"invalid": f"block {k}: change from {changes[k][0]}, but the state was {state}"}
            state = changes[k][1]
        if k in trends:
            trend = trends[k]
        blocks.append((state, trend))
    # The whole logged line (state change, score, pattern, reference, hint, source) at its
    # block of the clip: the safety comparison needs these to be byte-identical.
    seq_changes = [f"{k} {line}" for k, (_, _, line) in sorted(changes.items())]
    return {"blocks": blocks, "changes": seq_changes, "side": side.group(1) if side else "", "n": n}


def score(out_dir: Path) -> int:
    truth = {r["clip"]: r for r in csv.DictReader(TRUTH.open())}
    raws = {mode: (out_dir / f"raw-{mode}.log").read_text() for mode in MODES if (out_dir / f"raw-{mode}.log").exists()}
    if set(raws) != set(MODES):
        print(f"missing raw logs: {sorted(set(MODES) - set(raws))}")
        return 2
    parsed = {mode: {c: per_block(t) for c, t in clip_sections(raw).items()} for mode, raw in raws.items()}
    names = list(parsed["on"])
    lines = [f"# scored {time.strftime('%Y-%m-%d %H:%M %Z')} from {out_dir.name}; counts only", ""]
    invalid = [(m, c, p["invalid"]) for m in MODES for c, p in parsed[m].items() if "invalid" in p]
    missing = [(m, c) for m in MODES for c in names if c not in parsed[m]]
    # Safety comparison.
    same = differ = leak_differ = 0
    rows = []
    for c in names:
        on, off, leak = parsed["on"].get(c, {}), parsed["off"].get(c, {}), parsed["leak"].get(c, {})
        ok = all("blocks" in x for x in (on, off))
        eq = ok and on["changes"] == off["changes"] and on["side"] == off["side"] and on["n"] == off["n"]
        same += eq
        differ += ok and not eq
        ld = "blocks" in leak and "blocks" in off and leak["changes"] != off["changes"]
        leak_differ += ld
        raises = sum(1 for x in on.get("changes", [])
                     if (m := re.match(r"\d+ ([A-Z_]+) -> SIREN\b", x)) and m.group(1) not in ("CLEARING", "SIREN"))
        rows.append({"clip": c, "on_equals_off": int(eq), "leak_differs": int(ld), "state_changes_on": len(on.get("changes", [])),
                     "siren_raises_on": raises, "side_on": on.get("side", ""), "side_off": off.get("side", "")})
    lines += ["## Safety: the trend on and off (same clips, same order)",
              f"clips={len(names)} identical={same} different={differ}",
              f"red run (planted mutant against off): clips that differ={leak_differ} (must be at least 1)",
              f"invalid clip runs: {len(invalid)} {invalid}", f"missing clip runs: {missing}", ""]
    safety_ok = len(names) > 0 and same == len(names) and leak_differ >= 1 and not invalid and not missing
    # Counted: held-out pass-bys and controls, from the "on" pass.
    pass_by, controls, dev = {}, {}, {}
    for c in names:
        r, p = truth.get(c), parsed["on"].get(c, {})
        if "blocks" not in p:
            continue
        if r and r["kind"] == "pass-by" and r["accepted"] == "yes":
            item = (p["blocks"], float(r["t_lo"]), float(r["t_hi"]))
            (pass_by if r["split"] == "held-out" else dev)[c] = item
        elif r and r["kind"] != "pass-by":
            controls[c] = p["blocks"]
    counted = scorer.score(pass_by, controls)
    dev_res = scorer.score(dev, controls)
    lines += ["## Counted (held-out pass-bys and controls, the on pass)",
              f"held-out pass-bys: {sorted(pass_by)}; controls: {sorted(controls)}"]
    for c, v in counted["clips"].items():
        lines.append(f"{c}: " + " ".join(f"{k}={x}" for k, x in v.items()))
    for c, v in counted["controls"].items():
        lines.append(f"{c}: " + " ".join(f"{k}={x}" for k, x in v.items()))
    for w in ("closer", "passing", "steady"):
        lines.append(f"WORD {w}: " + " ".join(f"{k}={x}" for k, x in counted[w].items()))
    lines += ["", "## Dev pass-bys (not counted; their recordists were used to choose the settings)"]
    for c, v in dev_res["clips"].items():
        lines.append(f"{c}: " + " ".join(f"{k}={x}" for k, x in v.items()))
    # Frames.
    fpath = out_dir / "frames.jsonl"
    frames = [json.loads(x)["frame"] for x in fpath.read_text().splitlines()] if fpath.exists() else []
    by = {}
    bad = 0
    for f in frames:
        key = f"{f.get('state')}/{f.get('trend')}"
        by[key] = by.get(key, 0) + 1
        bad += f.get("trend") != "unknown" and f.get("state") not in ("SIREN", "CLEARING")
    lines += ["", "## Bridge frames (the on pass, read on the Mac)", f"frames={len(frames)} trend_outside_warning={bad}",
              "by state/trend: " + " ".join(f"{k}={v}" for k, v in sorted(by.items()))]
    lines += ["", f"SAFETY {'PASS' if safety_ok else 'FAIL'}",
              f"FRAMES {'PASS' if frames and bad == 0 else 'FAIL'}"]
    lines += [f"RESULT {w} {counted[w]['verdict']}" for w in ("closer", "passing", "steady")]
    with (out_dir / "clips.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["clip"])
        w.writeheader()
        w.writerows(rows)
    (out_dir / "summary.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if safety_ok else 1


def main(argv: list[str]) -> int:
    if len(argv) >= 3 and argv[1] == "run" and "--sock" in argv:
        return run(Path(argv[2]).resolve(), argv[argv.index("--sock") + 1])
    if len(argv) == 3 and argv[1] == "score":
        return score(Path(argv[2]).resolve())
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
