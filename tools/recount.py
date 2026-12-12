"""Read-only host recounts. Use the harness scoring functions, never its run/write paths."""
import csv
import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests/target"))
import live_counted
import prereg2
import prereg_ml
import prereg_ml2

BUILDS = ["prereg-2026-12-11" + suffix for suffix in ("", "-ml", "-ml2")]
CONDITIONS = prereg2.CONDITIONS
SETS = ("prereg", "software", "live", "alarms", "mixed", "io-snd", "mac", "host", "bench")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pins(root, name):
    files = json.loads((root / "tools/evidence-sha256.json").read_text())[name]
    require(files, f"{name}: empty file list")
    for path, digest in files.items():
        require(hashlib.sha256((root / path).read_bytes()).hexdigest() == digest,
                f"{path}: SHA-256 mismatch")


def match(pattern, text):
    values = re.findall(pattern, text, re.M)
    require(len(values) == 1, f"expected one {pattern}, found {len(values)}")
    return values[0]


def compare(folder, rows, summary, prefix=""):
    """Both the individual CSV cells and the totals must reproduce."""
    with (folder / (prefix + "runs.csv")).open(newline="", encoding="utf-8") as f:
        recorded = list(csv.DictReader(f, strict=True))
    require(len(rows) == len(recorded) > 0, f"{folder}: wrong row count")
    for i, (actual, expected) in enumerate(zip(rows, recorded), 1):
        require(actual == expected, f"{folder}: score differs from CSV row {i}")
    require(summary == (folder / (prefix + "summary.txt")).read_text().splitlines(),
            f"{folder}: totals differ from summary")


def batches(folder, plan):
    raw = (folder / "raw.log").read_text()
    parts = re.findall(r"^===== (\S+)(?: run (\d+))? rc=(\d+)\n(.*?)(?=^===== |\Z)", raw, re.M | re.S)
    require([(c, int(k or 0)) for c, k, _, _ in parts] == plan, f"{folder}: missing or duplicate run")
    for c, k, rc, body in parts:
        require(rc == "0", f"{folder}: {c} {k} rc={rc}")
        yield c, int(k or 0), body


def lengths(header):
    return {n: int(b) for n, b in re.findall(r"^# clip-blocks (\S+) (\d+)$", header, re.M)}


def total(rows, field):
    return sum(int(r[field]) for r in rows)


def software(folder, build):
    blocks = lengths((folder / "harness.log").read_text())
    # Only build 3 recorded lengths. Never fall back to legacy scoring for it.
    require(set(blocks) == (set(prereg2.pins()) if build == 3 else set()), "software clip lengths")
    plan = [(c, k) for c in CONDITIONS for k in range(1, 6)]
    rows = [prereg2.score_block(c, k, 0, body, blocks or None) for c, k, body in batches(folder, plan)]
    compare(folder, rows, prereg2.summarize(rows))
    require(total(rows, "run_valid") == len(plan), "invalid software run")
    return rows


def software_counts(rows):
    groups = [[r for r in rows if r["cond"] == c] for c in CONDITIONS]
    def counts(field):
        return [sum(int(r[field]) for r in g if r[field].isdigit()) for g in groups]

    return dict(valid=total(rows, "run_valid"), c1=counts("c1_hit"), song=counts("c2_false_alarms"),
                c3=counts("c3_hit"), c3_valid=[sum(r["c3_hit"] != "err" for r in g) for g in groups],
                early=counts("c3_early"), c3_lead=unique_lead(groups[0], "c3_lead"),
                r1=counts("r1_hit"), r1_valid=[sum(r["r1_hit"] != "err" for r in g) for g in groups],
                r1_lead=unique_lead([r for r in rows if r["r1_hit"] != "err"], "r1_lead"),
                r1_lost=counts("r1_ref_lost"), r2_up=counts("r2_up"), r2_lost=counts("r2_ref_lost"),
                r2_drops=counts("r2_dropped"),
                r2_held=[sum(held(r) for r in g) for g in groups],
                car_a=counts("ca_false_alarms"), car_b=counts("cb_false_alarms"),
                car_b_runs=[sum(int(r["cb_false_alarms"]) > 0 for r in g) for g in groups])


def held(r):
    return (r["r2_up"] == r["r2_ref_lost"] == "1" and r["r2_dropped"] == "0"
            and r["r2_final"] == "SIREN")


def unique_lead(rows, key):
    values = {int(r[key]) for r in rows}
    require(len(values) == 1, f"{key}: leads differ")
    return values.pop()


def alarms(folder):
    head = (folder / "harness.log").read_text()
    guest = match(r"^# guest clip folder: (\S+)$", head)
    blocks = lengths(head)
    hashes = dict(re.findall(r"^# clip (\S+) sha256 ([0-9a-f]{64})$", head, re.M))
    require(not prereg_ml2.pins_match_manifest() and hashes == prereg_ml2.pins()
            and set(blocks) == {r["freesound_id"] for r in prereg_ml2.heldout()}, "alarm clip pins")
    rows = []
    for c, k, body in batches(folder, prereg_ml2.PLAN):
        rows.extend(prereg_ml2.score(body, c, k, 0, guest, blocks))
    rc, line = prereg_ml2.verdict(rows)
    require(rc == 0, line)
    compare(folder, rows, prereg_ml2.summarize(rows) + [line])
    return rows


def alarm_counts(rows):
    passes = [total([r for r in rows if (r["cond"], int(r["run"])) == p], "false_alarms")
              for p in prereg_ml2.PLAN]
    other = [r for r in rows if r["cond"] == "REFGATE=0" and r["situation"] == "a" and r["kind"] == "other"]
    return dict(valid=total(rows, "valid"), planned=len(prereg_ml2.planned()) * len(passes),
                car=len({r["id"] for r in rows if r["kind"] == "car"}), other=len(other),
                passes=passes, other_raised=sum(int(r["false_alarms"]) > 0 for r in other),
                result="FAIL" if any(passes) else "PASS")


def mixed(folder):
    expected = prereg_ml.planned(prereg_ml.pins())
    rows = []
    for c, _, body in batches(folder, [(c, 0) for c in CONDITIONS]):
        group = prereg_ml.score(body, c)
        require(sorted(r["case"] for r in group) == sorted(expected), f"{c}: incomplete MIXED pass")
        for r in group:
            r.setdefault("why", "")
        rows.extend(group)
    require(total(rows, "valid") == len(rows), "invalid MIXED case")
    compare(folder, rows, prereg_ml.summarize(rows, expected))
    return rows


def mixed_counts(rows, folder):
    kat = re.findall(r"^#(\d+) label=\d want\s+(-?\d+)\s+(-?\d+) got\s+(-?\d+)\s+(-?\d+).* input=EXACT$",
                     (folder / "kat.log").read_text(), re.M)
    require([int(r[0]) for r in kat] == list(range(32)), "missing KAT record")
    clips = [[r for r in rows if r["cond"] == c and r["siren"]] for c in CONDITIONS]
    songs = [[r for r in rows if r["cond"] == c and not r["siren"]] for c in CONDITIONS]
    segments = {r["siren"] for r in clips[0]}
    raised = {r["siren"] for group in clips[:2] for r in group if r["lead"] != "none"}
    return dict(valid=total(rows, "valid"), kat=sum(r[1:3] == r[3:] for r in kat), kat_n=len(kat),
                segments=len(segments), silent=len(segments - raised), n=len(clips[0]),
                hits=[total(g, "hit") for g in clips], songs=len(songs[0]),
                song_alarms=[total(g, "false_alarms") for g in songs],
                songs_raised=[sum(int(r["false_alarms"]) > 0 for r in g) for g in songs])


def live_run(folder, tag, played, snd=False):
    """Recover window boundaries from the log. Count new raises in the ordered stream."""
    log = (folder / f"live-{tag}.log").read_text()
    rows = [json.loads(line) for line in (folder / f"live-{tag}-stream.jsonl").read_text().splitlines()]
    states = {r["seq"]: r for r in rows}
    require(list(states) == sorted(r["seq"] for r in rows), f"{tag}: unordered stream")

    def raises(start, end, live_only=False):
        prev = states[start]["state"]
        n = 0
        for seq, row in states.items():
            if start < seq <= end:
                if prev != "SIREN" and row["state"] == "SIREN" and (not live_only or row["source"] == "LIVE"):
                    n += 1
                prev = row["state"]
        return n

    lo, hi, size = map(int, match(r"^stream objects (\d+)\.\.(\d+): (\d+);", log))
    require(sum(lo <= s <= hi for s in states) == size > 0, f"{tag}: incomplete listening window")
    fa = raises(lo - 1, hi)
    require(fa == int(match(r"false alarms\): (\d+) raised", log)), f"{tag}: false alarms")
    hit = None
    if played:
        start, end, reported = map(int, match(r"between stream seq (\d+) and (\d+); .*raises (\d+)", log))
        n = raises(start, end, True)
        require(end in states and n == reported, f"{tag}: siren window")
        hit = int(n > 0)
    late, dropped = map(int, match(r"^our counters .* late=(\d+) dropped=(\d+)$", log))
    if snd:
        lost = int(match(r"^PASS the stream shows NO_SOUND once io-snd is gone: seq=(\d+)", log))
        back = int(match(r"^PASS SLM restarted io-snd and the stream came back LIVE: seq=(\d+)", log))
        recovered = (lost < back and states[lost]["state"] == "NO_SOUND"
                     and states[back]["source"] == "LIVE" and states[back]["state"] != "NO_SOUND"
                     and all(s in log for s in ("PASS io-snd was killed", "PASS the input stays back",
                                                "PASS SLM lists po-io-snd ACTIVE after the restart")))
        failures = re.findall(r"^FAIL (.*)$", log, re.M)
        require(all(f.startswith(("no SIREN raised", "SIREN raised with source LIVE")) for f in failures),
                f"{tag}: failed prerequisite")
    else:
        stop = int(match(r"^PASS the stream shows NO_SOUND when the live input stops.*first seq=(\d+)", log))
        recovered = states[stop]["state"] == "NO_SOUND"
    return dict(tag=tag, false_alarms=fa, hit=hit, recovery=int(recovered), late=late, dropped=dropped)


def live(folder, build):
    header = live_counted.wanted(folder)
    require(bool(header) == (build == 3), "live header")
    rows, missing = live_counted.score_runs(folder, folder.relative_to(folder.parents[2]).as_posix(), header, {})
    require(not missing and total(rows, "valid") == len(rows), f"{folder}: missing or invalid live run")
    for r in rows:
        r["child_rc"] = r["log_rc"]
        raw = live_run(folder, r["tag"], True)
        require(all(str(raw[k]) == r[k] for k in ("false_alarms", "hit", "late", "dropped"))
                and str(raw["recovery"]) == r["nosound_after_stop"], f"{r['tag']}: live score differs")
    compare(folder, rows, live_counted.summarize(rows), "live-")
    return rows


def sound(folder, number):
    prefix = "" if number == 1 else f"set{number}-"
    music = ["2", "r1", "r2"] if number == 1 else ["1", "2", "3"]
    if number == 1:
        # These attempts failed a prerequisite. They stay hashed, outside the denominator.
        for k, reason in [(1, "FAIL this run's tunes still runs"), (3, "FAIL the run completed: FileExistsError")]:
            require(reason in (folder / f"live-music-{k}.log").read_text(), "io-snd exclusion changed")
    return [live_run(folder, f"{prefix}{kind}-{i}", kind == "siren", True)
            for kind, ids in [("siren", range(1, 6)), ("quiet", range(1, 4)), ("music", music)] for i in ids]


def sound_counts(rows):
    return dict(hits=sum(r["hit"] for r in rows if r["hit"] is not None),
                sirens=sum(r["hit"] is not None for r in rows),
                **{kind: total([r for r in rows if kind in r["tag"]], "false_alarms")
                   for kind in ("siren", "quiet", "music")},
                recovery=total(rows, "recovery"), valid=len(rows),
                late=total(rows, "late"), dropped=total(rows, "dropped"))


def host(folder):
    groups = defaultdict(list)
    with (folder / "results.csv").open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f, strict=True):
            if (r["part"], r["gate"], r["mode"], float(r["drop"])) != ("fresh", "on", "headroom", 0):
                continue
            groups[r["code"], r["ai"]].append(r)
    results = []
    for ai in ("off", "on"):
        for code in ("base", "lane"):
            group = groups[code, ai]
            def select(kind, names):
                return [r for r in group if r["kind"] == kind and r["group"] in names]

            pos = select("pos", ["song"])
            neg = select("neg", ["song", "siren_song"])
            air = select("pos", ["air_song"])
            for items in (pos, neg, air):
                require(len(items) == len({r["item"] for r in items}) > 0, "missing or repeated host item")
            results.append(dict(hits=sum(0 <= int(r["first_siren"]) - int(r["onset"]) <= prereg2.K for r in pos),
                                items=len(pos), song_fa=sum(int(r["warnings"]) > 0 for r in neg), songs=len(neg),
                                early=sum(0 <= int(r["first_siren"]) < int(r["onset"]) - prereg2.K for r in air),
                                air=len(air)))
    return results


def bench(e):
    failures = []
    for colour in ("red", "green"):
        failed = 0
        for k in range(1, 5):
            log = (e / f"replay-long/replay_long-{colour}-{k}.log").read_text()
            busy = "replay: cannot read /dev/pullover (Resource busy)" in log
            require(busy != ("replay verdict " in log), "ambiguous replay result")
            failed += busy
        failures.append(failed)

    streams = defaultdict(str)
    for line in (e / "ios/live-bridge/live-bridge-relay.jsonl").read_text().splitlines():
        r = json.loads(line)
        if r.get("dir") == "to_phone" and "text" in r:
            streams[r["conn"]] += r["text"]
    events = [block for text in streams.values() for block in text.split("\n\n")]
    states = [json.loads(match("^data: (.+)$", block))["state"] for block in events if "event: state" in block]
    media = (e / "po-q2/po_q2_media-boot.log").read_text()
    silent = match(r"^refmon blocks=(\d+) missed=0 silent=([1-9]\d*) sound=0 ", media)
    duck = (e / "po-q2/po_q2_duck.log").read_text()
    segments = re.findall(r"^seg blocks=(\d+) duck=(\d) .* rms_db=(-?[\d.]+)$", duck, re.M)
    require([s[1] for s in segments] == ["0", "1", "0"], "duck segments")
    red = (e / "po-secboot/po_q2_secboot-red.log").read_text()
    failed_checks = len(re.findall(r"^FAIL ", red, re.M))
    require(failed_checks == int(match(r"^PO_Q2_SECBOOT failed_checks=(\d+)$", red)), "boot checks")
    doctor = (e / "target/doctor-green.log").read_text()
    priorities = dict(re.findall(r"^ +\d+ +1 +(\w+) +\d+ +(\d+)[fr]$", doctor, re.M))
    return dict(boot_red_failures=failed_checks, replay_failures=failures, frames=len(states), no_sound=states.count("NO_SOUND"),
                siren=states.count("SIREN"), heartbeats=sum("event: heartbeat" in b for b in events),
                silent=int(silent[1]), media=int(silent[0]), tone=sum(int(s[0]) for s in segments),
                duck=int(segments[1][0]), levels=[s[2] for s in segments], processes=len(priorities),
                priorities=[priorities[n] for n in ("mic", "listener", "pullover")])


def recount(root, name):
    """Return the public counts and the underlying rows, never a saved total."""
    pins(root, name)
    e = root / "evidence"
    if name == "software":
        rows = [software(e / b / "software", i) for i, b in enumerate(BUILDS, 1)]
        return [software_counts(group) for group in rows], rows
    if name == "mixed":
        folder = e / BUILDS[1] / "mixed"
        rows = mixed(folder)
        return mixed_counts(rows, folder), rows
    if name == "alarms":
        rows = alarms(e / BUILDS[2] / "heldout")
        return alarm_counts(rows), rows
    if name == "live":
        rows = [live(e / b / "live", i) for i, b in enumerate(BUILDS, 1)]
        facts = []
        for group in rows:
            counts = {}
            for cabin, _ in live_counted.SETS:
                subset = [r for r in group if r["cabin"] == cabin]
                counts[cabin] = dict(hits=total(subset, "hit"), runs=len(subset),
                                     fa=total(subset, "false_alarms"),
                                     affected=sum(int(r["false_alarms"]) > 0 for r in subset))
            facts.append(counts)
        return facts, rows
    if name == "io-snd":
        rows = [sound(e / "io-snd-live", i) for i in range(1, 4)]
        return [sound_counts(group) for group in rows], rows
    if name == "mac":
        folder = e / "live"
        tags = [f"{cabin}-{colour}" for cabin in ("room", "music") for colour in ("red", "green")]
        rows = [live_run(folder, tag, tag.endswith("-green")) for tag in tags]
        # Earlier captures used a different microphone reader. Keep them separate.
        first = [live_run(folder / "ffmpeg-capture", tag, tag.endswith("-green")) for tag in tags]
        return {"mic16k": rows, "ffmpeg": first}, rows
    if name == "host":
        return host(e / "ml/fresh-2026-12-11"), []
    if name == "bench":
        return bench(e), []
    raise ValueError(name)
