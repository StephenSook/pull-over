#!/usr/bin/env python3
"""Choose lane PO-ML3's new test clips from the search results, by a fixed title rule.

  python3 -I ml/alarms-ml3/select.py ml/alarms-ml3/candidates.csv ml/alarms-ml3/selection.txt

Written before the candidates were read. No audio is fetched and no detector runs. In the
order of candidates.csv (group, query, page, rank), a result is chosen if:
  1. its Freesound id has not been used before: not in ml/alarms-ml2 (manifest, excluded,
     selection), not the counted car alarms 733086 and 523685, not chosen already here;
  2. its title (lower case) has a word of its group (WANT) and no word of AVOID;
  3. its query has not yet given PER_QUERY clips, and its group is not full (CAP).
The group of a clip is the group of the first query that found it.
"""
import csv, re, sys
from pathlib import Path

ML2 = Path(__file__).resolve().parents[1] / "alarms-ml2"
PER_QUERY = 2
CAP = {"car": 10, "other": 20, "siren": 14}
WANT = {
    "car": r"\b(car|vehicle|auto|motorcycle|motorbike)\b.*\balarm|\balarm\b.*\b(car|vehicle|auto)\b",
    "other": r"alarm|beep|beeper|beeping|buzzer|klaxon|bell|chirp|detector|reversing|backing|crossing|timer",
    "siren": r"siren",
}
AVOID_ALL = (r"music|song|synth|loop|remix|slowed|stretch|reversed|pitch|sci-?fi|game|8-?bit|chiptune|cartoon"
             r"|toy|fake|imitat|mouth|voice|vocal|whistle|ringtone|notification|ui\b|interface|pack|edit")
AVOID = {
    "car": AVOID_ALL + r"|siren|police|ambulance|emergency|fire ?truck|fire ?engine",
    "other": AVOID_ALL + r"|siren|police|ambulance|emergency|fire ?truck|fire ?engine|\bcar\b|vehicle",
    "siren": AVOID_ALL + r"|air ?raid|tornado|civil|defen[cs]e|warning siren|nuclear|ww2|wwii|alarm clock|horn only",
}


def used() -> set[str]:
    out = {"733086", "523685"}
    for name in ("manifest.csv", "excluded.csv"):
        with open(ML2 / name, newline="") as f:
            out |= {r["freesound_id"] for r in csv.DictReader(f)}
    for line in (ML2 / "selection.txt").read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            out.add(line.split()[1])
    return out


def main() -> int:
    seen = used()
    taken = {g: 0 for g in CAP}
    per_query: dict[tuple[str, str], int] = {}
    lines = ["# group id  (chosen by ml/alarms-ml3/select.py from candidates.csv, before any audio was fetched)"]
    with open(sys.argv[1], newline="") as f:
        for r in csv.DictReader(f):
            g, sid, title = r["group"], r["id"], r["title"].lower()
            if not sid or sid in seen:
                continue
            seen.add(sid)  # first query to find a clip owns it, chosen or not
            if not re.search(WANT[g], title) or re.search(AVOID[g], title):
                continue
            key = (g, r["query"])
            if per_query.get(key, 0) >= PER_QUERY or taken[g] >= CAP[g]:
                continue
            per_query[key] = per_query.get(key, 0) + 1
            taken[g] += 1
            lines.append(f"{g} {sid}")
    Path(sys.argv[2]).write_text("\n".join(lines) + "\n")
    print(taken)
    return 0


if __name__ == "__main__":
    sys.exit(main())
