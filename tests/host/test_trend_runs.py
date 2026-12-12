"""tests/target/trend.py, the checker of the trend's QNX runs, on hand-made logs: a valid run
passes, and each way a run can fail to prove its point makes it invalid or fails it.

    python3 -m pytest -q tests/host/test_trend_runs.py
"""

import hashlib
import http.server
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import trend  # noqa: E402

LISTENER, MUTANT = "a" * 64, "b" * 64
LP, PO = "1001", "3003"
CLIPS = {"x.wav": 40, "y.wav": 30}
PRIMER_BLOCKS = 12
LINE = "score=0.700 pattern=WAIL ref=NONE hint=0 source=REPLAY"


class Clip:
    """One replay section. changes: (block, from, to); trends: (block, word); events: (block, state)."""

    def __init__(self, name, first, n, judged, changes, trends=(), events=(), rc=None, side="right", lp=LP,
                 suppressed=(), ptrends=()):
        self.name, self.first, self.n, self.judged = name, first, n, judged
        self.changes, self.trends, self.events = list(changes), list(trends), list(events)
        self.rc, self.side, self.lp, self.drop = rc, side, lp, set()
        self.suppressed, self.ptrends, self.boot = list(suppressed), list(ptrends), "boot1"

    def lines(self, kind, line_no):
        """The section's lines, numbering listener lines from line_no + 1; returns (lines, last number)."""
        state = self.changes[-1][2] if self.changes else "INCONCLUSIVE"
        rc = self.rc if self.rc is not None else 3 if state == "NO_SOUND" else 2 if state == "INCONCLUSIVE" else 0
        out = [f"== {kind} {self.name}", f"replay /tmp/po/trend/{self.name} source=REPLAY first_seq={self.first} "
               f"blocks={self.n}"]
        out += [f"event seq={self.first + k} state={s} pattern=none ref=NONE source=REPLAY" for k, s in self.events]
        out += [f"trend seq={self.first + k} trend={w} state={s}" for k, w, s in self.ptrends]
        out += [f"replay final state={state} block_state={state} mic_seq={self.first + self.n - 1} pattern=none "
                f"ref=NONE ai=OFF source=REPLAY listener={self.lp} mic=2 pullover={PO} classifier=0 tunes=0 hints=0 "
                f"blocks={self.judged + self.n} late=0 dropped=0 trend=unknown",
                f"replay verdict expect=- final={state} rc={rc}", f"replay_rc={rc}",
                "STATUS " + json.dumps({"boot_id": self.boot, "state": state, "age_ms": "<redacted>",
                                        "side": self.side, "procs": {"listener": int(self.lp)}}),
                f"== listener lines pid={self.lp} from={self.first}"]
        items = [(k, 0, f"{a} -> {b} {LINE}") for k, a, b in self.changes]
        items += [(k, -1, "mutant=suppressed") for k in self.suppressed]
        items += [(k, 1, f"trend={w}") for k, w in self.trends]
        for k, _, body in sorted(items):
            line_no += 1
            if (k, body) not in self.drop:
                out.append(f"seq={self.first + k} {body} line={line_no}")
        out.append(f"== end {kind} {self.name}")
        return out, line_no


def primer():
    return Clip(trend.PRIMER, 1, PRIMER_BLOCKS, 0, [(7, "INCONCLUSIVE", "LISTENING")])


def pass_log(mode, clips, binary=None, rc=0, settings=None, prime=None, end=True):
    on = mode != "off"
    out = [f"===== mode {mode} guest_rc={rc}", f"RUN mode={mode} clips={len(CLIPS)}",
           f"LISTENER listener pid={LP} prio=69 set_fifo=0 uid=1001 chid=1 fixed_priority=1 refgate=1 "
           + (settings or f"ai=0 trend={int(on)} all_words={int(on)}"),
           f"LISTENER_SHA256 {binary or (MUTANT if mode == 'leak' else LISTENER)}"]
    lines, n = (prime or primer()).lines("prime", 0)
    out += lines
    for c in clips:
        lines, n = c.lines("clip", n)
        out += lines
    out.append("LISTENER_END 1")
    if mode == "on":
        out.append("BRIDGE_END 1")
    if end:
        out.append("== end")
    if mode == "on":
        out.append("FRAMES count=2 heartbeats=5 connections=1 reader_stopped=1")
    return "\n".join(out) + "\n"


def good_clips(mode):
    xc = [(7, "INCONCLUSIVE", "LISTENING"), (10, "LISTENING", "SIREN"), (30, "SIREN", "CLEARING"),
          (35, "CLEARING", "LISTENING")]
    xt = [(20, "passing"), (35, "unknown")] if mode != "off" else []
    if mode == "leak":  # the mutant: a passing word stops the siren counting, so it clears earlier
        xc = [(7, "INCONCLUSIVE", "LISTENING"), (10, "LISTENING", "SIREN"), (22, "SIREN", "CLEARING"),
              (30, "CLEARING", "LISTENING")]
        xt = [(20, "passing"), (30, "unknown")]
    sup = [21] if mode == "leak" else []
    return [Clip("x.wav", 100, 40, PRIMER_BLOCKS, xc, xt, events=[(12, "SIREN")], suppressed=sup,
                 ptrends=[(20, "passing", "SIREN")] if mode != "off" else []),
            Clip("y.wav", 140, 30, PRIMER_BLOCKS + 40, [(7, "INCONCLUSIVE", "LISTENING")])]


def frames(*states, start=1, listener=LP):
    return "".join(json.dumps({"n": start + i, "conn": 1, "frame": {
        "seq": start + i, "boot_id": "boot1", "state": s, "trend": t, "side": "right",
        "procs": {"listener": int(listener), "pullover": int(PO)}}}) + "\n" for i, (s, t) in enumerate(states))


class RunCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.saved = (trend.expected_clips, trend.pin_digests, trend.read_header, trend.git_file)
        trend.expected_clips = lambda: list(CLIPS)
        trend.git_file = lambda commit, path: (ROOT / path).read_bytes() if (ROOT / path).exists() else None
        trend.pin_digests = lambda: {n: "0" * 64 for n in CLIPS}
        orig = self.saved[2]

        def read_header(d):
            h = orig(d)
            h["clip_blocks"][trend.PRIMER] = PRIMER_BLOCKS
            return h
        trend.read_header = read_header
        head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        hdr = [f"# commit: {head}", f"# binary listener sha256 {LISTENER}", f"# binary listener_trendleak sha256 {MUTANT}"]
        for path, _ in trend.ARCHIVED:
            hdr.append(f"# script {path} sha256 {hashlib.sha256((ROOT / path).read_bytes()).hexdigest()}")
        hdr += [f"# scored {n} sha256 {trend.sha(trend.ROOT / n)}" for n in trend.SCORED]
        hdr += [f"# clip {n} sha256 {'0' * 64} blocks {b}" for n, b in CLIPS.items()]
        (self.dir / "header.txt").write_text("\n".join(hdr) + "\n")
        (self.dir / "frames.jsonl").write_text(frames(("LISTENING", "unknown"), ("SIREN", "passing")))

    def tearDown(self):
        trend.expected_clips, trend.pin_digests, trend.read_header, trend.git_file = self.saved
        self.tmp.cleanup()

    def write(self, **logs):
        for mode in trend.MODES:
            (self.dir / f"raw-{mode}.log").write_text(logs.get(mode) or pass_log(mode, good_clips(mode)))

    def summary(self):
        rc = trend.score(self.dir)
        return rc, (self.dir / "summary.txt").read_text()

    def invalid(self, **logs):
        self.write(**logs)
        rc, s = self.summary()
        self.assertIn("RUN INVALID", s)
        self.assertNotEqual(rc, 0)
        return s

    def test_valid_run(self):
        self.write()
        rc, s = self.summary()
        self.assertIn("RUN VALID", s)
        self.assertIn("SAFETY PASS", s)
        self.assertIn("FRAMES PASS", s)
        self.assertEqual(rc, 0)

    def test_clip_list_and_structure(self):
        self.invalid(on=pass_log("on", good_clips("on")[:1]))
        self.invalid(off=pass_log("off", good_clips("off") + good_clips("off")[1:]))
        log = pass_log("on", good_clips("on"))
        self.invalid(on=log.replace("== clip x.wav\n", "== clip extra.wav\n== clip x.wav\n", 1))
        self.invalid(on=log.replace("== end\n", ""))
        self.invalid(on=log.replace("replay_rc=0\n", "replay_rc=1\nreplay_rc=0\n", 2))
        self.invalid(on=log.replace("guest_rc=0", "guest_rc=124"))
        self.invalid(on=log.replace("===== mode on", "===== mode off"))
        self.invalid(on=log.replace("LISTENER_END 1", "LISTENER_END 0"))

    def test_replay_must_be_the_named_clip(self):
        log = pass_log("on", good_clips("on"))
        self.invalid(on=log.replace("replay /tmp/po/trend/y.wav ", "replay /tmp/po/trend/x.wav "))

    def test_primer_must_succeed(self):
        bad = primer()
        bad.rc = 3
        self.invalid(on=pass_log("on", good_clips("on"), prime=bad))
        bad = primer()
        bad.name = "other.wav"
        self.assertIn("sections", self.invalid(on=pass_log("on", good_clips("on"), prime=bad)))

    def test_listener_identity(self):
        clips = good_clips("on")
        clips[1].lp = "2002"
        self.invalid(on=pass_log("on", clips))
        log = pass_log("on", good_clips("on"))
        self.invalid(on=log + "LISTENER listener pid=2002 prio=69 ai=0 trend=1 all_words=1\n")

    def test_leak_must_run_the_mutant_and_follow_an_earlier_passing_word(self):
        self.invalid(leak=pass_log("leak", good_clips("leak"), binary=LISTENER))
        self.invalid(leak=pass_log("leak", good_clips("leak"), settings="ai=0 trend=0 all_words=0"))
        on = good_clips("on")
        on[0].suppressed = [21]
        self.invalid(on=pass_log("on", on))
        self.write()
        for sup, to in (([], "CLEARING"), ([23], "CLEARING"), ([21], "NO_SOUND")):
            # no suppressed candidate; one only after the difference; a difference to NO_SOUND
            leak = good_clips("leak")
            leak[0].suppressed = sup
            leak[0].changes[2] = (22, "SIREN", to)
            leak[0].changes[3] = (30, to, "LISTENING")
            self.write(leak=pass_log("leak", leak))
            rc, s = self.summary()
            self.assertIn("RUN VALID", s)
            self.assertIn("SAFETY FAIL", s)
            self.assertEqual(rc, 1)
        # identical states, only the trend lines differ: nothing detected
        self.write(leak=pass_log("leak", good_clips("on")))
        self.assertIn("SAFETY FAIL", self.summary()[1])

    def test_on_and_off_must_match(self):
        off = good_clips("off")
        off[0].changes[2] = (31, "SIREN", "CLEARING")
        self.write(off=pass_log("off", off))
        rc, s = self.summary()
        self.assertIn("RUN VALID", s)
        self.assertIn("SAFETY FAIL", s)
        self.assertEqual(rc, 1)
        off = good_clips("off")
        off[1].side = "left"
        self.write(off=pass_log("off", off))
        self.assertIn("SAFETY FAIL", self.summary()[1])

    def test_lost_or_bad_listener_lines(self):
        # lost lines show as a gap in the line numbers, wherever they were
        for drop in ([(30, f"SIREN -> CLEARING {LINE}")],
                     [(30, f"SIREN -> CLEARING {LINE}"), (35, f"CLEARING -> LISTENING {LINE}"), (35, "trend=unknown")],
                     [(10, f"LISTENING -> SIREN {LINE}"), (30, f"SIREN -> CLEARING {LINE}"),
                      (35, f"CLEARING -> LISTENING {LINE}"), (20, "trend=passing"), (35, "trend=unknown")]):
            clips = good_clips("on")
            clips[0].drop = set(drop)
            self.invalid(on=pass_log("on", clips))
        log = pass_log("on", good_clips("on"))
        self.invalid(on=log.replace(f"LISTENING -> SIREN {LINE}", "LISTENING -> SIREN score=0.7"))
        self.invalid(on=log.replace("trend=passing", "trend=banana"))
        # lines out of order in arrival
        lines = log.splitlines()
        i = next(i for i, x in enumerate(lines) if "LISTENING -> SIREN" in x)
        lines[i], lines[i + 1] = lines[i + 1], lines[i]
        self.invalid(on="\n".join(lines) + "\n")
        # a block not judged, a dropped block
        self.invalid(on=log.replace("blocks=82 ", "blocks=81 "))
        self.invalid(on=log.replace("blocks=52 late=0 dropped=0", "blocks=52 late=0 dropped=1"))
        # pullctl saw a state the listener lines do not have, or a line of another clip
        clips = good_clips("on")
        clips[0].events = [(12, "LISTENING")]
        self.invalid(on=pass_log("on", clips))
        clips = good_clips("on")
        clips[1].events = [(-3, "LISTENING")]
        self.invalid(on=pass_log("on", clips))
        # the side read gave no side
        clips = good_clips("on")
        clips[1].side = ""
        self.invalid(on=pass_log("on", clips))

    def test_final_state_and_published_trend(self):
        # a clip that ends in silence: pullctl's verdict code is 3, and that is a valid replay
        clips = good_clips("on")
        clips[1].changes.append((25, "LISTENING", "NO_SOUND"))
        off = good_clips("off")
        off[1].changes.append((25, "LISTENING", "NO_SOUND"))
        leak = good_clips("leak")
        leak[1].changes.append((25, "LISTENING", "NO_SOUND"))
        self.write(on=pass_log("on", clips), off=pass_log("off", off), leak=pass_log("leak", leak))
        rc, s = self.summary()
        self.assertIn("RUN VALID", s)
        self.assertEqual(rc, 0)
        clips[1].rc = 0
        self.invalid(on=pass_log("on", clips))
        log = pass_log("on", good_clips("on"))
        self.invalid(on=log.replace("replay final state=LISTENING block_state=LISTENING mic_seq=139",
                                    "replay timeout state=LISTENING block_state=LISTENING mic_seq=139"))
        # a timer moved the published state on: unknown under NO_SOUND is right, a word is not
        for ptrends, ok in (([(39, "unknown", "NO_SOUND")], True), ([(25, "passing", "NO_SOUND")], False),
                            ([(25, "unknown", "SIREN")], False), ([(25, "passing", "SIREN")], True)):
            clips = good_clips("on")
            clips[0].ptrends = ptrends
            self.write(on=pass_log("on", clips))
            self.assertIn("RUN VALID" if ok else "RUN INVALID", self.summary()[1], ptrends)

    def test_frames(self):
        self.write()
        for body in (frames(("NO_SOUND", "passing")), "",
                     frames(("SIREN", "passing")) + '{"lost": 1, "after": 1}\n',
                     frames(("LISTENING", "unknown"), ("SIREN", "passing")).replace('"conn": 1', '"conn": 2', 1),
                     frames(("SIREN", "passing")).replace(f'"listener": {LP}', '"listener": 9'),
                     frames(("SIREN", "banana"))):
            (self.dir / "frames.jsonl").write_text(body)
            rc, s = self.summary()
            self.assertIn("FRAMES FAIL", s, body)
            self.assertNotEqual(rc, 0)
        # frames of another listener before the tested one starts are ignored
        other = frames(("LISTENING", "unknown"), listener="9")
        (self.dir / "frames.jsonl").write_text(other + frames(("LISTENING", "unknown"), ("SIREN", "passing"), start=2))
        self.write(on=pass_log("on", good_clips("on")).replace("FRAMES count=2", "FRAMES count=3"))
        self.assertIn("FRAMES PASS", self.summary()[1])
        # the reader read more frames than were saved
        self.write(on=pass_log("on", good_clips("on")).replace("FRAMES count=2", "FRAMES count=4"))
        self.assertIn("FRAMES FAIL", self.summary()[1])
        # frames of another boot
        (self.dir / "frames.jsonl").write_text(frames(("LISTENING", "unknown"), ("SIREN", "passing")).replace(
            "boot1", "boot2"))
        self.write()
        self.assertIn("FRAMES FAIL", self.summary()[1])
        (self.dir / "frames.jsonl").write_text(frames(("LISTENING", "unknown"), ("SIREN", "passing")))
        self.write(on=pass_log("on", good_clips("on")).replace("BRIDGE_END 1", "BRIDGE_END 0"))
        self.assertIn("FRAMES FAIL", self.summary()[1])
        self.write(on=pass_log("on", good_clips("on")).replace("reader_stopped=1", "reader_stopped=0"))
        self.assertIn("FRAMES FAIL", self.summary()[1])

    def test_run_bound_to_its_files(self):
        self.write()
        hdr = (self.dir / "header.txt").read_text()
        for old, new in (("# scored ml/trend/truth.csv sha256 ", "# scored ml/trend/truth.csv sha256 0"),
                         ("# script tests/target/trend_run.sh sha256 ", "# script tests/target/trend_run.sh sha256 0"),
                         (f"# clip x.wav sha256 {'0' * 64}", f"# clip x.wav sha256 {'1' * 64}"),
                         ("# commit: ", "# commit: x")):
            (self.dir / "header.txt").write_text(hdr.replace(old, new))
            self.assertEqual(trend.score(self.dir), 2)
        # the commit's own scorer differs from the one in use
        (self.dir / "header.txt").write_text(hdr)
        trend.git_file = lambda commit, path: b"other" if path == "ml/trend/score.py" else (ROOT / path).read_bytes()
        self.assertEqual(trend.score(self.dir), 2)


class FrameReaderTest(unittest.TestCase):
    def test_only_state_events_are_kept_and_a_lost_stream_is_written(self):
        body = (b"event: state\ndata: {\"state\":\"SIREN\",\"trend\":\"closer\",\"side\":\"right\",\"age_ms\":5}\n\n"
                b"event: heartbeat\ndata: {\"v\":1,\"seq\":3}\n\n"
                b"event: state\ndata: {\"state\":\"CLEARING\",\"trend\":\"closer\",\"side\":\"right\"}\n\n")

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as d:
                f = trend.Frames(Path(d) / "frames.jsonl", f"http://127.0.0.1:{srv.server_address[1]}/state")
                f.start()
                for _ in range(80):
                    out = Path(d) / "frames.jsonl"
                    if out.exists() and "lost" in out.read_text():
                        break
                    threading.Event().wait(0.05)
                f.stop.set()
                f.join(timeout=5)
                recs = [json.loads(x) for x in (Path(d) / "frames.jsonl").read_text().splitlines()]
                kept = [r for r in recs if "frame" in r]
                self.assertEqual([r["frame"]["state"] for r in kept[:2]], ["SIREN", "CLEARING"])
                self.assertTrue(all("age_ms" not in r["frame"] for r in kept))
                self.assertIn({"lost": 1, "after": 2}, recs)  # the server closed the stream
                self.assertGreaterEqual(f.heartbeats, 1)
        finally:
            srv.shutdown()

    def test_bridge_url_comes_from_the_guest(self):
        q = "qemu-system-x86_64 -netdev user,id=n,hostfwd=tcp:127.0.0.1:2224-:22,hostfwd=tcp:127.0.0.1:8092-:8080"
        self.assertEqual(trend.bridge_url(q), "http://127.0.0.1:8092/state")
        self.assertIsNone(trend.bridge_url("qemu-system-x86_64 -netdev user,id=n"))


class RedactTest(unittest.TestCase):
    def test_block_ages_are_redacted(self):
        self.assertEqual(trend.redact("seq=5 not judged: older than 812 ms when reached (3 so far)"),
                         "seq=5 not judged: older than <redacted> ms when reached (3 so far)")
        status = 'STATUS {"v":1,"seq":4,"boot_id":"x","state":"SIREN","since_ms":1234,"age_ms":56,"pattern":"wail"}'
        out = trend.redact(status)
        self.assertNotIn("1234", out)
        self.assertNotIn(":56", out)
        self.assertEqual(json.loads(out[7:])["state"], "SIREN")


if __name__ == "__main__":
    unittest.main()
