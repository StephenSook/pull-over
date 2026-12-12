"""Project verified results to counts and states for /evidence. No private log text."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "tools"))
from recount import CONDITIONS, held, prereg_ml2, recount


def project(root):
    # Each row has its source identity and additive outcomes. The browser never
    # reads an aggregate as a run. Expected totals come from the CLI separately.
    data, totals = {}, {}

    def group(key, rows, expected):
        data[key] = rows
        totals[key] = [len(rows), *expected]

    facts, builds = recount(root, "software")
    for i, (f, runs) in enumerate(zip(facts, builds), 1):
        for j, condition in enumerate(CONDITIONS):
            group(f"software{i}_{j}", [
                [r["cond"] + "/" + r["run"], int(r["run_valid"]), int(r["c1_hit"]),
                 int(r["c2_false_alarms"]), int(r["c3_hit"] == "1"), int(r["c3_hit"] != "err"),
                 int(r["r1_hit"] == "1"), int(r["r1_hit"] != "err"), int(held(r)),
                 int(r["ca_false_alarms"]), int(r["cb_false_alarms"])] for r in runs if r["cond"] == condition
            ], [f["valid"] // len(CONDITIONS), *[f[k][j] for k in ("c1", "song", "c3", "c3_valid", "r1", "r1_valid",
                                               "r2_held", "car_a", "car_b")]])

    facts, builds = recount(root, "live")
    for i, (f, runs) in enumerate(zip(facts, builds), 1):
        for cabin in ("room", "music"):
            group(f"{cabin}{i}", [[r["tag"], int(r["hit"]), int(r["false_alarms"])]
                                  for r in runs if r["cabin"] == cabin], [f[cabin]["hits"], f[cabin]["fa"]])

    facts, runs = recount(root, "alarms")
    for i, p in enumerate(prereg_ml2.PLAN):
        group(f"alarms{i}", [[r["case"], int(r["valid"]), int(r["false_alarms"])]
                             for r in runs if (r["cond"], int(r["run"])) == p],
              [facts["planned"] // len(prereg_ml2.PLAN), facts["passes"][i]])

    group("otherAlarms", [[r["case"], int(int(r["false_alarms"]) > 0)] for r in runs
                          if r["cond"] == "REFGATE=0" and r["situation"] == "a" and r["kind"] == "other"],
          [facts["other_raised"]])

    facts, runs = recount(root, "mixed")
    for i, c in enumerate(CONDITIONS):
        group(f"mixed{i}", [[r["case"], int(r["hit"] or 0), int(bool(r["siren"])),
                            int(r["false_alarms"] or 0)] for r in runs if r["cond"] == c],
              [facts["hits"][i], facts["n"], facts["song_alarms"][i]])

    facts, sets = recount(root, "io-snd")
    for i, (f, runs) in enumerate(zip(facts, sets), 1):
        group(f"sound{i}", [[r["tag"], r["hit"] or 0, int(r["hit"] is not None),
                             *(r["false_alarms"] if kind in r["tag"] else 0 for kind in ("siren", "quiet", "music")),
                             r["recovery"]] for r in runs],
              [f["hits"], f["sirens"], f["siren"], f["quiet"], f["music"], f["recovery"]])

    facts, runs = recount(root, "mac")
    for i, r in enumerate(runs):
        group(f"mac{i}", [[r["tag"], r["hit"] or 0, r["false_alarms"]]],
              [facts["mic16k"][i]["hit"] or 0, facts["mic16k"][i]["false_alarms"]])

    rows = (json.dumps(data, separators=(",", ":")) + "\n").encode()
    manifest = dict(sha256=hashlib.sha256(rows).hexdigest(), totals=totals)
    return {"public/evidence/later.json": rows,
            "src/evidence/later-totals.json": (json.dumps(manifest) + "\n").encode()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for file, content in project(ROOT).items():
        path = ROOT / "web/site" / file
        if args.check:
            if path.read_bytes() != content:
                sys.exit(f"MISMATCH {file}")
            print(f"MATCH {file}")
        else:
            path.write_bytes(content)


if __name__ == "__main__":
    main()
