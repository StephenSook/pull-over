#!/usr/bin/env python3
"""Recount committed logs offline. With no arguments, check the original PREREG set."""
import argparse
import csv
import hashlib
import itertools
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path("evidence/prereg-manifest.json")
FIELDS = (
    "cond", "run", "c1_hit", "c1_early", "c1_lead", "c2_false_alarms",
    "c3_hit", "c3_early", "c3_lead", "c4_hit", "c4_early", "c4_lead",
    "c4_ref_lost", "blocks", "late", "dropped",
)
SUMMARY_FIELDS = {
    "c1_hits": "c1_hit", "c1_early": "c1_early", "c2_false_alarms": "c2_false_alarms",
    "c3_hits": "c3_hit", "c3_early": "c3_early", "c4_hits": "c4_hit",
    "c4_early": "c4_early", "c4_ref_lost": "c4_ref_lost",
    "blocks": "blocks", "late": "late", "dropped": "dropped",
}
RUN_HEADER = re.compile(r"^===== (\S+) run (\d+) rc=(\d+)$", re.M)
CASE_HEADER = re.compile(r"^== case ([1-4])$", re.M)
COUNTERS = ("blocks", "late", "dropped")


class Mismatch(ValueError):
    """The evidence did not match its protocol or another record."""


def one(pattern, content, where):
    matches = re.findall(pattern, content, re.M)
    if len(matches) != 1:
        raise Mismatch(f"{where}: expected one match for {pattern}, got {len(matches)}")
    return matches[0]


def check_ids(actual, expected, where):
    seen = set()
    for run_id in actual:
        if run_id in seen:
            raise Mismatch(f"{where}: duplicate run {run_id}")
        seen.add(run_id)
    for run_id, wanted in itertools.zip_longest(actual, expected):
        if run_id != wanted:
            raise Mismatch(f"{where}: expected run {wanted}, got {run_id}")


def check_row(actual, expected, where):
    for key in FIELDS:
        if actual.get(key) != expected[key]:
            raise Mismatch(f"{where}: {key}: expected {expected[key]!r}, got {actual.get(key)!r}")


def read_result(line, where):
    pairs = [token.split("=", 1) for token in line.split()]
    if any(len(pair) != 2 or not pair[1] for pair in pairs):
        raise Mismatch(f"{where}: malformed RESULT field")
    row = dict(pairs)
    if len(pairs) != len(FIELDS) or row.keys() != set(FIELDS):
        raise Mismatch(f"{where}: RESULT fields differ from the PREREG schema")
    return row


def replay_counts(text, case, spec, where):
    mode = "REPLAY" if case == "1" else "REPLAY+MIXED"
    clip = re.escape(spec["siren"]["guest_path"])
    first, _ = one(rf"^replay {clip} source={re.escape(mode)} first_seq=(\d+) blocks=([1-9]\d*)$",
                   text, where)
    one(r"^replay verdict expect=- final=\S+ rc=0$", text, where)
    final = one(r"^(replay final .+)$", text, where)
    counters = one(r" blocks=(\d+) late=(\d+) dropped=(\d+)$", final, where)
    siren = re.search(r"^event seq=(\d+) state=SIREN\b", text, re.M)
    lead = int(siren[1]) - int(first) - spec["onset_block"] if siren else None
    prefix = f"c{case}"
    return {
        f"{prefix}_hit": str(int(lead is not None and 0 <= lead <= spec["hit_window"])),
        f"{prefix}_early": str(int(lead is not None and lead < -spec["hit_window"])),
        f"{prefix}_lead": "none" if lead is None else str(lead),
    }, counters


def recount_run(body, condition, run, spec, where):
    sections = CASE_HEADER.split(body.split("== floodgen\n", 1)[0])
    skip_cut = condition in spec["case4_skipped"]
    expected_cases = ["1", "2", "3"] if skip_cut else ["1", "2", "3", "4"]
    if sections[1::2] != expected_cases or sections[0].strip():
        raise Mismatch(f"{where}: expected cases {expected_cases}, got {sections[1::2]}")
    cases = dict(zip(sections[1::2], sections[2::2]))
    row = {"cond": condition, "run": run}
    # The harness kept the watch counter but filtered out most watch samples.
    row["c2_false_alarms"] = one(
        r"^watch done samples=[1-9]\d* read_failures=0 siren_raises=(\d+)$",
        cases["2"], f"{where}, case 2",
    )
    # Final replay snapshots carry the cumulative counters. The run's starting
    # counters were not retained, so compare the last snapshot to RESULT.
    for case in ("1", "3") if skip_cut else ("1", "3", "4"):
        counts, counters = replay_counts(cases[case], case, spec, f"{where}, case {case}")
        row.update(counts)
    row.update(zip(COUNTERS, counters))
    row["c4_ref_lost"] = "n/a" if skip_cut else str(int(bool(re.search(r"\bref=LOST\b", cases["4"]))))
    if skip_cut:
        row.update(c4_hit="n/a", c4_early="n/a", c4_lead="n/a")
    recorded = read_result(one(r"^RESULT (.+)$", body, where), where)
    check_row(recorded, row, f"{where} RESULT")
    return row


def check_provenance(harness, spec, where):
    prefixes = {
        "image": r"# boot image: ",
        "song": r"song for case 2: .*? of ",
        "siren": rf"siren for cases 1, 3 and 4: {spec['onset_block']} blocks of silence, then ",
    }
    for key, prefix in prefixes.items():
        name, digest = one(rf"^{prefix}(\S+?)(?: \([^\n]+\))?,? sha256[ =]([0-9a-f]{{64}})$",
                           harness, f"{where}, {key} ID")
        item = spec[key]
        if (name, digest) != (item["name"], item["sha256"]):
            raise Mismatch(f"{where}: {key} name or SHA-256 differs from the manifest")
    one(r"^# rc: 0$", harness, where)


def check_lines(actual, expected, where):
    for lineno, (found, wanted) in enumerate(itertools.zip_longest(actual, expected), 1):
        if found != wanted:
            raise Mismatch(f"{where}, line {lineno}: expected {wanted!r}, got {found!r}")


def verify_set(root, name, spec):
    raw_path, harness_path = (root / spec[key] for key in ("raw_log", "harness_log"))
    raw, harness = raw_path.read_bytes(), harness_path.read_bytes()
    raw_text, harness_text = raw.decode(), harness.decode()
    sections = RUN_HEADER.split(raw_text)
    runs = list(zip(sections[1::4], sections[2::4], sections[3::4], sections[4::4]))
    expected_ids = [(cond, str(run)) for cond in spec["conditions"]
                    for run in range(1, spec["runs_per_condition"] + 1)]
    if not expected_ids or sections[0].strip():
        raise Mismatch(f"{spec['raw_log']}: expected a nonempty set of labelled runs")
    check_ids([(cond, run) for cond, run, _, _ in runs], expected_ids, spec["raw_log"])
    check_provenance(harness_text, spec, spec["harness_log"])
    rows = []
    for condition, run, rc, body in runs:
        where = f"{spec['raw_log']}, {condition} run {run}"
        if rc != "0":
            raise Mismatch(f"{where}: recorded run failed with rc={rc}")
        rows.append(recount_run(body, condition, run, spec, where))

    with (root / spec["runs_csv"]).open(encoding="utf-8", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        if reader.fieldnames != list(FIELDS):
            raise Mismatch(f"{spec['runs_csv']}: unexpected CSV header")
        csv_rows = list(reader)
    harness_rows = [read_result(line, spec["harness_log"])
                    for line in re.findall(r"^RESULT (.*)$", harness_text, re.M)]
    for path, recorded in ((spec["runs_csv"], csv_rows), (spec["harness_log"], harness_rows)):
        check_ids([(row["cond"], row["run"]) for row in recorded], expected_ids, path)
        for actual, expected in zip(recorded, rows):
            where = f"{path}, {expected['cond']} run {expected['run']}"
            if None in actual:
                raise Mismatch(f"{where}: extra CSV field")
            check_row(actual, expected, where)

    summary = [f"# {spec['platform']}",
               f"# per condition: totals over its runs (hits count runs with a warning within {spec['hit_window']} blocks)"]
    output = [f"{name}: verified {len(rows)} unique runs",
              "condition | runs | C1 hit/miss/early | C2 false alarms | C3 hit/miss/early | C4 hit/miss/early | C4 ref lost | blocks/late/dropped"]
    for cond in spec["conditions"]:
        group = [row for row in rows if row["cond"] == cond]
        totals = {label: sum(int(row[field]) for row in group if row[field] != "n/a")
                  for label, field in SUMMARY_FIELDS.items()}
        count = len(group)
        summary.append(f"{cond}: runs={count} " + " ".join(f"{key}={value}" for key, value in totals.items()))
        case_scores = []
        for case in (1, 3, 4):
            hits = totals[f"c{case}_hits"]
            early = totals[f"c{case}_early"]
            case_scores.append(f"{hits}/{count - hits}/{early}")
        c4 = "n/a" if cond in spec["case4_skipped"] else case_scores[2]
        lost = "n/a" if cond in spec["case4_skipped"] + spec["reference_disabled"] else totals["c4_ref_lost"]
        blocks = "/".join(str(totals[field]) for field in COUNTERS)
        output.append(f"{cond} | {count} | {case_scores[0]} | {totals['c2_false_alarms']} | "
                      f"{case_scores[1]} | {c4} | {lost} | {blocks}")
    check_lines((root / spec["summary"]).read_text(encoding="utf-8").splitlines(), summary, spec["summary"])
    harness_summary = one(r"^(# QNX [^\n]*\n[\s\S]*)\Z", harness_text, spec["harness_log"]).splitlines()
    check_lines(harness_summary, summary + [f"PREREG runs complete: {len(rows)} of {len(expected_ids)}"],
                f"{spec['harness_log']} summary")
    for content, key, path in ((raw, "raw_sha256", raw_path), (harness, "harness_sha256", harness_path)):
        if hashlib.sha256(content).hexdigest() != spec[key]:
            raise Mismatch(f"{path.relative_to(root)}: SHA-256 differs from the manifest")
    return output


def verify(root):
    sets = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    if not sets:
        raise Mismatch(f"{MANIFEST}: no counted sets")
    return [line for name, spec in sets.items() for line in verify_set(root, name, spec)]


def self_test(root):
    sets = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    spec = next(iter(sets.values()))
    with tempfile.TemporaryDirectory(prefix="po-evidence-") as tmp:
        copy = Path(tmp)
        paths = {MANIFEST}
        for entry in sets.values():
            paths.update(Path(entry[key]) for key in ("raw_log", "harness_log", "runs_csv", "summary"))
        for path in paths:
            (copy / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / path, copy / path)
        verify(copy)
        raw_path = copy / spec["raw_log"]
        original = raw_path.read_bytes()
        byte = original.index(b"po_floodgen")
        flipped = original[:byte] + bytes([original[byte] ^ 1]) + original[byte + 1:]
        second_run = list(RUN_HEADER.finditer(original.decode()))[1].start()
        for label, changed, reason in (
            ("flipped byte", flipped, "SHA-256"),
            ("dropped run", original.decode()[second_run:].encode(), "expected run"),
        ):
            raw_path.write_bytes(changed)
            try:
                verify(copy)
            except Mismatch as error:
                if reason not in str(error):
                    raise Mismatch(f"self-test {label}: wrong failure: {error}") from error
                print(f"self-test {label}: rejected ({error})")
            else:
                raise Mismatch(f"self-test {label}: accepted tampered evidence")


def published(root, selection):
    # -I omits the script folder. Keep the original single-file PREREG path independent.
    sys.path.append(str(ROOT / "tools"))
    import claims
    import recount

    results = {}
    for name in recount.SETS if selection == "all" else (selection,):
        try:
            if name == "prereg":
                facts = verify(root)
                recount.pins(root, name)
            else:
                facts, _ = recount.recount(root, name)
            claims.check(root, name, facts)
            results[name] = facts
        except (OSError, ValueError, KeyError, IndexError, TypeError, csv.Error) as error:
            raise Mismatch(f"{name} MISMATCH: {error}") from error
    if selection == "all":
        try:
            claims.devpost(root, results)
        except (OSError, ValueError) as error:
            raise Mismatch(f"docs/devpost/README.md MISMATCH: {error}") from error
    return results


def report(results):
    lines = []
    for name, facts in results.items():
        if name == "prereg":
            lines.extend(facts)
        elif name == "mac":
            for source, rows in facts.items():
                for row in rows:
                    hit = {None: "n/a", 0: "miss", 1: "hit"}[row["hit"]]
                    lines.append(f"mac {source} {row['tag']}: {hit}, false alarms={row['false_alarms']}, "
                                 f"NO_SOUND on stop={row['recovery']}")
        elif name == "live":
            for i, build in enumerate(facts, 1):
                for cabin, r in build.items():
                    lines.append(f"live build {i} {cabin}: {r['hits']}/{r['runs']} hits, "
                                 f"{r['fa']} false alarms in {r['runs']} runs ({r['affected']} affected)")
        else:
            if name in ("software", "mixed"):
                lines.append("Order: normal / AI off / gate off / both off")
            if name == "alarms":
                lines.append("False alarms: normal 1-3 / AI off / gate off")
            if name == "io-snd":
                lines.append("False alarms: siren = before playback, quiet and music = separate runs")
            if name == "software":
                lines.append("C1 = siren alone, C3 = under song, R1 = cut before onset, R2 = cut during warning")
            labels = {"software": ["build 1", "build 2", "build 3"],
                      "io-snd": ["set 1", "set 2", "set 3"],
                      "host": ["base AI off", "new AI off", "base AI on", "new AI on"]}
            for i, row in enumerate(facts if isinstance(facts, list) else [facts]):
                label = " " + labels[name][i] if name in labels else ""
                fields = [f"{k}={v}" for k, v in row.items()]
                if name == "software":
                    lines.append(f"{name}{label}: " + " ".join(fields[:7]))
                    lines.append("  " + " ".join(fields[7:14]))
                    lines.append("  " + " ".join(fields[14:]))
                else:
                    lines.append(f"{name}{label}: " + " ".join(fields))
            if name == "bench":
                lines.append("CANNOT RECOMPUTE duck medians. Only the three logged levels can be checked.")
        lines.append(f"{name} MATCH")
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="check two tampered copies")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--all", action="store_true")
    group.add_argument("selection", nargs="?", choices=("prereg", "software", "live", "alarms", "mixed",
                                                       "io-snd", "mac", "host", "bench"))
    args = parser.parse_args()
    try:
        selection = "all" if args.all else args.selection
        output = report(published(ROOT, selection)) if selection else verify(ROOT)
        if args.self_test:
            self_test(ROOT)
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print("\n".join(output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
