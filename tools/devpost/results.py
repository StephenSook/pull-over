"""Recount each bench experiment on the build that ran it."""

import csv
import re
from pathlib import Path

from capture import require

BUILD1 = "evidence/prereg-2026-12-11"
BUILD2 = BUILD1 + "-ml"
CURRENT = BUILD1 + "-ml2"
SOUND = "evidence/io-snd-live"
PENDING = {}

CONFIGS = ("normal", "REFGATE=0", "AI-off", "AI-off+REFGATE=0")
# Planned repeats in tests/target/prereg2.py and live_counted.py.
RUNS = ("1", "2", "3", "4", "5")


def excerpt(path, pattern):
    matches = re.findall(pattern, path.read_text(), flags=re.MULTILINE)
    require(len(matches) == 1, f"Expected one excerpt in {path}: {pattern}")
    return matches[0]


def read(path, fields, valid="valid", reason="why"):
    with path.open(newline="") as f:
        reader = csv.DictReader(f)
        columns = reader.fieldnames or []
        require(
            len(set(columns)) == len(columns)
            and {valid, reason, *fields.split()} <= set(columns),
            f"Check columns in {path}",
        )
        rows = list(reader)
    require(
        rows
        and all(
            None not in r
            and None not in r.values()
            and r[valid] == "1"
            and r[reason] == ""
            for r in rows
        ),
        f"Check invalid runs in {path}",
    )
    return rows


def count(rows, field):
    require(rows and all(r[field].isdecimal() for r in rows), f"Check {field}")
    return sum(int(r[field]) for r in rows)


def complete(actual, planned, label):
    require(
        planned and len(actual) == len(planned) and set(actual) == planned,
        f"Missing, duplicate or unexpected {label}",
    )


def mixed(folder):
    rows = read(folder / "mixed/runs.csv", "cond case song siren level hit")
    pins = folder.parents[1] / "tests/target/prereg_ml_clips.sha256"
    clips = re.findall(r" siren-(s\d+)-(\d+)dBFS\.wav$", pins.read_text(), re.MULTILINE)
    require(clips, "Missing siren clips")
    cases = {
        (f"{song}_{clip}_{level}", song, clip, f"-{level}dBFS")
        for song in ("m01", "n01")
        for clip, level in clips
    }
    cases.update((f"watch_{song}", song, "", "") for song in ("m01", "m16", "n01"))
    complete(
        [(r["cond"], r["case"], r["song"], r["siren"], r["level"]) for r in rows],
        {(c, *case) for c in CONFIGS for case in cases},
        "mixed cases",
    )
    sirens = [r for r in rows if r["siren"]]
    require(all(r["hit"] in ("0", "1") for r in sirens), "Bad clip outcome")
    groups = [[r for r in sirens if r["cond"] == c] for c in CONFIGS]
    hits = [count(group, "hit") for group in groups]
    require(hits[0] > hits[1] and hits[2] > hits[3], "Review stereo filter headline")
    return len(groups[0]), hits


def software(folder):
    rows = read(
        folder / "software/runs.csv",
        "cond run cb_false_alarms r1_lead r1_hit r1_ref_lost r2_up r2_ref_lost r2_dropped r2_final",
        "run_valid",
        "invalid_why",
    )
    complete(
        [(r["cond"], r["run"]) for r in rows],
        {(c, run) for c in CONFIGS for run in RUNS},
        "software runs",
    )
    # Gate-off r1 was unscored on build 1. Compare B separately by AI setting.
    on, off = [[r for r in rows if r["cond"] == c] for c in ("normal", "AI-off")]
    alarm = count(on, "cb_false_alarms")
    require(alarm == count(off, "cb_false_alarms"), "Split car alarm B by AI setting")
    if folder.name == Path(BUILD1).name:
        return {"alarm": alarm}

    gated = on + off
    held = sum(
        r["r2_up"] == r["r2_ref_lost"] == "1"
        and r["r2_dropped"] == "0"
        and r["r2_final"] == "SIREN"
        for r in gated
    )
    require(held == len(gated), "Review stereo survival headline and caption")
    window = int(excerpt(folder.parents[1] / "tests/target/prereg2.py", r"^K = (\d+)$"))
    lead = gated[0]["r1_lead"]
    require(
        lead.isdecimal()
        and int(lead) > window
        and all(
            r["r1_lead"] == lead and r["r1_hit"] == "0" and r["r1_ref_lost"] == "1"
            for r in gated
        ),
        "Review r1 misses after reference loss",
    )
    return {
        "alarm": alarm,
        "held": held,
        "cuts": len(gated),
        "lead": int(lead),
        "window": window,
        "hits": count(gated, "r1_hit"),
        "replays": len(gated),
    }


def live(folder):
    rows = read(
        folder / "live/live-runs.csv", "tag cabin false_alarms", reason="invalid_why"
    )
    complete(
        [(r["tag"], r["cabin"]) for r in rows],
        {(f"{c}-{n}", c) for c in ("room", "music") for n in RUNS},
        "live runs",
    )
    music = [r for r in rows if r["cabin"] == "music"]
    return count(music, "false_alarms"), len(music)


def heldout(folder):
    rows = read(
        folder / "heldout/runs.csv", "cond run case id kind situation false_alarms"
    )
    # The pre-registered passes in tests/target/prereg_ml2.py, in order.
    passes = [
        ("normal", "1"),
        ("normal", "2"),
        ("normal", "3"),
        ("AI-off", "1"),
        ("REFGATE=0", "1"),
    ]
    with (folder.parents[1] / "ml/alarms-ml2/manifest.csv").open(newline="") as f:
        alarms = [
            (r["freesound_id"], r["kind"])
            for r in csv.DictReader(f)
            if r["split"] == "heldout"
        ]
    planned = {
        (c, run, s + key, key, kind, s)
        for c, run in passes
        for key, kind in alarms
        for s in ("a", "b")
    }
    complete(
        [
            (r["cond"], r["run"], r["case"], r["id"], r["kind"], r["situation"])
            for r in rows
        ],
        planned,
        "held-out cases",
    )
    totals = [
        count([r for r in rows if (r["cond"], r["run"]) == p], "false_alarms")
        for p in passes
    ]
    require(all(totals), "Review held-out FAIL and per-pass wording")
    return len(rows), len(planned), totals[:-1], totals[-1]


def sound_sets(folder):
    # No CSV here. The per-run table marks validity. A valid run can fail.
    table = (folder / "README.md").read_text().split("## Trial runs")[0]
    records = {}
    for line in table.splitlines():
        if not line.startswith("| `"):
            continue
        cells = [s.strip() for s in line.strip("|").split("|")]
        tag = cells[0].strip("`")
        require(len(cells) == 6 and tag not in records, f"Check io-snd row {tag}")
        records[tag] = cells[1:3]

    invalid = {"music-1", "music-3"}
    require(
        set(records)
        == {p.stem.removeprefix("live-") for p in folder.glob("live-*.log")},
        "Mismatch between io-snd runs and logs",
    )
    require(
        {tag for tag, (valid, _) in records.items() if valid.startswith("no:")}
        == invalid,
        "Review io-snd replacements",
    )
    sets = {}
    for number, prefix in enumerate(("", "set2-", "set3-"), 1):
        totals = {}
        for kind in ("siren", "quiet", "music"):
            runs = RUNS if kind == "siren" else RUNS[:3]
            if number == 1 and kind == "music":
                runs = ("2", "r1", "r2")
            total = 0
            for run in runs:
                tag = f"{prefix}{kind}-{run}"
                valid, reported = records.pop(tag, (None, None))
                require(valid == "yes", f"Check io-snd validity for {tag}")
                path = folder / f"live-{tag}.log"
                excerpt(path, rf"^# test: .* tag: {tag}  kind: {kind}$")
                alarms = excerpt(
                    path,
                    r"^(?:PASS|FAIL) no SIREN raised while no siren was played \(false alarms\): (\d+) raised\b",
                )
                require(alarms == reported, f"Check io-snd count for {tag}")
                total += int(alarms)
            totals[kind] = total
        sets[number] = totals
    require(set(records) == invalid, "Unexpected io-snd runs")
    return sets


def results(folder):
    """Return only the counts used from this evidence folder."""
    if folder.name == Path(SOUND).name:
        return sound_sets(folder)
    if folder.name == Path(BUILD2).name:
        return {"mixed": mixed(folder)}
    if folder.name == Path(BUILD1).name:
        return software(folder)
    require(folder.name == Path(CURRENT).name, f"Unknown evidence folder {folder}")
    return {**software(folder), "music": live(folder), "heldout": heldout(folder)}
