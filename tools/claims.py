"""Bind the published result phrases and table rows to the recount, including denominators."""
import csv
import re

from recount import BUILDS, CONDITIONS, prereg2, prereg_ml2, require, total


def expect(path, *phrases):
    text = path.read_text(encoding="utf-8")
    for phrase in phrases:
        require(re.search(r"(?<!\d)" + re.escape(phrase) + r"(?!\d)", text), f"{path.name}: expected {phrase!r}")


def table(label, values):
    return "| " + " | ".join([label, *map(str, values)]) + " |"


def word(n):
    return ("zero", "one", "two", "three", "four", "five", "six", "seven")[n]


def original(root, output):
    # verify_set has already compared every CSV cell against the raw log.
    with (root / "evidence/prereg/runs.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    normal, flat, flag, off, kill = [[r for r in rows if r["cond"] == c]
                                    for c in ("normal", "FLAT", "flag-only", "REFGATE=0", "stereo-kill")]
    cuts = normal + flat + flag
    gate = cuts + kill

    def hits(group, key="c3_hit"):
        return f"{total(group, key)} of {len(group)}"

    require(total(cuts, "c4_ref_lost") == len(cuts), "missing reference loss")
    window = prereg2.K
    expect(root / "README.md",
           f"outside the {window}-block window, in every valid run",
           f"a warning within {window} blocks of the labelled onset",
           f"misses the warning came after the {window}-block window",
           f"first runs' {hits(normal, 'c4_hit')} and {hits(cuts, 'c4_hit')} were siren alone",
           f"{len(rows)} counted runs (5 conditions, {len(normal)} runs each)",
           f"still came in {hits(normal, 'c4_hit')} normal runs, and in {hits(cuts, 'c4_hit')} runs",
           f"raised the warning in {hits(kill)} runs, also with no song",
           f"in {hits(normal)} normal runs, {hits(flag)} flag-only, {hits(flat)} FLAT, and {hits(off)} with",
           f"With the gate off, {word(sum(r['c3_lead'] == 'none' for r in off))} runs raised nothing",
           f"alone:** a hit in {hits(rows, 'c1_hit')} runs",
           f"{total(gate, 'c2_false_alarms')} false alarm in {len(gate)} runs with the stereo gate on, "
           f"and {total(off, 'c2_false_alarms')} in {len(off)} runs with it off",
           f"These {len(rows)} runs used the detector")
    expect(root / "JUDGES.md", "\n".join(output), f"hit rule in {hits(normal)} normal runs")


def check(root, name, facts):
    readme = root / "README.md"
    judges = root / "JUDGES.md"
    evidence = root / "evidence"
    k = prereg2.K
    if name == "prereg":
        original(root, facts)
    elif name == "alarms":
        passes = facts["passes"]
        for path in (readme, judges):
            expect(path, f". {facts['result']}.** We tested {facts['car']} car alarms and {facts['other']} other alarms.",
                   f"All {facts['valid']} of {facts['planned']} clip runs were valid. Passing required 0 false alarms.",
                   f"gate on had {min(passes[:-1])} to {max(passes[:-1])} false alarms. The pass with it off had {passes[-1]}.",
                   f"{facts['other_raised']} of the {facts['other']} other alarms raised SIREN")
        # The top-level pages give a range. The evidence table gives each pass.
        page = evidence / BUILDS[2] / "heldout/README.md"
        lines = page.read_text().split("Per clip", 1)[0]
        found = re.findall(r"^\| `([^\x60]+)`(?: (\d)| \(gate off\))? \| .* \| (\d+) \|$", lines, re.M)
        require([(c, int(i or 1), int(v)) for c, i, v in found] ==
                [(c, i, v) for (c, i), v in zip(prereg_ml2.PLAN, passes)], f"{page}: pass totals {passes}")
    elif name == "mixed":
        a, b, c, d = facts["hits"]
        n = facts["n"]
        require(facts["songs_raised"][:2] == [0, 0] and len(set(facts["songs_raised"][2:])) == 1,
                "MIXED song-only comparison")
        expect(readme, f"({facts['segments']} segments at two levels) under two songs",
               f"In {n} counted mixes on QNX it caught {a} and {b}",
               f"{facts['valid']} of {n * len(CONDITIONS) + facts['songs'] * len(CONDITIONS)} cases valid",
               f"gave {facts['kat']} of {facts['kat_n']} exact",
               f"{a} of {n} mixes raised within {k} blocks with the AI check on, and {b} of {n} with it off",
               f"a difference of {word(a-b)} hit", f"{word(facts['silent'])} segment never raised",
               f"({facts['songs']} songs, both AI settings)", f"{c} and {d} of {n} hits",
               f"{word(facts['songs_raised'][2])} of the songs raised false alarms")
        expect(judges, f"{a} of {n} mixes of {facts['segments']} held-out siren segments under two songs raised in time ({b} with the AI check off)",
               f"{c} and {d} of {n} raised in time, and {word(facts['songs_raised'][2])} songs")
    elif name == "software":
        a, b, current = facts
        for f in facts:
            require(sum(f["car_a"]) == sum(f["car_b"][2:]) == sum(f["song"][:2]) == sum(f["c3"][2:]) == 0,
                    "software negatives or gate-off siren hits")
            require(sum(f["r1"]) == 0 and sum(f["r1_lost"][:2]) == sum(f["r1_valid"][:2]),
                    "software r1 results")
        for f in (a, b):
            expect(readme, f"{f['valid']} of {len(CONDITIONS)*5} runs valid in each set",
                   f"came {f['r1_lead']} blocks after the onset in all {sum(f['r1_valid'][:2])} runs on each detector, "
                   f"{f['r1_lead'] - k} blocks outside",
                   f"in {sum(f['r2_held'][:2])} of {sum(f['r1_valid'][:2])} runs on each detector the warning was up")
            for path in (readme, judges):
                expect(path, f"hit in {sum(f['c3'][:2])} of {sum(f['c3_valid'][:2])} runs on each")
        expect(readme, f"Recorded sound, {len(CONDITIONS)} conditions, {prereg2.RUNS} runs each",
               f"within {k} blocks of the labelled onset, and hits come from the listener",
               f"late in all {sum(b['r1_valid'][2:])} runs on the changed detector",
               f"those {sum(b['r1_valid'][2:]) - sum(a['r1_valid'][2:])} runs were not counted",
               f"raised {b['c3_lead']} blocks after the onset, against {a['c3_lead']} for the earlier",
               f"raised {sum(a['song'][2:])} false alarms on the earlier detector and {sum(b['song'][2:])} on the changed",
               f"{sum(a['early'][2:])} on the earlier detector, {sum(b['early'][2:])} on the changed",
               f"{sum(a['car_b'])} in {sum(a['c3_valid'][:2])} runs on the earlier detector "
               f"(one in each of {sum(a['car_b_runs'])} runs), then {sum(b['car_b'])} in {sum(b['car_b_runs'])} runs")
        # The headline: the stereo crashed while the warning was up, filter on, both AI settings.
        on, off = current["r2_held"][:2]
        n = 2 * prereg2.RUNS
        require(current["c1"] == [prereg2.RUNS] * len(CONDITIONS), "build 3 siren alone")
        expect(readme, f"raised the warning in all {sum(current['c1'])} counted replay runs",
               f"mid-warning, the warning held in {on + off} of {n} runs")
        expect(judges, f"held in {on + off} of {n} counted runs: {on} with the AI check on, {off} with it off",
               f"under the song was a hit in {sum(current['c3'][:2])} of {sum(current['c3_valid'][:2])} runs, "
               f"and the warning held in all {on + off} when")
        expect(judges, f"warning came {a['r1_lead']} blocks after the onset, {a['r1_lead'] - k} past the hit window")
        for i in range(2):
            for path in (readme, judges):
                expect(path, f"raised {current['car_b'][i]} false alarms on build 3 against {a['car_b'][i]} on build 1")
        expect(evidence / BUILDS[2] / "software/README.md",
               f"{current['valid']} of 20 runs complete and valid",
               table("`cb` car alarm B, seen (false alarms)",
                     [f"{v} (first {a['car_b'][i]}, ML {b['car_b'][i]})" if i < 2 else v
                      for i, v in enumerate(current["car_b"])]))
    elif name == "live":
        for cabin, label, extra in (("music", "music", ""), ("room", "room", " without music")):
            groups = [f[cabin] for f in facts]
            require(len({g["runs"] for g in groups}) == 1, "live run counts differ")
            expect(readme, table(f"False alarms in {groups[0]['runs']} {label} runs{extra}", [g["fa"] for g in groups]),
                   table(f"Siren raised {'with' if cabin == 'music' else 'without'} music",
                         [f"{g['hits']} of {g['runs']}" for g in groups]))
        a, b, c = facts
        expect(readme, table("Live test", [f"[Build {i}](evidence/{b}/live/README.md)"
                                            for i, b in enumerate(BUILDS, 1)]))
        for i, f in enumerate((a, b), 1):
            expect(judges, f"{f['music']['hits'] + f['room']['hits']} of {f['music']['runs'] + f['room']['runs']}{' runs' if i == 1 else ''} on [build {i}]",
                   f"Each build raised {f['music']['fa']} false alarms in {f['music']['runs']} music runs")
        expect(judges, f"In {a['room']['runs']} room runs without music, build 1 raised {a['room']['fa']} false alarms and build 2 raised {b['room']['fa']}",
               f"{c['music']['fa']} false alarms in {c['music']['runs']} music runs, one in each of {c['music']['affected']} runs",
               f"{c['music']['hits']} of {c['music']['runs']} music runs and {c['room']['hits']} of {c['room']['runs']} room runs",
               f"drop to {c['room']['fa']} room false alarms")
        expect(readme, f"one false alarm in each of {c['music']['affected']} music runs",
               f"drop to {c['room']['fa']} false alarms")
    elif name == "io-snd":
        for path in (readme, judges):
            expect(path, table("Live room results through io-snd", ["Set 1", "Set 2", "Set 3"]),
                   table("Siren hits", [f"{f['hits']} of {f['sirens']}" for f in facts]),
                   table("Input loss and recovery checks passed", [f"{f['recovery']} of {f['valid']}" for f in facts]))
            for key, label in (("siren", "False alarms before the siren played"), ("quiet", "False alarms in quiet runs"),
                               ("music", "False alarms in music runs"), ("late", "Late blocks"), ("dropped", "Dropped blocks")):
                expect(path, table(label, [f[key] for f in facts]))
    elif name == "mac":
        page = evidence / "live/README.md"
        old = facts["ffmpeg"]
        expect(page, f"music runs FAIL with false alarms ({old[2]['false_alarms']} and {old[3]['false_alarms']})")
        facts = facts["mic16k"]
        for f in facts:
            line = next((s for s in page.read_text().splitlines() if s.startswith(f"| `live-{f['tag']}` |")), "")
            cells = line.split("|")
            require(len(cells) == 8 and cells[4].split()[0] == str(f["false_alarms"])
                    and cells[5].strip() == {None: "n/a", 1: "yes", 0: "no"}[f["hit"]], f"{page}: {f['tag']}")
        require(facts[0]["false_alarms"] == 0 and facts[1]["hit"] == 1 and facts[2]["false_alarms"] > 0,
                "Mac microphone result")
        red = (page.parent / "live-room-red.log").read_text()
        seconds = re.search(r"--listen-seconds (\d+)", red)
        require(seconds, "missing room recording length")
        expect(readme, f"{seconds[1]} s of room sound with no siren raised none")
    elif name == "host":
        base, lane, base_ai, lane_ai = facts
        expect(readme, f"On {lane['items']} mixes of a siren and a song, scored once on the Mac, "
               f"the detector caught {lane_ai['hits']} with the hint and {lane['hits']} without it.")
        expect(readme, f"({lane['items']} items, stereo gate on)", f"within {k} blocks of onset in {lane['hits']} of {lane['items']} "
               f"with the new detector, against {base['hits']} of {base['items']}",
               f"({lane['songs']} items of 10 s): {lane['song_fa']} item with a false alarm for the new detector, against {base['song_fa']}",
               f"{lane_ai['hits']} against {lane['hits']} hits",
               f"{lane['early']} against {base['early']}, in {lane['air']} items")
        for key in ("hits", "song_fa"):
            expect(readme, f"With the AI check on: {lane_ai[key]} against {base_ai[key]}.")
        expect(judges, f"within {k} blocks on {lane['hits']} of {lane['items']} siren-under-song items, against {base['hits']}",
               f"{word(lane['song_fa'] - base['song_fa'])} more false alarm on {lane['songs']} song-only items")
    elif name == "bench":
        before, after = facts["replay_failures"]
        a, b, c = facts["levels"]
        expect(readme, f"makes {word(facts['processes'])}, and all {word(facts['processes'])}",
               f"listed all {word(facts['processes'])} with their priorities",
               f"no policy in force, {facts['boot_red_failures']} checks fail",
               "ran at {}, {} and {}".format(*facts["priorities"]),
               f"in {before} of 4 runs before the fix, and in {after} of 4 after",
               f"silent ({facts['silent']} of {facts['media']} blocks)",
               f"captured {facts['tone']} blocks; their median levels were {a} dBFS before the warning, "
               f"{b} dBFS in the {facts['duck']} blocks with the duck flag up, and {c} dBFS after",
               f"{facts['frames']} state frames and {facts['heartbeats']} heartbeats",
               f"NO SOUND for {facts['no_sound']} of the {facts['frames']} frames and never in SIREN")
        require(facts["siren"] == 0, "unexpected simulator SIREN")
    else:
        raise ValueError(name)


def devpost(root, results):
    """The gallery index names builds and sets, not the hit counts drawn inside PNGs."""
    page = root / "docs/devpost/README.md"
    current = len(results["software"])
    mixed_build = BUILDS.index("prereg-2026-12-11-ml") + 1
    last_set = len(results["io-snd"])
    require(all(results["alarms"]["passes"]), "Devpost: not every pass failed")
    require(all(len(set(results["software"][i]["car_b"][:2])) == 1 for i in (0, -1)),
            "Devpost: car alarm B counts differ across AI settings")
    expect(page, f"[build {current} stereo cuts](../../evidence/{BUILDS[-1]}/software/README.md)",
           f"[build {mixed_build} mixes](../../evidence/{BUILDS[mixed_build - 1]}/mixed/README.md)",
           f"I did not run that set on build {current}.",
           f"compare those build {mixed_build} mixes with AI on. The build {current} r2 count",
           f"I used build {current}, the current build. The [music runs](../../evidence/{BUILDS[-1]}/live/README.md)",
           f"[fresh held-out alarms](../../evidence/{BUILDS[-1]}/heldout/README.md) had to raise no warnings. Every pass failed.",
           f"[build 1](../../evidence/{BUILDS[0]}/software/README.md)",
           f"Only set {last_set} appears here.", f"The current folder is `evidence/{BUILDS[-1]}`.")
    text = page.read_text()
    images = sorted(page.parent.glob("*.png"))
    require(images and len(images) == len(re.findall(r"\]\([\w-]+\.png\)", text)), "Devpost PNG inventory")
    for image in images:
        with image.open("rb") as f:
            header = f.read(24)
        require(header.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"), f"{image.name}: PNG header")
        dimensions = "x".join(str(int.from_bytes(header[i:i+4], "big")) for i in (16, 20))
        link = f"[{image.name}]({image.name})"
        if image.name.startswith(("gallery-", "inline-")):
            expect(page, f"| {link} | {dimensions} | {image.stat().st_size:,} |")
        else:
            expect(page, f"{link}, {dimensions},")
