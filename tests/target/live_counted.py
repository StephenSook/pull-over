#!/usr/bin/env python3
"""The live condition of the PREREG amendment of 2026-12-11: 5 room runs, then 5 music runs.

  python3 -I tests/target/live_counted.py [--out evidence/prereg-2026-12-11/live]
  python3 -I tests/target/live_counted.py --amendment docs/PREREG-AMENDMENT-....md --out <folder>
  ... --lock <dir>     take a shared lock on the Mac's speaker and microphone (mkdir <dir>, waiting up to
                       30 min) after the build and before the first run; mute the speaker and give it
                       back after the last run
  python3 -I tests/target/live_counted.py rescore <folder>    parse a batch under a later amendment again
  python3 -I tests/target/live_counted.py rescore --legacy <folder>   a batch from before (no header)

Each run is tests/target/live.py (the Mac's speaker and microphone, through the Rust gate,
labelled LIVE) with --listen-seconds 20 and --siren-plays 3:
  room-<k>    no stereo in the cabin
  music-<k>   our song late-drive_take1 from the same speaker (host/sink.py)
It refuses unless the amendment and the clip pins are committed and unchanged, the code under
test is clean (the same preflight as tests/target/prereg2.py) and the output folder is new.
Under a later --amendment it also refuses unless the code is the same as when that amendment
was committed; it then builds the QNX binaries from this commit (tests/target/prereg2.py
build()) and pushes them and the song to the guest; the audio gate (pogate, not built here) is
copied from the boot image to /tmp/po/bin, so it is the one every earlier batch ran. It then
restarts the stack from /tmp/po/bin (stack.sh build) and refuses unless every program the stack
runs is the file put there (path and SHA-256). live-header.txt records them, the stereo the music runs use
(/proc/boot/tunes, as live.py starts it) and the song. Each run is then valid only if its log
shows the same programs and files, this commit, its own tag and the planned arguments, and
for music runs that tunes loaded the song and the sink received sound for the whole listening
time. A batch missing a run's log exits 1.
It writes live-runs.csv and live-summary.txt there. Per run:
  valid         1 when every prerequisite check in the run's log passed: doctor, the gate source
                accepted, the stream showed LIVE and kept coming, every siren play ran, this run's
                own sender was the connected one, the input was live just before the stop, the
                stereo's player exited 0 (music runs) and the run completed
  false_alarms  SIREN raises while no siren was played
  hit           a SIREN with source LIVE while the siren played or within 2 s
  nosound_after_stop, blocks, late, dropped, and the child's exit status
Outcomes are totalled over valid runs only; invalid runs are listed, never dropped.
Counts only.
"""
from __future__ import annotations

import csv
import hashlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import prereg2  # noqa: E402

RUNS = 5
SETS = [("room", "none"), ("music", "late-drive_take1.wav")]
STACK = ("listener", "classifier", "mic", "pullover", "bridge", "pogate", "tunes")  # tests/target/live.py STACK
SONG = prereg2.DATA / "clean" / "own-music" / "late-drive_take1.wav"
BOOT_TUNES = "/proc/boot/tunes"
GUEST_SONG = "/tmp/po/tunes/late-drive_take1.wav"
FIELDS = ["tag", "cabin", "child_rc", "log_rc", "valid", "invalid_why", "false_alarms", "hit",
          "nosound_after_stop", "blocks", "late", "dropped"]
PREREQ = [
    ("doctor", r"^PASS pullctl doctor exits 0"),
    ("source", r"^PASS pullctl source gate --live is accepted"),
    ("live", r"^PASS the stream shows source LIVE and a live judgment"),
    ("stream", r"^PASS the stream kept coming while listening"),
    ("sender", r"^PASS this run's sender was the one connected"),
    ("live-before-stop", r"^PASS the input was live just before the stop"),
]
# Music runs under a later amendment (live.py prints these since lane PO-ML2).
MUSIC_PREREQ = [
    ("song-start", r"^PASS tunes plays the song to the Mac speaker"),
    ("song-loaded", r"^PASS tunes loaded the song \(songs=1\)"),
    ("sink-sound", r"^PASS the sink received the song"),
]


def parse(text: str, cabin: str, want: dict | None = None, tag: str = "", outdir: str = "") -> dict[str, str]:
    """`want` (a batch under a later amendment, from live-header.txt, or None for an earlier batch):
    "bins" name -> SHA-256 of every program the run must show running from /tmp/po/bin, "files"
    path -> SHA-256 the run must show (the music runs' stereo and song), and "commit". `tag` and
    `outdir` are the run's own, which its "# run:" line must name."""
    def has(pattern: str) -> bool:
        return re.search(pattern, text, re.M) is not None

    row: dict[str, str] = {}
    m = re.search(r"^# rc: (\d+)", text, re.M)
    row["log_rc"] = m.group(1) if m else "err"
    why = [name for name, pattern in PREREQ if not has(pattern)]
    if want is not None:
        bins = want.get("bins", {})
        if set(bins) != set(STACK) or not want.get("commit"):
            why.append("header")
        for name, digest in bins.items():
            if not (has(rf"^running {name} /tmp/po/bin/{name}$") and not has(rf"^running {name} (?!/tmp/po/bin/{name}$)")
                    and has(rf"^/tmp/po/bin/{name} {digest}$")):
                why.append(f"{name}-binary")
        if not has(rf"^# commit: {re.escape(want.get('commit', '?'))} \(code under test clean\)$"):
            why.append("commit")
        music = dict(SETS)[cabin] if cabin in dict(SETS) else "?"
        if not has(rf"^# run: python3 -I tests/target/live\.py --tag {re.escape(tag)} --music {re.escape(music)} "
                   rf"--siren-plays 3 --listen-seconds 20 --outdir {re.escape(outdir)}$"):
            why.append("run-arguments")
        if cabin == "music":
            files = want.get("files", {})
            if set(files) != {BOOT_TUNES, GUEST_SONG}:
                why.append("header")
            why += [f"file {path}" for path, digest in files.items() if not has(rf"^{re.escape(path)} {digest}$")]
            why += [name for name, pattern in MUSIC_PREREQ if not has(pattern)]
    if not has(r"^PASS every siren play ran"):
        why.append("siren-play")
    if cabin == "music" and not has(r"^PASS the stereo reached the speaker"):
        why.append("stereo")
    if (row["log_rc"] == "err" or has(r"^FAIL the run completed")
            or not has(r"^VERDICT (PASS|FAIL) \(\d+ failed checks\)$")):
        why.append("incomplete")
    m = re.search(r"^(PASS|FAIL) no SIREN raised while no siren was played \(false alarms\): (\d+) raised", text, re.M)
    row["false_alarms"] = m.group(2) if m else "err"
    m = re.search(r"^(PASS|FAIL) SIREN raised with source LIVE while the siren played", text, re.M)
    row["hit"] = ("1" if m.group(1) == "PASS" else "0") if m else "err"
    m = re.search(r"^(PASS|FAIL) the stream shows NO_SOUND when the live input stops", text, re.M)
    row["nosound_after_stop"] = ("1" if m.group(1) == "PASS" else "0") if m else "err"
    m = re.search(r"^our counters over the run \(listener\): blocks=(\d+) late=(\d+) dropped=(\d+)", text, re.M)
    row["blocks"], row["late"], row["dropped"] = m.groups() if m else ("err", "err", "err")
    if "err" in (row["false_alarms"], row["hit"], row["nosound_after_stop"],
                 row["blocks"], row["late"], row["dropped"]):
        why.append("outcome lines")
    row["valid"] = "0" if why else "1"
    row["invalid_why"] = ";".join(why)
    return row


def summarize(rows: list[dict[str, str]]) -> list[str]:
    lines = ["# live condition: the Mac's speaker and microphone through the air, LIVE through the Rust gate; "
             "one room, one Mac; counts only; outcomes over valid runs"]
    for cabin, _ in SETS:
        rs = [r for r in rows if r["cabin"] == cabin]
        ok = [r for r in rs if r.get("valid") == "1"]

        def total(key: str) -> int:
            return sum(int(r[key]) for r in ok if r.get(key, "err").isdigit())

        lines.append(f"{cabin}: runs={len(rs)} valid={len(ok)} invalid={[r['tag'] for r in rs if r.get('valid') != '1']} "
                     f"false_alarms={total('false_alarms')} runs_with_false_alarms="
                     f"{sum(1 for r in ok if r.get('false_alarms', '0') not in ('0', 'err'))} hits={total('hit')} "
                     f"nosound_after_stop={total('nosound_after_stop')} blocks={total('blocks')} "
                     f"late={total('late')} dropped={total('dropped')}")
    return lines


def write(out_dir: Path, rows: list[dict[str, str]]) -> list[str]:
    with open(out_dir / "live-runs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "err") for k in FIELDS})
    lines = summarize(rows)
    (out_dir / "live-summary.txt").write_text("\n".join(lines) + "\n")
    return lines


def wanted(out_dir: Path) -> dict | None:
    """What every run of a batch under a later amendment must show (from live-header.txt), or None
    when the folder has no header (an earlier batch)."""
    head = out_dir / "live-header.txt"
    if not head.exists():
        return None
    text = head.read_text()
    m = re.search(r"^# commit: (\w+);", text, re.M)
    return {"bins": dict(re.findall(r"^# running (\w+) /tmp/po/bin/\1 sha256 ([0-9a-f]{64})$", text, re.M)),
            "files": dict(re.findall(r"^# file (\S+) sha256 ([0-9a-f]{64})$", text, re.M)),
            "commit": m.group(1) if m else ""}


def pin_lines(bins: dict[str, str], boot_tunes: str, song: str) -> list[str]:
    """The header lines wanted() reads: each stack program, the music runs' stereo and the song."""
    lines = [f"# running {name} /tmp/po/bin/{name} sha256 {bins[name]}" for name in STACK]
    return lines + ["# the stereo live.py starts for music runs is the boot image's (as in every earlier batch):",
                    f"# file {BOOT_TUNES} sha256 {boot_tunes}", f"# file {GUEST_SONG} sha256 {song}"]


def stack_from_build(out_dir: Path) -> list[str] | str:
    """Build from this commit, push, restart the stack from /tmp/po/bin and check what runs.
    Returns the header lines, or why the batch may not start."""
    head = prereg2.git("rev-parse", "--short", "HEAD")
    brc, bout = prereg2.build()
    if brc != 0:
        print(bout[-2000:])
        return f"the QNX build at {head} failed rc={brc}"
    if prereg2.git("rev-parse", "--short", "HEAD") != head or prereg2.harness.code_state() != "clean":
        return "HEAD or the code changed during the build"
    bins = ROOT / "build-qnx" / "po"
    local = {n: bins / n for n in sorted(set(prereg2.BINS) | set(STACK) - {"pogate"})}
    items = [(path, f"/tmp/po/bin/{n}", True) for n, path in local.items()]
    items += [(ROOT / "tests" / "target" / n, f"/tmp/po/tests/{n}", False) for n in ("lib.sh", "stack.sh")]
    items += [(ROOT / "config" / "slm" / "pullover.xml", "/tmp/po/cfg/pullover.xml", False),
              (ROOT / "config" / "secpol" / "slm-types.txt", "/tmp/po/cfg/slm-types.txt", False),
              (SONG, GUEST_SONG, False)]
    prereg2.harness.guest("run", "mkdir -p /tmp/po/bin /tmp/po/tests /tmp/po/cfg /tmp/po/log /tmp/po/tunes; echo ok")
    for src, dst, exe in items:
        rc, out = prereg2.harness.guest("push", str(src), dst, *(["--exec"] if exe else []))
        if rc != 0:
            print(out)
            return f"push of {src.name} failed rc={rc}"
    rc, out = prereg2.harness.guest(
        "run", "cp /proc/boot/pogate /tmp/po/bin/pogate && chmod 755 /tmp/po/bin/pogate && "
        "python3 -c 'import hashlib,sys;print(*[hashlib.sha256(open(f,\"rb\").read()).hexdigest() for f in sys.argv[1:]])' "
        "/proc/boot/pogate /tmp/po/bin/pogate")
    gate = out.split()[-2:] if rc == 0 else []
    if len(gate) != 2 or gate[0] != gate[1] or not re.fullmatch(r"[0-9a-f]{64}", gate[0]):
        print(out)
        return "the boot image's pogate could not be copied to /tmp/po/bin"
    want_sha = {n: hashlib.sha256(path.read_bytes()).hexdigest() for n, path in local.items()} | {"pogate": gate[0]}
    rc, out = prereg2.harness.guest("run", "--timeout", "120", "sh /tmp/po/tests/stack.sh build", timeout=180)
    print(out[-1500:])
    if rc != 0:
        return f"stack.sh build exited {rc}"
    rc, out = prereg2.harness.guest(
        "run", f"for n in {' '.join(STACK)}; do for p in $(sudo -n pidin -p $n -f a 2>/dev/null | tail -n +2); do "
        "echo \"running $n $(sudo -n cat /proc/$p/exefile 2>/dev/null | tr -d '\\000')\"; done; done; "
        "python3 -c 'import hashlib,sys;[print(f, hashlib.sha256(open(f,\"rb\").read()).hexdigest()) "
        f"for f in sys.argv[1:]]' {' '.join(f'/tmp/po/bin/{n}' for n in STACK)} {BOOT_TUNES} {GUEST_SONG}")
    hdr = [f"# live counted runs under {prereg2.AMENDMENT} (committed {prereg2.git('log', '--format=%h', '-1', '--', prereg2.AMENDMENT)})",
           f"# commit: {head}; QNX binaries built from it, pushed to /tmp/po/bin, stack restarted from them",
           "# pogate: the boot image's /proc/boot/pogate, copied to /tmp/po/bin (the audio gate is not built here)"]
    for name in STACK:
        digest = want_sha[name]
        paths = re.findall(rf"^running {name} (\S*)\s*$", out, re.M)
        if rc != 0 or paths != [f"/tmp/po/bin/{name}"] or not re.search(rf"^/tmp/po/bin/{name} {digest}$", out, re.M):
            print(out)
            return f"the running {name} is not the pushed /tmp/po/bin/{name}"
    song = hashlib.sha256(SONG.read_bytes()).hexdigest()
    boot = re.search(rf"^{BOOT_TUNES} ([0-9a-f]{{64}})$", out, re.M)
    if not boot or not re.search(rf"^{GUEST_SONG} {song}$", out, re.M):
        print(out)
        return "the music runs' stereo or song could not be hashed on the guest"
    hdr += pin_lines(want_sha, boot.group(1), song)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "live-header.txt").write_text("\n".join(hdr) + "\n")
    return hdr


def score_runs(out_dir: Path, out: str, want: dict | None, child: dict[str, str]) -> tuple[list[dict[str, str]], int]:
    rows, missing = [], 0
    for cabin, _ in SETS:
        for k in range(1, RUNS + 1):
            tag = f"{cabin}-{k}"
            log = out_dir / f"live-{tag}.log"
            row = {"tag": tag, "cabin": cabin, "child_rc": child.get(tag, "err")}
            if log.exists():
                row.update(parse(log.read_text(), cabin, want, tag, out))
            else:
                missing += 1
                row.update({"valid": "0", "invalid_why": "no log", "log_rc": "err"})
            rows.append(row)
    return rows, missing


def rescore(out: str, legacy: bool = False) -> int:
    """Parse the batch's logs again (the logs are the record; the CSV and summary come from them).
    A batch under a later amendment must have its complete header; --legacy reads one without."""
    out_dir = ROOT / out
    want = wanted(out_dir)
    if want is None and not legacy:
        print("live_counted: refused: no live-header.txt (a batch from before a later amendment: rescore --legacy)")
        return 2
    old = {r["tag"]: r for r in csv.DictReader(open(out_dir / "live-runs.csv"))} if (out_dir / "live-runs.csv").exists() else {}
    rows, missing = score_runs(out_dir, out, want, {t: r.get("child_rc", "err") for t, r in old.items()})
    for row in rows:
        print(" ".join(f"{k}={row.get(k, 'err')}" for k in FIELDS))
    print("\n".join(write(out_dir, rows)))
    invalid = sum(1 for row in rows if row.get("valid") != "1")
    if missing or invalid:
        print(f"live_counted: {missing} of {RUNS * len(SETS)} runs have no log; {invalid} are not valid")
    return 1 if missing or invalid else 0


LOCK_OWNER = "PO-ML2 tests/target/live_counted.py"


def take_lock(path: Path, wait_s: int = 1800) -> bool:
    """mkdir the shared audio lock, waiting while another holder has it; an owner line inside."""
    import time as _t

    for _ in range(wait_s // 5):
        try:
            path.mkdir()
        except FileExistsError:
            _t.sleep(5)
            continue
        (path / "owner").write_text(f"{LOCK_OWNER} {_t.strftime('%Y-%m-%d %H:%M:%S %Z')}\n")
        return True
    return False


def give_lock(path: Path) -> None:
    """Mute the speaker, then remove the lock only if its owner line is ours."""
    sys.path.insert(0, str(ROOT / "host"))
    import macaudio

    try:
        spk = macaudio.coreaudio_device("MacBook Pro Speakers")
        macaudio.output_mute(spk, True)
        print(f"speaker muted: {int(macaudio.output_mute(spk))}", flush=True)
    finally:
        owner = path / "owner"
        if owner.exists() and owner.read_text().startswith(LOCK_OWNER):
            owner.unlink()
            path.rmdir()
            print("audio lock given back", flush=True)
        else:
            print("audio lock not ours, left alone", flush=True)


def main(argv: list[str]) -> int:
    if len(argv) in (2, 3) and argv[0] == "rescore" and (len(argv) == 2 or argv[1] == "--legacy"):
        return rescore(argv[-1], legacy=len(argv) == 3)
    opts = argv
    if len(opts) % 2 or any(k not in ("--out", "--amendment", "--lock") for k in opts[::2]):
        print(__doc__)
        return 2
    args = dict(zip(opts[::2], opts[1::2]))
    out = args.get("--out", "evidence/prereg-2026-12-11/live")
    if "--amendment" in args:
        prereg2.set_amendment(args["--amendment"])
    why = prereg2.preflight()
    if why:
        print(f"live_counted: refused: {why}")
        return 2
    out_dir = ROOT / out
    if out_dir.exists() and any(out_dir.iterdir()):
        print(f"live_counted: refused: {out} already holds files; counted runs go to a new folder")
        return 2
    want = None
    if "--amendment" in args:
        hdr = stack_from_build(out_dir)
        if isinstance(hdr, str):
            print(f"live_counted: refused: {hdr}")
            return 2
        print("\n".join(hdr), flush=True)
        want = wanted(out_dir)
    child = {}
    lock = Path(args["--lock"]) if "--lock" in args else None
    if lock is not None and not take_lock(lock):
        print(f"live_counted: refused: the audio lock {lock} stayed held for 30 min")
        return 2
    try:
        for cabin, music in SETS:
            for k in range(1, RUNS + 1):
                tag = f"{cabin}-{k}"
                p = subprocess.run([sys.executable, "-I", str(ROOT / "tests" / "target" / "live.py"), "--tag", tag,
                                    "--music", music, "--siren-plays", "3", "--listen-seconds", "20", "--outdir", out],
                                   cwd=ROOT, capture_output=True, text=True)
                child[tag] = str(p.returncode)
                print(f"{tag}: child rc={p.returncode}", flush=True)
    finally:
        if lock is not None:
            give_lock(lock)
    rows, missing = score_runs(out_dir, out, want, child)
    for row in rows:
        print(" ".join(f"{k}={row.get(k, 'err')}" for k in FIELDS))
    print("\n".join(write(out_dir, rows)))
    invalid = sum(1 for row in rows if row.get("valid") != "1")
    if missing or invalid:
        print(f"live_counted: {missing} of {RUNS * len(SETS)} runs have no log; {invalid} are not valid")
    return 1 if missing or invalid else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
