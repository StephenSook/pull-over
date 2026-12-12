"""Board copy and layout. Source paths here also populate the image index."""

import json
from dataclasses import dataclass
from html import escape

from capture import require
from results import excerpt, results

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
    rel = folder.relative_to(root).as_posix()
    software = rel + "/software/runs.csv"
    mixed = rel + "/mixed/runs.csv"
    total, hits, held, cuts, limits = results(folder)
    host = r"^# (QNX [0-9.]+) .*? in (QEMU under TCG), (\d+ vCPU), (\d+ GB), on a (MacBook Pro .+?) shared with"
    version, emulator, cpu, ram, mac = excerpt(folder / "mixed/summary.txt", host)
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
        <p>The arrow shows the side to pull over on.</p></div></div>""",
        DASH,
        "When I replay the siren, the dash turns red and the arrow shows which side to pull over on.",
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
        "I stopped the stereo on purpose while the recorded siren warning was on.",
        f"""
        <div class="pair statement center"><div>{shot("lost")}
        <p class="note">Separate dash replay. A new warning appears with the stereo reference lost.</p></div>
        <div><div class="big rule">{held} of {cuts}</div><h2>warnings held</h2>
        <p>In the stereo cut tests, the warning stayed up through the rest of the clip.</p>
        <p>These runs used the stereo filter, with the AI check both on and off.</p></div></div>""",
        "r2 · QNX 8.0 in QEMU · software/runs.csv and wow-final-stream.jsonl",
        "I cut the stereo during an alert. The warning stayed up. A separate dash replay shows the stereo signal lost.",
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
    yield Board(
        "gallery-10-architecture",
        "How the warning travels through QNX 8.0.",
        "The replay runs in QEMU on my Mac. The listener makes the decision.",
        f"""
        <div>{diagram("architecture")}<p class="note">mic sends a pulse for each audio block. The listener writes the decision with devctl.</p></div>""",
        "docs/diagrams/architecture.mmd · src/ · config/slm/pullover.xml",
        "In my QNX prototype, the listener decides when to warn. The bridge sends that decision to the dash and phone.",
    )
    subtitle = f"I mixed recorded sirens with music in software. Each bar counts hits on the same {total} mixes."
    yield Board(
        "gallery-11-results",
        "More hits with the stereo filter on.",
        subtitle,
        chart(hits, total),
        "mixed/runs.csv · " + platform,
        "With or without the AI check, I got more hits on the same mixes when I turned on the stereo filter.",
        detail=mixed,
    )
    title = "What the driver gets on the bench."
    label = "Same mixes, AI on both times, stereo filter on and off. A hit means the warning came in the test window."
    cards = [
        (
            f"{hits[0]} of {total}",
            "siren and music mixes scored a hit with the stereo filter on",
        ),
        (
            f"{hits[1]} of {total}",
            "siren and music mixes scored a hit with the stereo filter off",
        ),
        (
            f"{held} of {cuts}",
            "warnings stayed up when I stopped the stereo with the filter on",
        ),
        (
            f"{len(buzzes)} of {alerts}",
            "alerts made the phone buzz in a separate USB test",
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
        "On my bench, the warning stayed up when the stereo stopped. In a separate test, the phone buzzed for each alert.",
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
    limits.append("With AI off, a different siren under music gave no warning on film.")
    scope = [
        (
            "Real",
            "QNX 8.0 ran in QEMU on my Mac. My Pixel 10 received the alert over USB. Android logged the buzz.",
        ),
        (
            "Planted",
            "I stopped the stereo, its disk driver and the AI helper in separate tests.",
        ),
        (
            "Replayed",
            "The sirens were recordings. I mixed music in software and also tested sound from a speaker through the air.",
        ),
        (
            "Not solved yet",
            "<br>".join(limits),
        ),
        (
            "Not done",
            "I have never fitted Pull Over to a vehicle or tested it on the road.",
        ),
    ]
    yield Board(
        "gallery-13-scope",
        "What I tested on the bench.",
        "The warning is advisory.",
        '<div class="scope">'
        + "".join(f"<div><h2>{a}</h2><p>{b}</p></div>" for a, b in scope)
        + "</div>",
        "evidence/android · po-q2-merge · target · film · " + folder.name,
        "I saw late warnings after stereo signal loss, false alarms from music and a car alarm, and a filmed miss with the AI off.",
        detail=f"{software} · {rel}/live/live-runs.csv · {MISS}/console.txt, stream.jsonl and take.json · {PHONE_LOG} · evidence/android/README.md",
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
        "The recorded clip goes to mic. The listener decides.",
        diagram("architecture"),
        "QEMU on my Mac · docs/diagrams/architecture.mmd",
        height=664,
        style="strip arch",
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
