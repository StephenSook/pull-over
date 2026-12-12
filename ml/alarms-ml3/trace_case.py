"""Print po_sim's per-block trace for one of lane PO-ML3's host alarm cases, around each raise.

Usage (after `python3 -I ml/alarms-ml3/host_eval.py` has built po_sim for both builds):
  python3 -I ml/alarms-ml3/trace_case.py <b3|ml3> <alarm id> <a|b|s> <normal|AI-off|REFGATE=0> [blocks before]

The case is built exactly as host_eval.py builds it (same clip, same song60 reference, the song
80 samples late in a `b` case). Situation `s` is the song part of a `b` case alone, with no
alarm: it shows which raises the song makes by itself. Each raise prints the blocks before it and the raise block.
A tool for reading why a raise happened; it scores nothing.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import host_eval as h  # noqa: E402

p3 = h.p3


def main(argv: list[str]) -> int:
    if len(argv) not in (4, 5) or argv[0] not in ("b3", "ml3") or argv[2] not in ("a", "b", "s") \
            or argv[3] not in ("normal", "AI-off", "REFGATE=0"):
        print(__doc__)
        return 2
    build, fid, situation, cond = argv[:4]
    before = int(argv[4]) if len(argv) == 5 else 10
    found = sorted((h.ROOT / "build-ml3-host" / build).rglob("po_sim"))
    binp = next((f for f in found if f.is_file()), None)
    if binp is None:
        print(f"no po_sim under build-ml3-host/{build}: run host_eval.py first")
        return 1
    song60 = h.read(p3.CLIPDIR / "alarms" / "song60.wav")
    clip = h.read(p3.CLIPDIR / "alarms" / f"alarm-{fid}.wav")
    ref, ms = h.song_parts(song60, len(clip))
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        h.write(work / "mic.wav", {"a": clip, "b": clip + ms, "s": ms}[situation])
        h.write(work / "ref.wav", ref)
        cmd = [str(binp), "--mic", str(work / "mic.wav"), "--trace", "--onset", "-1", "--hop", "8"]
        if cond != "REFGATE=0":
            cmd += ["--ref", str(work / "ref.wav")]
        if cond != "AI-off":
            cmd.append("--ai")
        p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        print(f"po_sim failed rc={p.returncode}: {p.stderr[-300:]}")
        return 1
    trace = [json.loads(x) for x in p.stdout.splitlines() if x.startswith("{") and '"k"' in x]
    print(f"# build {build}, alarm {fid}, case {situation}{fid}{' (song part only)' if situation == 's' else ''}, {cond}; po_sim {binp.relative_to(h.ROOT)}")
    state, raises = "LISTENING", 0
    for i, x in enumerate(trace):
        if x["state"] == "SIREN" and state not in ("SIREN", "CLEARING"):
            raises += 1
            print(f"# raise {raises} at block {x['k']}")
            for y in trace[max(0, i - before): i + 1]:
                print(json.dumps(y))
        state = x["state"]
    print(f"# raises: {raises}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
