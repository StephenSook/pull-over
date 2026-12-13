"""Board copy and layout. Source paths here also populate the image index."""

import json
from dataclasses import dataclass
from html import escape

from capture import require
from results import BUILD1, BUILD2, CURRENT, SOUND, excerpt, results

DASH = "pull-over-web.vercel.app/dash/ · wow-final-stream.jsonl"
PHONE = "evidence/android/live-siren-2.png and live-bridge-phone.json"
DISK = "evidence/po-q2-merge/po_q2_media-stream.log"
RESTART = "evidence/po-q2-merge/po_q2_tunes_repair.log"
AI = "evidence/target/classifier-green.log"
MISS = "evidence/film/po-t4b-20261211T095114Z"
PHONE_LOG = "evidence/android/live-bridge-phone.json"
NIDCD = "https://www.nidcd.nih.gov/health/statistics/quick-statistics-hearing"


@dataclass
class Board:
    name: str
    title: str
    sub: str
    body: str
    source: str
    caption: str = ""
    height: int = 800
    style: str = ""
    detail: str = ""

    def html(self):
        head = ""
        if self.title:
            head = f"<header><h1>{escape(self.title)}</h1>"
            if self.sub:
                head += f"<p>{escape(self.sub)}</p>"
            head += "</header>"
        return f"""<!doctype html><html lang="en"><meta charset="utf-8">
        <link rel="stylesheet" href="boards.css">
        <body class="{self.style}">{head}<main>{self.body}</main>
        <footer><span><b>Pull Over</b>Prototype, not for real-world use</span>
        <span>{escape(self.source)}</span></footer></body></html>""".replace(
            "QNX 8.0", "QNX\u00a08.0"
        )


def shot(name):
    return f'<img src="{name}.png" alt="{name}">'


def proof(label, *lines):
    return (
        f'<div class="proof"><div class="key">{label}</div>'
        + "".join(f"<p>{escape(s)}</p>" for s in lines)
        + "</div>"
    )


def diagram(name):
    return f'<div class="diagram" data-name="{name}"></div>'


def architecture():
    return f"""<div class="architecture">
        <div class="sound">
        <div><b>QEMU</b><br>virtio-sound-pci</div><span>↔</span>
        <div><b>Midknight56/qnx-virtio-snd</b><br>Driver with a local fix</div><span>↔</span>
        <div><b>io-snd</b></div><span>↔</span>
        <div><b>libasound</b></div><span>↔</span>
        <div><b>mic</b> records<br><b>tunes</b> plays</div>
        </div>{diagram("architecture")}</div>"""


def chart(hits, total, strip=False):
    parts = [
        '<div class="chart"><div class="legend"><b>Stereo filter on</b><b class="off">Stereo filter off</b></div>'
    ]
    for label, pair in [("AI check on", hits[:2]), ("AI check off", hits[2:])]:
        parts.append(f'<div class="group"><h3>{label}</h3><div class="track">')
        for style, number in zip(["on", "off"], pair):
            parts.append(
                f'<div class="bar {style}" style="width:{100 * number / total}%"><b>{number}</b></div>'
            )
        parts.append("</div></div>")
    if not strip:
        parts.append(
            '<p class="note">The filter uses a copy of the stereo signal to help separate the song from the siren.</p>'
        )
    return "".join(parts) + "</div>"


def scorecard(cards):
    return (
        '<div class="cards">'
        + "".join(
            f'<div class="rule"><div class="big">{n}</div><p>{text}</p></div>'
            for n, text in cards
        )
        + "</div>"
    )


def boards(root, folder):
    require(folder == root / CURRENT, "Use the build 3 folder for current results")
    software = CURRENT + "/software/runs.csv"
    mixed = BUILD2 + "/mixed/runs.csv"
    first = results(root / BUILD1)
    total, hits = results(root / BUILD2)["mixed"]
    current = results(folder)
    held, cuts = current["held"], current["cuts"]
    sound = results(root / SOUND)[3]
    host = r"^# (QNX [0-9.]+) .*? in (QEMU under TCG), (\d+ vCPU), (\d+ GB), on a (MacBook Pro .+?) shared with"
    version, emulator, cpu, ram, mac = excerpt(
        root / BUILD2 / "mixed/summary.txt", host
    )
    require(
        excerpt(folder / "software/summary.txt", host)
        == (version, emulator, cpu, ram, mac),
        "Separate the test platforms",
    )
    platform = f"{version} in {emulator} on a shared {mac} · {cpu} · {ram}"
    old, new = excerpt(
        root / RESTART, r"^PASS SLM started a new tunes \(pid (\d+) -> (\d+)\)$"
    )
    require(old != new, "No PID change")
    kept = excerpt(root / RESTART, r"^PASS the warning path kept its pids .+$")
    require("PASS the new tunes plays" in (root / RESTART).read_text(), "Check restart")
    drive = json.loads((root / PHONE_LOG).read_text())
    buzzes = drive["vibrations_of_this_app_this_hour"]
    require(
        buzzes
        and all(
            "usage: ALARM" in b and "com.stephensookra.pullover " in b for b in buzzes
        ),
        "Review Pixel vibration records",
    )
    log = drive["drive_log_after_the_sirens"]
    alerts = log.count("REPLAY")
    require(
        alerts == log.count("WAIL") == len(set(buzzes)) == len(buzzes),
        "Check the phone log against the recorded buzzes",
    )
    require(
        "37.5 million</span> American adults report some trouble hearing"
        in (root / "web/site/index.html").read_text(),
        "Recheck NIDCD wording",
    )
    yield Board(
        "gallery-01-title",
        "",
        "",
        f"""
        <div class="pair center hero"><div class="rule"><h1>Pull Over</h1>
        <h2>See the siren on the dash.<br>Feel it on the phone.</h2>
        <p>For Deaf and hard-of-hearing drivers.</p>
        <p class="note">Bench replay of a recorded siren on QNX 8.0 in QEMU.</p></div>
        {shot("siren")}</div>""",
        DASH,
        "My dash turns a recorded siren into a warning that Deaf and hard-of-hearing drivers can see.",
    )
    yield Board(
        "gallery-02-problem",
        "",
        "",
        """
        <div class="question rule"><h1>What if the light is green<br>and you can't hear the siren?</h1>
        <div class="pair center"><div><strong>37.5 million</strong>
        <p>US adults report some trouble hearing.</p></div>
        <p>I wanted drivers to see a warning on the dash and feel a buzz on their phone.</p>
        </div></div>""",
        "NIDCD · Quick Statistics About Hearing · US adults aged 18 and over",
        "I wanted a driver who can't hear a siren to know when to pull over.",
        detail=f"[NIDCD, Quick Statistics About Hearing]({NIDCD}). This is an adult population count, not a driver count.",
    )
    yield Board(
        "gallery-03-dash",
        "The dash turns red.",
        "I replayed a recorded siren under music on the bench.",
        f"""
        <div class="pair dual"><div>{shot("listening")}<h3>Before the siren</h3>
        <p>The stereo plays. The dash says LISTENING.</p></div>
        <div>{shot("siren")}<h3>When the warning appears</h3>
        <p>The arrow points to the side I set for pulling over.</p></div></div>""",
        DASH,
        "When I replay the siren, the dash turns red and the arrow points to the pull-over side I set.",
    )
    yield Board(
        "gallery-04-phone",
        "The phone adds a buzz.",
        "I connected my Pixel 10 by USB through a relay on the Mac.",
        f"""
        <div class="pair phone center">{shot("phone")}<div>
        <div class="big rule">{len(buzzes)}</div><h2>vibrations in the Android log</h2>
        <p>I replayed the siren twice. Android logged a buzz for each alert, even with Do Not Disturb on.</p>
        <p class="note">The screen shows the second alert. Nobody held the phone during this test.</p>
        </div></div>""",
        "evidence/android · Pixel 10 · Earlier QNX guest build",
        "My Pixel showed the pull-over arrow and logged a buzz for each alert in this USB bench test.",
        detail=PHONE,
    )
    yield Board(
        "gallery-05-stereo",
        "The warning stays up when the stereo stops.",
        "On build 3, I stopped the stereo during a recorded siren warning.",
        f"""
        <div class="pair statement center"><div>{shot("lost")}
        <p class="note">Separate dash replay. A new warning appears with the stereo reference lost.</p></div>
        <div><div class="big rule">{held} of {cuts}</div><h2>warnings held</h2>
        <p>In the stereo cut tests, the warning stayed up through the rest of the clip.</p>
        <p>These runs used the stereo filter, with the AI check both on and off.</p></div></div>""",
        "r2 · QNX 8.0 in QEMU on my Mac · software/runs.csv and wow-final-stream.jsonl",
        "I stopped the stereo during a build 3 alert. The warning stayed up. The dash shows a separate replay.",
        detail=software + " (r2 with filter on) and " + DASH,
    )
    disk_lines = [
        excerpt(root / DISK, pattern)
        for pattern in (
            r"^PASS devb-ahci is gone$",
            r"^PASS /media/tunes no longer answers$",
            r"^PASS the siren raised SIREN .+$",
            r"^PASS the media driver was still down after the siren$",
        )
    ]
    yield Board(
        "gallery-06-disk",
        "The music stops. A siren still gets through.",
        "I stopped the stereo's disk driver on purpose, then replayed a recorded siren.",
        f"""
        <div class="disk">{proof("QNX guest log excerpts · media disk test", *disk_lines)}
        <div class="trio"><div><h3>Music</h3><p>The stereo fell silent.</p></div>
        <div><h3>Warning</h3><p>The detector raised SIREN.</p></div>
        <div><h3>Disk driver</h3><p>It was still down.</p></div></div></div>""",
        DISK,
        "With the stereo's disk driver still down, I replayed a siren and got a warning.",
    )

    def fragment(ai):
        return excerpt(
            root / AI,
            rf"^replay \S+/siren\.wav .*\n(?:event .*\n)*"
            rf"replay final (state=SIREN) .*? (ai={ai} source=REPLAY) .*",
        )

    excerpt(
        root / AI, r"^classifier pid=\d+ disconnected: AI OFFLINE, warnings continue$"
    )
    yield Board(
        "gallery-07-ai",
        "The AI helper stops. The warning still works.",
        "I replayed the same recorded siren before and after I stopped the AI helper on purpose.",
        f"""
        <div><div class="pair ai"><div><div class="lab">AI helper on</div>
        <h2>Warning</h2>{proof("Classifier test · log fields", *fragment("ON"))}</div>
        <div><div class="lab">AI helper off</div>
        <h2>Warning</h2>{proof("Classifier test · log fields", *fragment("OFFLINE"))}</div></div>
        <p class="note">In this earlier bench test, the detector heard the siren alone, with no music playing.</p></div>""",
        AI,
        "I stopped the AI helper on purpose. The same recorded siren still raised a warning without music.",
    )
    yield Board(
        "gallery-08-restart",
        "SLM brings the stereo back.",
        "I stopped the stereo program, tunes, on purpose. SLM started a new copy on QNX.",
        f"""
        <div><div class="pid"><div><div class="lab">Stereo process ID before</div><div class="big">{old}</div></div>
        <svg viewBox="0 0 74 55"><path d="M0 22H48L33 7L40 0L68 27L40 55L33 48L48 33H0Z" fill="#ffd400"/></svg>
        <div><div class="lab">Stereo process ID after</div><div class="big">{new}</div></div></div>
        {proof("QNX guest log excerpts · recorded siren test", excerpt(root / RESTART, r"^PASS SLM started a new tunes .+$"), kept)}
        <p class="note">The stereo played again. The programs that carry the warning kept their process IDs.</p></div>""",
        RESTART,
        "After I stopped the stereo, SLM restarted it. The warning programs kept their process IDs.",
    )
    yield Board(
        "gallery-09-loop",
        "One siren, two ways to notice it.",
        "I replay a recording on the bench to show what a driver would see and feel.",
        f"""
        <div>{diagram("loop")}<p class="note">The arrow shows the pull-over side. It does not locate the siren.</p></div>""",
        "docs/diagrams/loop.mmd · docs/STATE-PROTOCOL.md · evidence/android",
        "My prototype gives the driver a visible cue on the dash and a buzz on the phone.",
    )
    arch_detail = "docs/diagrams/architecture.mmd · docs/QNX-MAP.md · tools/build_vsnd.py · src/qnx/snd.cpp · src/mic/main.cpp · src/tunes/main.cpp"
    yield Board(
        "gallery-10-architecture",
        "How the warning travels through QNX 8.0.",
        "I used the sound image in QEMU on my Mac to record and play sound through io-snd.",
        f'<div>{architecture()}<p class="note">The listener writes its decision to /dev/pullover with devctl.</p></div>',
        "docs/QNX-MAP.md · src/qnx/snd.cpp · tools/build_vsnd.py",
        "I used io-snd for the mic and stereo in QEMU on my Mac. The listener decides when to warn the dash and phone.",
        detail=arch_detail,
    )
    subtitle = f"On build 2, I tested each setting on the same {total} mixes of recorded sirens and music."
    yield Board(
        "gallery-11-results",
        "More hits with the stereo filter on.",
        subtitle,
        chart(hits, total),
        "mixed/runs.csv · " + platform,
        "On build 2, I got more hits with the stereo filter on. That held with the AI check on or off.",
        detail=mixed,
    )
    title = "What I saw on the bench."
    label = "I tested the same siren and music mixes with AI on. A hit means a warning in the test window."
    cards = [
        (
            f"{hits[0]} of {total}",
            "hits with the stereo filter on (build 2)",
        ),
        (
            f"{hits[1]} of {total}",
            "hits with the stereo filter off (build 2)",
        ),
        (
            f"{held} of {cuts}",
            "warnings held after I cut the stereo with the filter on (build 3)",
        ),
        (
            f"{len(buzzes)} of {alerts}",
            "alerts made my phone buzz in a separate USB test",
        ),
    ]
    sources = "mixed/runs.csv · software/runs.csv · live-bridge-phone.json"
    detail = f"{mixed} · {software} · {PHONE_LOG}"
    yield Board(
        "gallery-12-scorecard",
        title,
        label,
        scorecard(cards),
        sources,
        "I tested mixes on build 2 and stereo cuts on build 3. In a separate USB test, my phone buzzed for each alert.",
        detail=detail,
    )
    excerpt(
        root / MISS / "console.txt",
        r"^replay final state=LISTENING .* ai=OFFLINE source=REPLAY .*",
    )
    take = json.loads((root / MISS / "take.json").read_text())
    require(
        take["clip"]["source"].startswith("siren+song__sound_100__"),
        "Review filmed mix",
    )
    frames = [
        json.loads(line)
        for line in (root / MISS / "stream.jsonl").read_text().splitlines()
    ]
    replay = [f for f in frames if f.get("source") == "REPLAY"]
    require(
        replay
        and all(f["ai"] == "OFFLINE" for f in replay)
        and not any(f.get("state") == "SIREN" for f in frames),
        "Review the filmed AI-off miss",
    )
    alarms, runs = current["music"]
    valid, planned, gate_on, gate_off = current["heldout"]
    scope = [
        (
            "Music over the air",
            f"<b>{alarms} false alarms in {runs} runs</b> from my Mac speaker to the mic on build 3.",
        ),
        (
            "New alarm clips",
            f"<b>FAIL</b> · {valid} of {planned} valid · per pass <b>{min(gate_on)} to {max(gate_on)}</b> false alarms gate on, <b>{gate_off}</b> off",
        ),
        (
            "Car alarm B",
            f"Already tested · <b>{current['alarm']} false alarms on build 3</b> vs <b>{first['alarm']} on build 1</b> · gate on",
        ),
        (
            "Stereo cut",
            f"Music on · <b>{current['hits']} hits in {current['replays']} runs</b> · each warned {current['lead']} blocks in, window is {current['window']}",
        ),
        (
            "Sound via io-snd",
            f"Set 3 false alarms · <b>{sound['quiet']}</b> quiet · <b>{sound['siren']}</b> before the siren · <b>{sound['music']}</b> with music",
        ),
    ]
    yield Board(
        "gallery-13-scope",
        "Where I still get false alarms and misses.",
        "I tested build 3, the current build, in QEMU on my Mac. The io-snd runs were a separate test.",
        '<div class="scope">'
        + "".join(f"<div><h2>{a}</h2><p>{b}</p></div>" for a, b in scope)
        + "<div><h2>Bench only</h2><p>I used recorded sirens. I have never fitted Pull Over to a vehicle.</p></div>"
        + "</div>",
        "live/live-runs.csv · heldout/runs.csv · software/runs.csv · io-snd-live logs",
        "I saw false alarms with no siren playing. When the stereo signal cut out but music played on, every warning came late.",
        detail=f"{CURRENT}/live/live-runs.csv · {CURRENT}/heldout/runs.csv · {software} · {BUILD1}/software/runs.csv · {SOUND}/README.md and live-set3-*.log",
    )
    frames = [
        ("listening", "Listening"),
        ("siren", "Warning"),
        ("clearing", "Siren fading"),
    ]
    yield Board(
        "inline-1-screens",
        "One recorded siren on my dash.",
        "",
        '<div class="trio">'
        + "".join(
            f'<div><div class="lab">{label}</div>{shot(key)}</div>'
            for key, label in frames
        )
        + "</div>",
        DASH,
        height=430,
        style="strip",
    )
    yield Board(
        "inline-2-loop",
        "A warning the driver can see and feel.",
        "",
        diagram("loop"),
        "Bench replay · docs/diagrams/loop.mmd",
        height=486,
        style="strip",
    )
    yield Board(
        "inline-3-architecture",
        "Inside the QNX 8.0 guest.",
        "On the sound image, mic records and tunes plays through io-snd. The listener decides when to warn.",
        architecture(),
        "QEMU on my Mac · docs/QNX-MAP.md · src/qnx/snd.cpp",
        height=664,
        style="strip arch",
        detail=arch_detail,
    )
    yield Board(
        "inline-4-results",
        "Hits on recorded sirens under music.",
        subtitle,
        chart(hits, total, True),
        "mixed/runs.csv · " + platform,
        height=540,
        style="strip",
        detail=mixed,
    )
    yield Board(
        "inline-5-scorecard",
        title,
        label,
        scorecard(cards),
        sources,
        height=468,
        style="strip",
        detail=detail,
    )
