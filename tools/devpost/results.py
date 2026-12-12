"""Read counts from the paired bench trials. Never pool the three experiments."""

import csv
import re

from capture import require

# Rebuild these boards after the replacement sets land. A different schema
# needs a reviewed adapter, not a zero or an inferred pass.
PENDING = {
    "r1 reference loss": ("gallery-13-scope",),
    "car alarm B": ("gallery-13-scope",),
    "over-the-air false alarms": ("gallery-13-scope",),
    "stereo cuts and mixed sirens": (
        "gallery-05-stereo",
        "gallery-11-results",
        "inline-4-results",
        "gallery-12-scorecard",
        "inline-5-scorecard",
    ),
    "io-snd audio path": (
        "gallery-10-architecture",
        "inline-3-architecture",
        "gallery-13-scope",
    ),
}
CURRENT = "evidence/prereg-2026-12-11-ml"


def read(path, valid):
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    require(
        rows and all(row[valid] == "1" for row in rows), f"Check invalid runs in {path}"
    )
    return rows


def count(rows, field):
    values = [int(r[field]) for r in rows]
    require(values and min(values) >= 0, field)
    return sum(values)


def paired(rows, key, groups):
    sets = []
    for group in groups:
        subset = [r for r in rows if r["cond"] == group]
        ids = {r[key] for r in subset}
        require(ids and len(ids) == len(subset), f"Missing or duplicate {group} {key}")
        sets.append(ids)
    require(all(s == sets[0] for s in sets), f"Unpaired {key}")
    return len(sets[0])


def results(folder):
    mixed = read(folder / "mixed/runs.csv", "valid")
    clips = [r for r in mixed if r["siren"]]
    configs = ["normal", "REFGATE=0", "AI-off", "AI-off+REFGATE=0"]
    total = paired(clips, "case", configs)
    require(all(c["hit"] in ("0", "1") for c in clips), "Bad clip outcome")
    hits = [count([c for c in clips if c["cond"] == group], "hit") for group in configs]

    software = read(folder / "software/runs.csv", "run_valid")
    paired(software, "run", configs)
    normal = [r for r in software if r["cond"] == "normal"]
    gated = [r for r in software if r["cond"] in ("normal", "AI-off")]
    held = sum(
        r["r2_up"] == r["r2_ref_lost"] == "1"
        and r["r2_dropped"] == "0"
        and r["r2_final"] in ("SIREN", "CLEARING")
        for r in gated
    )
    require(
        all(r["r1_ref_lost"] == "1" and r["r1_hit"] in ("0", "1") for r in gated),
        "Review missing reference loss or invalid hit",
    )
    # The hit window ends at K in tests/target/prereg2.py.
    require(
        all(r["r1_lead"].isdigit() and int(r["r1_lead"]) > 8 for r in gated),
        "Review the late warning wording on slide 13",
    )
    air = read(folder / "live/live-runs.csv", "valid")
    music = [r for r in air if r["cabin"] == "music"]
    require(len({r["tag"] for r in music}) == len(music), "Duplicate music run")
    limits = [
        f"<b>{count(gated, 'r1_hit')} hits in {len(gated)} replays</b> after stereo signal loss. Music played on. Warnings came late.",
        f"<b>{count(normal, 'cb_false_alarms')} false alarms in {len(normal)} replays</b> of car alarm B with normal settings.",
        f"<b>{count(music, 'false_alarms')} false alarms in {len(music)} tests</b> with music from the Mac speaker to the mic.",
    ]
    require(held == len(gated), "Review the stereo survival headline and caption")
    require(hits[0] > hits[1] and hits[2] > hits[3], "Review stereo filter headline")
    return total, hits, held, len(gated), limits


def excerpt(path, pattern):
    matches = re.findall(pattern, path.read_text(), flags=re.MULTILINE)
    require(len(matches) == 1, f"Expected one excerpt in {path}: {pattern}")
    return matches[0]
