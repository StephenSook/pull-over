#!/usr/bin/env python3
"""Host evaluation of the trend on the clips build_clips.py made (po_trend, no QNX):

    python3 -I ml/trend/host_eval.py <po_trend binary> <split> [--off] [po_trend settings ...]

<split> is dev, held-out or control. Prints one line per clip and the score.py result. Used to
choose the trend's settings on dev clips only; it is not a counted run.
Prototype, not for real-world use.
"""
import csv, json, os, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CLIPS = os.path.join(os.path.dirname(os.path.dirname(HERE)), "ml", "data", "trend", "clips")


def blocks(binary, clip, extra):
    cmd = [binary, os.path.join(CLIPS, clip)] + extra
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    return [(line.split()[1], line.split()[4]) for line in out.splitlines()]


def main():
    binary, split = sys.argv[1], sys.argv[2]
    extra = sys.argv[3:]
    pass_by, controls = {}, {}
    for r in csv.DictReader(open(os.path.join(HERE, "truth.csv"))):
        if r["accepted"] != "yes" or r["split"] != split and not (split == "control" and r["kind"] != "pass-by"):
            continue
        b = blocks(binary, r["clip"], extra)
        if r["kind"] == "pass-by":
            pass_by[r["clip"]] = (b, float(r["t_lo"]), float(r["t_hi"]))
        else:
            controls[r["clip"]] = b
    res = score.score(pass_by, controls)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
