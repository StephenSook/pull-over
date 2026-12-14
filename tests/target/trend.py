#!/usr/bin/env python3
"""Lane PO-TREND's runs on QNX (docs/PREREG-AMENDMENT-2026-12-12-trend.md and -trend-2.md).

  python3 -I tests/target/trend.py run <out dir> --sock <guest serial.sock>
  python3 -I tests/target/trend.py score <out dir>

`run` refuses unless both amendments are committed, the code under test is clean, every clip
matches its pin and <out dir> is new. From `git archive` of HEAD it builds the QNX binaries in
the qnx-dev container (all, plus the mutant listener_trendleak) and takes the guest scripts
and the policy file, pushes them and the clips to the guest, and runs
tests/target/trend_run.sh three times with the same primer and clips in the same order:
  on    PO_TREND=1; the bridge's state frames are read on the Mac the whole pass (frames.jsonl)
  off   PO_TREND=0
  leak  the planted mutant with PO_TREND=1 (the red run of the safety comparison)
Each pass's output is kept in raw-<mode>.log as soon as it ends (times redacted), and
header.txt records the commit, the binaries, the scripts, the clips and the files `score`
reads, each with its SHA-256.

`score` reads those files only (no guest) and refuses if a file it reads differs from the
header. It checks that the run is valid (every pinned clip once per pass, in order; the right
listener binary and settings per pass; per clip: the replay's header and verdict, every block
judged with none dropped, complete listener lines that account for every state change, the
replay's final state, every state and trend pullctl printed, and the side), then scores the
on pass with ml/trend/score.py on the held-out pass-bys and the controls, compares on against
off on every clip (state-change lines and side must be byte-identical), requires the leak pass
to differ after a "passing" word, and checks the frames. Writes clips.csv and summary.txt.
Exit 0 only if the run is valid and the safety and frame checks pass. Counts only, no timings
(QNX licence 4.6(i)). Prototype, not for real-world use.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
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

AMENDMENTS = ["docs/PREREG-AMENDMENT-2026-12-12-trend.md", "docs/PREREG-AMENDMENT-2026-12-12-trend-2.md",
              "docs/PREREG-AMENDMENT-2026-12-12-trend-3.md"]
TREND_PINS = ROOT / "tests" / "target" / "trend_clips.sha256"
TREND_DIR = ROOT / "ml" / "data" / "trend" / "clips"
P2_PINS = ROOT / "tests" / "target" / "prereg2_clips.sha256"
P2_DIR = ROOT / ".private" / "prereg2"
if not P2_DIR.exists():
    P2_DIR = Path.home() / "dev" / "pull-over" / ".private" / "prereg2"
TRUTH = ROOT / "ml" / "trend" / "truth.csv"
BINS = ["po_shm_init", "pullover", "listener", "listener_trendleak", "mic", "pullctl", "bridge"]
# Pushed from the same git archive as the binaries: (path in the repo, path on the guest).
ARCHIVED = [("tests/target/lib.sh", "/tmp/po/tests/lib.sh"),
            ("tests/target/trend_run.sh", "/tmp/po/tests/trend_run.sh"),
            ("config/secpol/slm-types.txt", "/tmp/po/cfg/slm-types.txt")]
# What `score` reads; their hashes are in the header and must still match.
SCORED = ["ml/trend/score.py", "ml/trend/truth.csv", "tests/target/trend.py", "tests/target/trend_clips.sha256",
          "tests/target/prereg2_clips.sha256"]
PRIMER = "car-alarm-a.wav"  # played first in every pass and never scored
MODES = ["on", "off", "leak"]
CODE_PATHS = ["src", "tests/target", "ml/trend", "Makefile.qnx", "CMakeLists.txt", "tools/guest.py",
              "config/secpol", *AMENDMENTS]
STATES = {"INCONCLUSIVE", "LISTENING", "SIREN", "CLEARING", "NO_SOUND", "HELD"}
PUB_STATES = STATES | {"RESTARTING", "STATE_DOWN"}
WORDS = {"unknown", "closer", "passing", "steady"}
LABEL = ("QNX 8.0 (the 805r1 quickstart image with our processes) in QEMU under TCG, 2 vCPU, 2 GB, on a MacBook "
         "Pro shared with other work; recorded audio (REPLAY); counts only")
# Listener lines that report a block's age are timings of a run on QNX (licence 4.6(i)).
REDACT = re.compile(r"\bolder than -?\d+ ms\b")
REDACT_JSON = re.compile(r'"(age_ms|since_ms)":-?\d+')


def redact(text: str) -> str:
    text = REDACT.sub("older than <redacted> ms", harness.redact(text))
    return REDACT_JSON.sub(r'"\1":"<redacted>"', text)


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True).stdout.strip()


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def expected_clips() -> list[str]:
    """The pinned clips in run order: held-out pass-bys, controls, dev pass-bys, then the
    2026-12-11 set's clips not already in the trend set."""
    truth = {r["clip"]: r for r in csv.DictReader(TRUTH.open())}
    names: list[str] = []
    for pins in (TREND_PINS, P2_PINS):
        for line in pins.read_text().splitlines():
            name = line.split()[1]
            if name not in names:
                names.append(name)

    def rank(name: str) -> tuple[int, str]:
        r = truth.get(name)
        if r and r["kind"] == "pass-by" and r["split"] == "held-out":
            return (0, name)
        if r and r["kind"] != "pass-by":
            return (1, name)
        if r and r["kind"] == "pass-by":
            return (2, name)
        return (3, name)

    return sorted(names, key=rank)


def pinned() -> dict[str, Path]:
    """name -> local file for every expected clip, each checked against its pin (a clip in
    both pin files must have the same digest in both)."""
    digests: dict[str, str] = {}
    files: dict[str, Path] = {}
    for pins, folder in ((TREND_PINS, TREND_DIR), (P2_PINS, P2_DIR)):
        for line in pins.read_text().splitlines():
            digest, name = line.split()
            if name in digests and digests[name] != digest:
                raise SystemExit(f"refused: {name} has two different pins")
            digests[name] = digest
            p = folder / name
            if name not in files and p.exists() and sha(p) == digest:
                files[name] = p
    missing = [n for n in expected_clips() if n not in files]
    if missing:
        raise SystemExit(f"refused: missing or differing from their pins: {missing}")
    return {n: files[n] for n in expected_clips()}


def blocks_of(path: Path) -> int:
    with wave.open(str(path), "rb") as w:
        return -(-w.getnframes() // 1024)


def guest(sock: str, *args: str, timeout: int = 600) -> tuple[int, str]:
    p = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "guest.py"), "--sock", sock, *args],
                       capture_output=True, text=True, timeout=timeout + 60)
    return p.returncode, p.stdout + p.stderr


def build(commit: str) -> tuple[int, str, Path]:
    """git archive of the commit, built in the qnx-dev container (all, plus the mutant)."""
    import shutil

    tag = hashlib.sha256(str(ROOT).encode()).hexdigest()[:12]
    cdir = f"/tmp/po-build-{tag}"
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


def archived(commit: str, into: Path) -> dict[str, Path]:
    """The guest scripts and the policy file as they are in the commit (not the working tree)."""
    raw = subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", commit, *[a for a, _ in ARCHIVED]],
                         capture_output=True, check=True).stdout
    out = {}
    with tarfile.open(fileobj=io.BytesIO(raw)) as t:
        for name, _ in ARCHIVED:
            data = t.extractfile(name).read()
            dst = into / name.replace("/", "__")
            dst.write_bytes(data)
            out[name] = dst
    return out


class Frames(threading.Thread):
    """The bridge's state stream on the Mac. Only `event: state` frames are kept, each with its
    capture number and the number of the connection it came on; a stream that ends while the
    reader is still meant to run is written as a `lost` record. The on pass leaves the bridge
    running, so nothing ends the stream before `stop`."""

    def __init__(self, path: Path, url: str):
        super().__init__(daemon=True)
        self.path, self.url, self.stop = path, url, threading.Event()
        self.count = self.heartbeats = self.connections = 0

    def run(self) -> None:
        with self.path.open("a") as f:
            while not self.stop.is_set():
                event, conn = "", None
                try:
                    with urllib.request.urlopen(self.url, timeout=10) as r:
                        for raw in r:
                            if self.stop.is_set():
                                return
                            line = raw.decode("utf-8", "replace").rstrip("\r\n")
                            if line.startswith("event: "):
                                event = line[7:]
                            elif line.startswith("data: "):
                                if event == "state":
                                    if conn is None:
                                        self.connections += 1
                                        conn = self.connections
                                    self.count += 1
                                    obj = json.loads(line[6:])
                                    obj.pop("since_ms", None)
                                    obj.pop("age_ms", None)
                                    f.write(json.dumps({"n": self.count, "conn": conn, "frame": obj}) + "\n")
                                    f.flush()
                                elif event == "heartbeat":
                                    self.heartbeats += 1
                            elif line == "":
                                event = ""
                except (OSError, ValueError):
                    pass
                if self.stop.is_set():
                    return
                if conn is not None:
                    f.write(json.dumps({"lost": conn, "after": self.count}) + "\n")
                    f.flush()
                time.sleep(1)


def preflight() -> str | None:
    for a in AMENDMENTS:
        if not (ROOT / a).exists() or not git("log", "--format=%h", "-1", "--", a):
            return f"{a} is missing or not committed"
    if git("status", "--porcelain", "--", *CODE_PATHS):
        return "the code under test or an amendment has changes that are not committed"
    return None


def bridge_url(qemu: str) -> str | None:
    """The Mac port QEMU forwards to the guest's bridge (8080), read from the guest's own QEMU command."""
    m = re.search(r"hostfwd=tcp:127\.0\.0\.1:(\d+)-:8080\b", qemu)
    return f"http://127.0.0.1:{m.group(1)}/state" if m else None


def run(out_dir: Path, sock: str) -> int:
    why = preflight()
    if why:
        print(f"refused: {why}")
        return 2
    if out_dir.exists() and any(out_dir.iterdir()):
        print(f"refused: {out_dir} already holds files; runs go to a new folder")
        return 2
    clips = pinned()  # the console login comes from .private/guest.env (tools/guest.py reads it)
    gdir = Path(sock).parent
    qemu = subprocess.run(["ps", "-o", "command=", "-p", (gdir / "qemu.pid").read_text().strip()],
                          capture_output=True, text=True).stdout.strip()
    url = bridge_url(qemu)
    if not url:
        print("refused: the guest's QEMU command forwards no Mac port to its bridge (8080)")
        return 2
    commit = git("rev-parse", "HEAD")
    brc, bout, bins = build(commit)
    if brc != 0:
        print(bout[-3000:])
        print(f"refused: the QNX build at {commit[:7]} failed rc={brc}")
        return 2
    if git("rev-parse", "HEAD") != commit or git("status", "--porcelain", "--", *CODE_PATHS):
        print("refused: HEAD or the code changed during the build")
        return 2
    tmp = Path(tempfile.mkdtemp(prefix="po-trend-"))
    scripts = archived(commit, tmp)
    out_dir.mkdir(parents=True, exist_ok=True)
    kernel = qemu.split()[qemu.split().index("-kernel") + 1] if "-kernel" in qemu else ""
    hdr = [f"# runs under {', '.join(AMENDMENTS)} (committed "
           f"{', '.join(git('log', '--format=%h', '-1', '--', a) for a in AMENDMENTS)})",
           f"# started: {time.strftime('%Y-%m-%d %H:%M %Z')}",
           f"# commit: {commit}",
           f"# guest: {gdir.name}; bridge read at {url}; qemu_cmd: {qemu}",
           f"# boot image: {kernel} sha256={sha(gdir / kernel) if kernel else 'unknown'}",
           f"# label: {LABEL}", f"# primer: {PRIMER}"]
    hdr += [f"# binary {b} sha256 {sha(bins / b)}" for b in BINS]
    hdr += [f"# script {n} sha256 {sha(p)}" for n, p in scripts.items()]
    hdr += [f"# scored {n} sha256 {sha(ROOT / n)}" for n in SCORED]
    hdr += [f"# clip {n} sha256 {sha(p)} blocks {blocks_of(p)}" for n, p in clips.items()]
    (out_dir / "header.txt").write_text("\n".join(hdr) + "\n")
    print("\n".join(hdr[:7]), flush=True)
    rc, out = guest(sock, "run", "--", "mkdir -p /tmp/po/bin /tmp/po/tests /tmp/po/cfg /tmp/po/trend /tmp/po/log; echo ok")
    if rc != 0:
        print(out)
        return 2
    items = [(bins / b, f"/tmp/po/bin/{b}", True) for b in BINS]
    items += [(scripts[n], dst, False) for n, dst in ARCHIVED]
    items += [(p, f"/tmp/po/trend/{n}", False) for n, p in clips.items()]
    for src, dst, exe in items:
        rc, out = guest(sock, "push", str(src), dst, *(["--exec"] if exe else []))
        if rc != 0:
            print(out)
            print(f"refused: push of {src.name} failed rc={rc}")
            return 2
    print(f"pushed {len(items)} files (each hash checked by tools/guest.py)", flush=True)
    names = " ".join(clips)
    seconds = (sum(blocks_of(p) for p in clips.values()) + blocks_of(clips[PRIMER])) * 1024 // 16000
    for mode in MODES:
        frames = Frames(out_dir / "frames.jsonl", url) if mode == "on" else None
        if frames:
            frames.start()
        timeout = seconds * 3 + 600
        rc, out = guest(sock, "run", "--timeout", str(timeout), "--",
                        f"sh /tmp/po/tests/trend_run.sh {mode} {PRIMER} {names}", timeout=timeout)
        extra = ""
        if frames:
            frames.stop.set()
            frames.join(timeout=15)
            extra = (f"\nFRAMES count={frames.count} heartbeats={frames.heartbeats} connections={frames.connections} "
                     f"reader_stopped={int(not frames.is_alive())}")
        (out_dir / f"raw-{mode}.log").write_text(f"===== mode {mode} guest_rc={rc}\n{redact(out)}{extra}\n")
        print(f"pass {mode} guest_rc={rc}{extra}", flush=True)
    return score(out_dir)


# The listener's block lines (src/listener/main.cpp judge()): line=N numbers them.
TR = re.compile(r"^seq=(\d+) (([A-Z_]+) -> ([A-Z_]+) score=-?\d+\.\d{3} pattern=[A-Z_]+ ref=[A-Z_]+ hint=[01] "
                r"source=[A-Z_+]+) line=(\d+)$")
TRD = re.compile(r"^seq=(\d+) trend=([a-z]+) line=(\d+)$")
EVT = re.compile(r"^event seq=(\d+) state=([A-Z_]+) ")
PTR = re.compile(r"^trend seq=(\d+) trend=([a-z]+) state=([A-Z_]+)$")
TRM = re.compile(r"^seq=(\d+) mutant=suppressed line=(\d+)$")  # listener_trendleak only
FINAL = re.compile(r"^replay final state=\S+ block_state=([A-Z_]+) .* listener=(\d+) mic=\d+ pullover=(\d+) "
                   r".* blocks=(\d+) late=\d+ dropped=(\d+) trend=")


def structure(raw: str, primer: str, names: list[str]) -> str | None:
    """None if the pass's marker lines are exactly: the primer section, one section per clip
    in order, the end marker; each section holding one listener-lines marker."""
    marks = [x for x in raw.splitlines() if x.startswith("== ")]
    want = []
    for kind, n in [("prime", primer)] + [("clip", c) for c in names]:
        want += [f"== {kind} {n}", "== listener lines", f"== end {kind} {n}"]
    want.append("== end")
    got = [re.sub(r"^== listener lines pid=\d+ from=\d+$", "== listener lines", x) for x in marks]
    return None if got == want else "the pass's sections are not the primer, the pinned clips in order, and the end"


def section(raw: str, kind: str, name: str) -> str:
    m = re.search(rf"^== {kind} {re.escape(name)}\n(.*?)^== end {kind} {re.escape(name)}$", raw, re.M | re.S)
    return m.group(1) if m else ""


def per_block(name: str, text: str, blocks_expected: int, prev: dict | None, lp: str, primer: bool = False) -> dict:
    """One clip's run: its blocks' (state, trend), its state-change lines and trend changes,
    or why it is invalid. prev: what the previous replay in this pass left (judged and dropped
    counts, the last listener line number, the last block seq)."""
    if prev is None:
        return {"invalid": "the replay before it was not valid"}
    one = lambda pat: re.findall(pat, text, re.M)  # noqa: E731
    hdr = one(r"^replay (\S+) source=REPLAY first_seq=(\d+) blocks=(\d+)$")
    if len(hdr) != 1 or hdr[0][0] != f"/tmp/po/trend/{name}":
        return {"invalid": f"no single replay header for /tmp/po/trend/{name}"}
    first, n = int(hdr[0][1]), int(hdr[0][2])
    if n != blocks_expected:
        return {"invalid": f"replay played {n} blocks, the pinned clip has {blocks_expected}"}
    if first <= prev["last_seq"]:
        return {"invalid": "the clip's blocks overlap the previous replay"}
    finals = [m for m in map(FINAL.match, text.splitlines()) if m]
    if len(finals) != 1 or len(one(r"^replay final ")) != 1 or one(r"^replay timeout "):
        return {"invalid": "the replay did not reach the clip's last block"}
    # pullctl's verdict code is the final state's (src/pullctl/main.cpp cmd_replay): 3 after
    # NO_SOUND (a clip that ends in silence), 2 after INCONCLUSIVE, HELD or RESTARTING, else 0.
    fs = finals[0].group(1)
    want_rc = "3" if fs == "NO_SOUND" else "2" if fs in ("INCONCLUSIVE", "HELD", "RESTARTING") else "0"
    if one(r"^replay verdict expect=- final=(\S+) rc=(\d+)$") != [(fs, want_rc)] or \
            len(one(r"^replay verdict ")) != 1 or one(r"^replay_rc=(\d+)$") != [want_rc]:
        return {"invalid": f"the replay's verdict is not rc {want_rc} for its final state {fs}"}
    final_state, f_lp, f_po, judged, dropped = finals[0].group(1), finals[0].group(2), finals[0].group(3), \
        int(finals[0].group(4)), int(finals[0].group(5))
    if f_lp != lp:
        return {"invalid": f"the replay ended with listener {f_lp}, not {lp}"}
    if (judged < 1) if primer else (judged - prev["judged"] != n or dropped != prev["dropped"]):
        return {"invalid": f"judged {judged - prev['judged']} of {n} blocks, dropped {dropped - prev['dropped']}"}
    status = one(r"^STATUS (.*)$")
    try:
        st = json.loads(status[0]) if len(status) == 1 else {}
    except ValueError:
        st = {}
    side = st.get("side")
    if side not in ("left", "right") or str(st.get("procs", {}).get("listener")) != lp or not st.get("boot_id"):
        return {"invalid": "no state read with a side, a boot id and this listener after the replay"}
    body = text.split("\n== listener lines ", 1)
    if len(body) != 2 or not body[1].startswith(f"pid={lp} from={first}\n"):
        return {"invalid": f"no listener lines of pid {lp} from {first}"}
    changes: dict[int, tuple[str, str, str]] = {}
    trends: dict[int, str] = {}
    suppressed: list[int] = []
    line_no, last_seq_seen = prev["line"], first
    for line in body[1].splitlines()[1:]:
        t, d, u = TR.match(line), TRD.match(line), TRM.match(line)
        m = t or d or u
        if not m:
            return {"invalid": f"incomplete or unknown listener line: {line[:60]}"}
        seq, num = int(m.group(1)), int(m.group(5) if t else m.group(3) if d else m.group(2))
        if not first <= seq < first + n:
            return {"invalid": "a listener line outside the clip's blocks"}
        if seq < last_seq_seen or num != line_no + 1:
            return {"invalid": f"listener line {num} out of order or missing (after {line_no})"}
        line_no, last_seq_seen, k = num, seq, seq - first
        if u:
            if k in changes or k in trends or k in suppressed:
                return {"invalid": f"a mutant line after another line at block {k}"}
            suppressed.append(k)
        elif t:
            if k in changes or k in trends:
                return {"invalid": f"a second line, or a state change after the trend, at block {k}"}
            changes[k] = (t.group(3), t.group(4), t.group(2))
        else:
            if k in trends or d.group(2) not in WORDS:
                return {"invalid": f"bad trend line at block {k}"}
            trends[k] = d.group(2)
    if any(a not in STATES or b not in STATES for a, b, _ in changes.values()):
        return {"invalid": "unknown state name"}
    # A new replay starts a new epoch: the listener's state starts again at INCONCLUSIVE.
    state, trend, blocks = "INCONCLUSIVE", "unknown", []
    for k in range(n):
        if k in changes:
            if changes[k][0] != state:
                return {"invalid": f"block {k}: change from {changes[k][0]}, but the state was {state}"}
            state = changes[k][1]
        if k in trends:
            trend = trends[k]
        blocks.append((state, trend))
    if blocks[-1][0] != final_state:
        return {"invalid": f"last state {blocks[-1][0]} but the replay ended on {final_state}"}
    for x in text.splitlines():
        e, p = EVT.match(x), PTR.match(x)
        if not (e or p):
            continue
        seq = int((e or p).group(1))
        if not first <= seq < first + n:
            return {"invalid": "a pullctl line outside the clip's blocks"}
        st_k, tr_k = blocks[seq - first]
        if e and e.group(2) != st_k:
            return {"invalid": f"pullctl saw {e.group(2)} at block {seq - first}"}
        # A trend line carries the published state, which a timer can move on from the block's
        # state (for example to NO_SOUND after the last block): the word must be the block's
        # trend while that state is a warning, and unknown otherwise.
        if p and p.group(2) != (tr_k if p.group(3) in ("SIREN", "CLEARING") else "unknown"):
            return {"invalid": f"pullctl saw trend {p.group(2)} under {p.group(3)} at block {seq - first}"}
    return {"blocks": blocks, "changes": [f"{k} {body}" for k, (_, _, body) in sorted(changes.items())],
            "states": [(k, a, b) for k, (a, b, _) in sorted(changes.items())],
            "trend_changes": sorted(trends.items()), "suppressed": suppressed, "side": side, "n": n,
            "pullover": f_po, "boot_id": st["boot_id"],
            "next": {"judged": judged, "dropped": dropped, "line": line_no, "last_seq": first + n - 1}}


def read_header(out_dir: Path) -> dict:
    h = {"binary": {}, "script": {}, "scored": {}, "clip": {}, "clip_blocks": {}, "commit": ""}
    for line in (out_dir / "header.txt").read_text().splitlines():
        p = line.split()
        if line.startswith("# commit: "):
            h["commit"] = p[2].rstrip(";")
        elif line.startswith(("# binary ", "# script ", "# scored ")):
            h[p[1]][p[2]] = p[4]
        elif line.startswith("# clip "):
            h["clip"][p[2]] = p[4]
            h["clip_blocks"][p[2]] = int(p[6])
    return h


def git_file(commit: str, path: str) -> bytes | None:
    got = subprocess.run(["git", "-C", str(ROOT), "show", f"{commit}:{path}"], capture_output=True)
    return got.stdout if got.returncode == 0 else None


def pin_digests() -> dict[str, str]:
    pins = {}
    for f in (TREND_PINS, P2_PINS):
        for line in f.read_text().splitlines():
            d, n = line.split()
            pins[n] = d
    return pins


def header_problem(hdr: dict, names: list[str]) -> str | None:
    """Why the header does not bind this run to its commit and pins, or None."""
    if not re.fullmatch(r"[0-9a-f]{40}", hdr["commit"]):
        return "no full commit in the header"
    for n in SCORED:
        got = git_file(hdr["commit"], n)
        if hdr["scored"].get(n) != sha(ROOT / n) or got is None or hashlib.sha256(got).hexdigest() != hdr["scored"][n]:
            return f"{n} differs from the file this run recorded, or from the file in its commit"
    for path, _ in ARCHIVED:
        got = git_file(hdr["commit"], path)
        if got is None or hashlib.sha256(got).hexdigest() != hdr["script"].get(path):
            return f"{path} as pushed is not the file in commit {hdr['commit'][:12] or '?'}"
    pins = pin_digests()
    if sorted(hdr["clip"]) != sorted(names) or any(hdr["clip"][n] != pins.get(n) for n in names):
        return "the clips this run recorded are not the pinned clips"
    return None


def check_pass(mode: str, raw: str, hdr: dict, names: list[str]) -> tuple[list[str], dict]:
    """(reasons the pass is invalid, clip -> parse)."""
    bad = []
    if re.findall(r"^===== mode (\S+) guest_rc=(\d+)$", raw, re.M) != [(mode, "0")]:
        bad.append("guest rc not 0, or another mode's log")
    if re.findall(r"^RUN mode=(\S+) clips=(\d+)$", raw, re.M) != [(mode, str(len(names)))]:
        bad.append("not one run of this mode over the pinned clips")
    if re.search(r"^FAIL ", raw, re.M):
        bad.append("a FAIL line")
    why = structure(raw, PRIMER, names)
    if why:
        bad.append(why)
    want_bin = hdr["binary"].get("listener_trendleak" if mode == "leak" else "listener")
    if re.findall(r"^LISTENER_SHA256 ([0-9a-f]{64})$", raw, re.M) != [want_bin]:
        bad.append(f"the listener that ran is not the built {'mutant' if mode == 'leak' else 'listener'}")
    start = re.findall(r"^LISTENER listener pid=(\d+) .* ai=(\d) trend=(\d) all_words=(\d)$", raw, re.M)
    want = ("0", "0", "0") if mode == "off" else ("0", "1", "1")
    if len(start) != 1 or start[0][1:] != want or len(re.findall(r"listener pid=", raw)) != 1:
        bad.append(f"not one listener start with this mode's settings: {start}")
    if re.findall(r"^LISTENER_END (\d)$", raw, re.M) != ["1"]:
        bad.append("the listener was not running at the end of the pass")
    lp = start[0][0] if start else "?"
    nxt = {"judged": 0, "dropped": 0, "line": 0, "last_seq": -1}
    p = per_block(PRIMER, section(raw, "prime", PRIMER), hdr["clip_blocks"].get(PRIMER, -1), nxt, lp, primer=True)
    if "invalid" in p:
        bad.append(f"primer: {p['invalid']}")
    nxt = p.get("next")
    parsed = {}
    for c in names:
        q = per_block(c, section(raw, "clip", c), hdr["clip_blocks"].get(c, -1), nxt, lp)
        parsed[c] = q
        if "invalid" in q:
            bad.append(f"{c}: {q['invalid']}")
        elif q["suppressed"] and mode != "leak":
            bad.append(f"{c}: a mutant line from the {mode} pass's listener")
        nxt = q.get("next")
    parsed["_listener"] = lp
    return bad, parsed


def first_state_difference(a: list, b: list) -> int | None:
    """The block of the first state change that differs between two clip runs, or None."""
    for x, y in zip(a + [None], b + [None]):
        if x != y:
            return min(v[0] for v in (x, y) if v is not None)
    return None


SUPPRESSION_REACH = 32  # blocks a suppressed candidate stays in the state machine's window (state.cpp, AlertMemory::recent)


def mutant_explains(k: int, leak: dict, off: dict) -> bool:
    """A difference at block k counts as the mutant's only if it logs a suppressed candidate at
    or up to SUPPRESSION_REACH blocks before k, and neither run's change at k is to NO_SOUND or
    HELD, the states a late or missing block (timing, not the trend) produces."""
    if not any(k - SUPPRESSION_REACH <= j <= k for j in leak["suppressed"]):
        return False
    return all(b not in ("NO_SOUND", "HELD") for kk, _, b in leak["states"] + off["states"] if kk == k)


def score(out_dir: Path) -> int:
    hdr = read_header(out_dir)
    names = expected_clips()
    why = header_problem(hdr, names)
    if why:
        print(f"refused: {why}")
        return 2
    truth = {r["clip"]: r for r in csv.DictReader(TRUTH.open())}
    lines = [f"# scored {time.strftime('%Y-%m-%d %H:%M %Z')} from {out_dir.name}; counts only", ""]
    parsed, invalid = {}, []
    for mode in MODES:
        path = out_dir / f"raw-{mode}.log"
        if not path.exists():
            invalid.append(f"{mode}: no raw log")
            parsed[mode] = {}
            continue
        bad, parsed[mode] = check_pass(mode, path.read_text(), hdr, names)
        invalid += [f"{mode}: {b}" for b in bad]
    valid = not invalid
    lines += ["## Validity", f"clips per pass: {len(names)} pinned, primer {PRIMER} (not scored)",
              f"problems: {len(invalid)}"] + [f"- {x}" for x in invalid] + [""]
    # Safety.
    same = leak_detected = 0
    rows = []
    for c in names:
        on, off, leak = (parsed[m].get(c, {}) for m in MODES)
        ok = all("blocks" in x for x in (on, off))
        eq = ok and on["changes"] == off["changes"] and on["side"] == off["side"]
        same += eq
        det = False
        if "blocks" in leak and "blocks" in off:
            k = first_state_difference(leak["states"], off["states"])
            det = k is not None and mutant_explains(k, leak, off)
        leak_detected += det
        raises = sum(1 for _, a, b in on.get("states", []) if b == "SIREN" and a not in ("CLEARING", "SIREN"))
        rows.append({"clip": c, "on_equals_off": int(eq), "leak_differs_after_suppression": int(det),
                     "state_changes_on": len(on.get("changes", [])), "siren_raises_on": raises,
                     "side_on": on.get("side", ""), "side_off": off.get("side", "")})
    safety_ok = valid and same == len(names) and leak_detected >= 1
    lines += ["## Safety: the trend on and off (same clips, same order)",
              f"clips={len(names)} identical={same} different_or_missing={len(names) - same}",
              f"red run (planted mutant against off): clips whose warning states differ at or after a candidate the "
              f"mutant suppressed={leak_detected} (must be at least 1)", ""]
    # Counted words.
    pass_by, controls, dev = {}, {}, {}
    for c in names:
        r, p = truth.get(c), parsed["on"].get(c, {})
        if "blocks" not in p or not r:
            continue
        if r["kind"] == "pass-by" and r["accepted"] == "yes":
            (pass_by if r["split"] == "held-out" else dev)[c] = (p["blocks"], float(r["t_lo"]), float(r["t_hi"]))
        elif r["kind"] != "pass-by":
            controls[c] = p["blocks"]
    counted = scorer.score(pass_by, controls)
    dev_res = scorer.score(dev, controls)
    lines += ["## Words (held-out pass-bys and controls, the on pass)" + ("" if valid else " -- RUN INVALID, not counted"),
              f"held-out pass-bys: {sorted(pass_by)}; controls: {sorted(controls)}"]
    lines += [f"{c}: " + " ".join(f"{k}={x}" for k, x in v.items()) for c, v in counted["clips"].items()]
    lines += [f"{c}: " + " ".join(f"{k}={x}" for k, x in v.items()) for c, v in counted["controls"].items()]
    for w in ("closer", "passing", "steady"):
        lines.append(f"WORD {w}: " + " ".join(f"{k}={x}" for k, x in counted[w].items()))
    lines += ["", "## Dev pass-bys (not counted; their recordists were used to choose the settings)"]
    lines += [f"{c}: " + " ".join(f"{k}={x}" for k, x in v.items()) for c, v in dev_res["clips"].items()]
    # Frames: from the first frame of the tested listener on, one connection, no loss, no frame
    # of another process, every frame well formed.
    raw_on = (out_dir / "raw-on.log").read_text() if (out_dir / "raw-on.log").exists() else ""
    fl = re.findall(r"^FRAMES count=(\d+) heartbeats=(\d+) connections=(\d+) reader_stopped=(\d)$", raw_on, re.M)
    bridge_end = re.findall(r"^BRIDGE_END (\d+)$", raw_on, re.M)
    fpath = out_dir / "frames.jsonl"
    recs = [json.loads(x) for x in fpath.read_text().splitlines()] if fpath.exists() else []
    lp = parsed["on"].get("_listener")
    po_pids = {p["pullover"] for c, p in parsed["on"].items() if isinstance(p, dict) and "pullover" in p}
    sides = {p["side"] for c, p in parsed["on"].items() if isinstance(p, dict) and "side" in p}
    boots = {p["boot_id"] for c, p in parsed["on"].items() if isinstance(p, dict) and "boot_id" in p}
    own = [i for i, r in enumerate(recs) if "frame" in r and str(r["frame"].get("procs", {}).get("listener")) == lp]
    tail = recs[own[0]:] if own else []
    by, bad_frames, siren_word, boot_ids, last_seq = {}, 0, 0, set(), -1
    for i, r in enumerate(tail):
        f = r.get("frame")
        if f is None or r.get("conn") != tail[0]["conn"] or (i and r.get("n") != tail[i - 1].get("n", 0) + 1):
            bad_frames += 1  # a lost stream, another connection or a gap in capture numbers
            continue
        st, tr, sd, procs = f.get("state"), f.get("trend"), f.get("side"), f.get("procs", {})
        by[f"{st}/{tr}"] = by.get(f"{st}/{tr}", 0) + 1
        boot_ids.add(f.get("boot_id"))
        seq_ok = isinstance(f.get("seq"), int) and f["seq"] >= last_seq
        last_seq = f.get("seq", last_seq) if seq_ok else last_seq
        if st not in PUB_STATES or tr not in WORDS or len(sides) != 1 or sd not in sides or not seq_ok or \
                len(boots) != 1 or f.get("boot_id") not in boots or \
                (tr != "unknown" and st not in ("SIREN", "CLEARING")) or str(procs.get("listener")) != lp or \
                str(procs.get("pullover")) not in po_pids:
            bad_frames += 1
        siren_word += st == "SIREN" and tr not in ("unknown", None)
    saved = [r for r in recs if "frame" in r]
    complete = bool(fl) and len(saved) == int(fl[0][0]) and bool(saved) and saved[-1].get("n") == int(fl[0][0])
    frames_ok = (len(fl) == 1 and fl[0][3] == "1" and complete and len(tail) > 0 and len(po_pids) == 1
                 and len(boot_ids) == 1
                 and bridge_end == ["1"] and bad_frames == 0 and siren_word > 0)
    lines += ["", "## Bridge frames (the on pass, read on the Mac; event: state only)",
              f"records={len(recs)} from_tested_listener={len(tail)} bad={bad_frames} siren_with_word={siren_word} "
              f"reader={fl[0] if fl else 'none'} saved_equals_read={int(complete)} bridge_running_at_end={bridge_end}",
              "by state/trend: " + " ".join(f"{k}={v}" for k, v in sorted(by.items()))]
    lines += ["", f"RUN {'VALID' if valid else 'INVALID'}", f"SAFETY {'PASS' if safety_ok else 'FAIL'}",
              f"FRAMES {'PASS' if frames_ok else 'FAIL'}"]
    lines += [f"RESULT {w} {counted[w]['verdict'] if valid else 'NOT COUNTED (run invalid)'}"
              for w in ("closer", "passing", "steady")]
    with (out_dir / "clips.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (out_dir / "summary.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if valid and safety_ok and frames_ok else 1


def main(argv: list[str]) -> int:
    if len(argv) >= 3 and argv[1] == "run" and "--sock" in argv:
        return run(Path(argv[2]).resolve(), argv[argv.index("--sock") + 1])
    if len(argv) == 3 and argv[1] == "score":
        return score(Path(argv[2]).resolve())
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
