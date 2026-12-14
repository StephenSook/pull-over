#!/usr/bin/env python3
"""Lane PO-ML3's host scoring of the new clips: build 3 against the candidate, on po_sim
(docs/PREREG.md, section "Amendment 2026-12-12: lane PO-ML3").

  python3 -I ml/alarms-ml3/host_eval.py [--out D]    default evidence/prereg-2026-12-12-ml3/host

po_sim (tools/po_sim.cpp) runs the listener's C++ core (src/core) on the host without QNX.
See README.md for the source of clip 882918. We build po_sim from `git archive` for each
commit (build 3 at prereg_ml3.BASE and the candidate at HEAD). The clips are the guest's clips
(tests/target/prereg_ml3.py make), checked against their pins. The cases mirror the guest's:

  alarms   a<id>: the clip, with the stereo's song (song60) as the reference
           b<id>: the clip plus that song 80 samples late (the MIXED path), same reference
           conditions normal (reference, AI on), AI-off (reference, AI off),
           REFGATE=0 (no reference, AI on)
  alone    a_s<id>_<L>: a new siren clip, with song m01 as the reference; normal and AI-off
  sirens   <song>_s<id>_<L>: the clip plus the song (m01, n01) 80 samples late, the song as
           the reference; and watch_<song>: the song alone (m01, m16, n01) for 40 s;
           normal and AI-off
For alarm and siren clips the song starts 2 s before the replay. A raise
is a block that enters SIREN from neither SIREN nor CLEARING; a hit is a raise 0 to 8 blocks
after the onset (block 32); a false alarm is a raise in an alarm clip or a song alone.
Writes runs.csv, summary.txt and the build log. Exit 0 when the fresh-set parts of the merge
rule hold, 1 when they do not, 2 on a refusal.
"""
from __future__ import annotations

import concurrent.futures as cf
import csv
import hashlib
import json
import subprocess
import sys
import wave
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import prereg2  # noqa: E402
import prereg_ml3 as p3  # noqa: E402

SR = 16000
DELAY = 80        # samples: the MIXED path (ml/sim_eval.py DELAY)
SONG_START = 2 * SR
ONSET = prereg2.LEAD_BLOCKS
K = prereg2.K
FIELDS = ["build", "set", "cond", "case", "id", "kind", "situation", "song", "level", "blocks", "raises",
          "false_alarms", "hit", "near", "early", "lead"]


def read(path: Path):
    import numpy as np
    with wave.open(str(path), "rb") as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, SR):
            raise SystemExit(f"{path}: not 16 kHz mono PCM16")
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.int32)


def write(path: Path, x) -> None:
    import numpy as np
    y = np.clip(x, -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(y.tobytes())


def song_parts(song, n: int):
    """(reference, the song as it reaches the microphone) for n samples, the song already playing."""
    import numpy as np
    need = SONG_START + n
    if len(song) < need:
        song = np.concatenate([song, np.zeros(need - len(song), dtype=song.dtype)])
    ref = song[SONG_START:SONG_START + n]
    mic = song[SONG_START - DELAY:SONG_START - DELAY + n]
    return ref, mic


def build(commit: str, dst: Path) -> tuple[int, str]:
    src = dst / "src"
    subprocess.run(["rm", "-rf", str(dst)], check=False)
    src.mkdir(parents=True)
    tar = subprocess.Popen(["git", "-C", str(ROOT), "archive", "--format=tar", commit], stdout=subprocess.PIPE)
    x = subprocess.run(["tar", "-C", str(src), "-xf", "-"], stdin=tar.stdout, capture_output=True, text=True)
    tar.stdout.close()
    if tar.wait() != 0 or x.returncode != 0:
        return 1, f"git archive {commit} failed: {x.stderr}"
    log = f"built commit {commit}\n"
    for cmd in (["cmake", "-S", str(src), "-B", str(dst / "b"), "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release"],
                ["cmake", "--build", str(dst / "b"), "--target", "po_sim"]):
        p = subprocess.run(cmd, capture_output=True, text=True)
        log += f"$ {' '.join(cmd[:2])} ...\n{p.stdout[-1500:]}{p.stderr[-1500:]}rc={p.returncode}\n"
        if p.returncode != 0:
            return p.returncode, log
    return 0, log


def items(work: Path) -> list[dict]:
    """Every host case (one per condition), with its WAV files written to work/."""
    import numpy as np
    clipdir = p3.CLIPDIR
    song60 = read(clipdir / "alarms" / "song60.wav")
    songs = {s: read(clipdir / "sirens" / f"song-{s}-40s.wav") for s in ("m01", "m16", "n01")}
    kinds = {r["freesound_id"]: r["kind"] for r in p3.manifest()}
    out = []
    conds_ref = (("normal", True, True), ("AI-off", True, False))
    for r in p3.alarms():
        fid = r["freesound_id"]
        clip = read(clipdir / "alarms" / f"alarm-{fid}.wav")
        ref, ms = song_parts(song60, len(clip))
        write(work / f"alarm-{fid}.ref.wav", ref)
        write(work / f"alarm-{fid}.a.wav", clip)
        write(work / f"alarm-{fid}.b.wav", clip + ms)
        for situation in "ab":
            for cond, with_ref, ai in (*conds_ref, ("REFGATE=0", False, True)):
                out.append(dict(set="alarms", cond=cond, case=f"{situation}{fid}", id=fid, kind=kinds[fid],
                                situation=situation, song="song60", level="", onset=-1, ai=ai,
                                mic=f"alarm-{fid}.{situation}.wav", ref=f"alarm-{fid}.ref.wav" if with_ref else None))
    for o in p3.onsets():
        sid = o["freesound_id"]
        for level in p3.LEVELS:
            clip = read(clipdir / "sirens" / f"siren-s{sid}-{level}dBFS.wav")
            base = f"s{sid}_{level}"
            ref, _ = song_parts(songs["m01"], len(clip))
            write(work / f"alone-{base}.ref.wav", ref)
            write(work / f"alone-{base}.mic.wav", clip)
            for cond, _, ai in conds_ref:
                out.append(dict(set="alone", cond=cond, case=f"a_{base}", id=sid, kind="siren", situation="alone",
                                song="m01", level=str(level), onset=ONSET, ai=ai,
                                mic=f"alone-{base}.mic.wav", ref=f"alone-{base}.ref.wav"))
            for s in ("m01", "n01"):
                ref, ms = song_parts(songs[s], len(clip))
                write(work / f"mix-{s}-{base}.ref.wav", ref)
                write(work / f"mix-{s}-{base}.mic.wav", clip + ms)
                for cond, _, ai in conds_ref:
                    out.append(dict(set="sirens", cond=cond, case=f"{s}_{base}", id=sid, kind="siren",
                                    situation="mixed", song=s, level=str(level), onset=ONSET, ai=ai,
                                    mic=f"mix-{s}-{base}.mic.wav", ref=f"mix-{s}-{base}.ref.wav"))
    for s, x in songs.items():
        ms = np.zeros_like(x)
        ms[DELAY:] = x[:-DELAY]
        write(work / f"watch-{s}.ref.wav", x)
        write(work / f"watch-{s}.mic.wav", ms)
        for cond, _, ai in conds_ref:
            out.append(dict(set="sirens", cond=cond, case=f"watch_{s}", id="", kind="song", situation="watch",
                            song=s, level="", onset=-1, ai=ai, mic=f"watch-{s}.mic.wav", ref=f"watch-{s}.ref.wav"))
    return out


def run_case(binp: Path, work: Path, it: dict) -> dict:
    cmd = [str(binp), "--mic", str(work / it["mic"]), "--trace", "--onset", str(it["onset"]), "--hop", "8"]
    if it["ref"]:
        cmd += ["--ref", str(work / it["ref"])]
    if it["ai"]:
        cmd.append("--ai")
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit(f"po_sim failed rc={p.returncode} on {it['case']}: {p.stderr[-300:]}")
    lines = [json.loads(line) for line in p.stdout.splitlines() if line.startswith("{")]
    trace, final = [x for x in lines if "k" in x], lines[-1]
    raises, before = [], "LISTENING"
    for x in trace:
        if x["state"] == "SIREN" and before not in ("SIREN", "CLEARING"):
            raises.append(x["k"])
        before = x["state"]
    if len(raises) != final["warnings"]:
        raise SystemExit(f"{it['case']}: trace raises {len(raises)} != po_sim warnings {final['warnings']}")
    row = {k: v for k, v in it.items() if k in FIELDS}
    row.update(blocks=str(final["blocks"]), raises=" ".join(map(str, raises)))
    if it["onset"] >= 0:
        row.update(prereg2.onset_fields(raises, it["onset"]))
    else:
        row["false_alarms"] = str(len(raises))
    return row


def tally(rows: list[dict], b: str) -> dict[str, int]:
    mine = [r for r in rows if r["build"] == b]
    return {"alarm_false_alarms": sum(int(r["false_alarms"]) for r in mine if r["set"] == "alarms"),
            "fresh_siren_hits": sum(int(r["hit"]) for r in mine if r["set"] in ("sirens", "alone") and r.get("hit")),
            "songs_alone_false_alarms": sum(int(r["false_alarms"]) for r in mine if r["situation"] == "watch"),
            "cases": len(mine)}


def summarize(rows: list[dict]) -> tuple[int, list[str]]:
    lines = ["# Host scoring of the new clips with po_sim on the C++ core without QNX",
             "# Includes Freesound 882918, synthesised or processed to imitate a Doppler shift (ml/trend/README.md)."]
    planned = Counter()
    for set_name, conds in (("alarms", ("normal", "AI-off", "REFGATE=0")), ("alone", ("normal", "AI-off")),
                            ("sirens", ("normal", "AI-off"))):
        names = p3.expected(set_name)
        for cond in conds:
            for b in p3.BUILDS:
                planned.update((b, set_name, cond, name) for name in names)
                rs = [r for r in rows if r["build"] == b and r["set"] == set_name and r["cond"] == cond]
                if set_name == "alarms":
                    parts = []
                    for situation in "ab":
                        for kind in ("car", "other"):
                            sel = [int(r["false_alarms"]) for r in rs if r["situation"] == situation and r["kind"] == kind]
                            parts.append(f"{situation}-{kind}: false_alarms={sum(sel)} in {sum(1 for x in sel if x)} of {len(sel)}")
                    lines.append(f"{b} alarms {cond}: " + " | ".join(parts))
                else:
                    sir = [r for r in rs if r["situation"] in ("alone", "mixed")]
                    ws = {r["song"]: r["false_alarms"] for r in rs if r["situation"] == "watch"}
                    lines.append(f"{b} {set_name} {cond}: hits={sum(int(r['hit']) for r in sir)} of {len(sir)} "
                                 f"near={sum(int(r['near']) for r in sir)} early={sum(int(r['early']) for r in sir)}"
                                 + (" | songs alone: " + " ".join(f"{s}={v}" for s, v in sorted(ws.items())) if ws else ""))
    t = {b: tally(rows, b) for b in p3.BUILDS}
    a, c = t["b3"], t["ml3"]
    actual = Counter((r["build"], r["set"], r["cond"], r["case"]) for r in rows)
    checks = [("both builds scored every case", actual == planned and bool(planned)),
              ("new alarms: candidate false alarms strictly fewer", c["alarm_false_alarms"] < a["alarm_false_alarms"]),
              ("new sirens: candidate hits not fewer", c["fresh_siren_hits"] >= a["fresh_siren_hits"]),
              ("songs alone: raises no more", c["songs_alone_false_alarms"] <= a["songs_alone_false_alarms"])]
    lines += [f"# {b}: " + " ".join(f"{k}={v}" for k, v in t[b].items()) for b in p3.BUILDS]
    lines += [f"# host part of the merge rule: {'yes' if ok else 'NO'}  {what}" for what, ok in checks]
    ok = all(x for _, x in checks)
    lines.append(f"# host part result: {'PASS' if ok else 'FAIL'}")
    return (0 if ok else 1), lines


def main(argv: list[str]) -> int:
    out = ROOT / (argv[1] if len(argv) == 2 and argv[0] == "--out" else "evidence/prereg-2026-12-12-ml3/host")
    why = p3.preflight()
    if why:
        return prereg2.refuse(why)
    if out.exists() and any(out.iterdir()):
        return prereg2.refuse(f"{out.relative_to(ROOT)} already holds files")
    made = p3.make()
    for kind in p3.PINS:
        if made[kind] != p3.pins(kind):
            return prereg2.refuse(f"{kind} clips differ from their pins")
    commits = {"b3": prereg2.git("rev-parse", "--short", p3.BASE), "ml3": prereg2.git("rev-parse", "--short", "HEAD")}
    scratch = ROOT / "build-ml3-host"
    logs, bins = [], {}
    for b, commit in commits.items():
        rc, log = build(commit, scratch / b)
        logs.append(log)
        if rc != 0:
            print(log[-3000:])
            return prereg2.refuse(f"host build of {b} at {commit} failed")
        bins[b] = scratch / b / "b" / "po_sim"
    work = scratch / "clips"
    subprocess.run(["rm", "-rf", str(work)], check=False)
    work.mkdir(parents=True)
    its = items(work)
    rows = []
    with cf.ThreadPoolExecutor(8) as ex:
        for b in p3.BUILDS:
            for row in ex.map(lambda it: run_case(bins[b], work, it), its):
                row["build"] = b
                rows.append(row)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "runs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})
    code, lines = summarize(rows)
    head = [f"# builds: b3 = {commits['b3']} (build 3), ml3 = {commits['ml3']} (the candidate); po_sim built on "
            "the host from each commit's git archive",
            *(f"# po_sim {b} sha256 {hashlib.sha256(bins[b].read_bytes()).hexdigest()}" for b in p3.BUILDS),
            *(f"# clip {kind}/{n} sha256 {d}" for kind in p3.PINS for n, d in sorted(made[kind].items())),
            f"# cases per build: {len(its)}"]
    (out / "summary.txt").write_text("\n".join(head + lines) + "\n")
    (out / "build.log").write_text("\n".join(logs))
    print("\n".join(head[:3] + lines))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
