"""tests/target/trend.py, the checker of the trend's QNX runs, on hand-made logs: a valid run
passes, and each way a run can fail to prove its point makes it invalid or fails it.

    python3 -m pytest -q tests/host/test_trend_runs.py
"""

import http.server
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import trend  # noqa: E402

LISTENER, MUTANT = "a" * 64, "b" * 64
CLIPS = {"x.wav": 40, "y.wav": 30}
LINE = "score=0.700 pattern=WAIL ref=NONE hint=0 source=REPLAY"


def clip_text(name, first, n, judged, changes, trends=(), rc=0, side="right", final=None):
    """One clip section: changes are (block, from, to), trends (block, word)."""
    state = final or (changes[-1][2] if changes else "LISTENING")
    out = [f"== clip {name}", f"replay /tmp/po/trend/{name} source=REPLAY first_seq={first} blocks={n}"]
    out += [f"replay final state={state} block_state={state} mic_seq={first + n - 1} pattern=none ref=NONE ai=OFF "
            f"source=REPLAY listener=1 mic=2 pullover=3 classifier=0 tunes=0 hints=0 blocks={judged + n} late=0 "
            "dropped=0 trend=unknown",
            f"replay verdict expect=- final={state} rc={rc}", f"replay_rc={rc}", "SIDE_RC 0", f"SIDE {side}",
            f"== listener lines pid=1 from={first}"]
    lines = [(k, f"seq={first + k} {a} -> {b} {LINE}") for k, a, b in changes]
    lines += [(k, f"seq={first + k} trend={w}") for k, w in trends]
    out += [x for _, x in sorted(lines, key=lambda t: t[0])]
    out.append(f"== end clip {name}")
    return out


def pass_log(mode, clips, binary=None, end=True, rc=0, settings=None):
    on = mode != "off"
    out = [f"===== mode {mode} guest_rc={rc}", f"RUN mode={mode} clips={len(clips)}",
           "LISTENER listener pid=1 prio=69 set_fifo=0 uid=1001 chid=1 fixed_priority=1 refgate=1 "
           + (settings or f"ai=0 trend={int(on)} all_words={int(on)}"),
           f"LISTENER_SHA256 {binary or (MUTANT if mode == 'leak' else LISTENER)}",
           "== prime p.wav", "replay final state=LISTENING block_state=LISTENING mic_seq=9 pattern=none ref=NONE ai=OFF "
           "source=REPLAY listener=1 mic=2 pullover=3 classifier=0 tunes=0 hints=0 blocks=10 late=0 dropped=0 "
           "trend=unknown", "== end prime p.wav"]
    for c in clips:
        out += c
    if mode == "on":
        out.append("BRIDGE_END 1")
    if end:
        out.append("== end")
    if mode == "on":
        out.append("FRAMES count=2 heartbeats=5 connections=1")
    return "\n".join(out) + "\n"


def good_clips(mode):
    x_changes = [(0, "INCONCLUSIVE", "LISTENING"), (5, "LISTENING", "SIREN"), (30, "SIREN", "CLEARING"),
                 (35, "CLEARING", "LISTENING")]
    x_trends = [(20, "passing"), (35, "unknown")] if mode != "off" else []
    if mode == "leak":  # the mutant: a passing word stops the siren counting, so it clears earlier
        x_changes = [(0, "INCONCLUSIVE", "LISTENING"), (5, "LISTENING", "SIREN"), (22, "SIREN", "CLEARING"),
                     (30, "CLEARING", "LISTENING")]
        x_trends = [(20, "passing"), (30, "unknown")]
    return [clip_text("x.wav", 100, 40, 10, x_changes, x_trends),
            clip_text("y.wav", 140, 30, 50, [(0, "INCONCLUSIVE", "LISTENING")])]


class RunCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.saved = trend.expected_clips
        trend.expected_clips = lambda: list(CLIPS)
        hdr = [f"# binary listener sha256 {LISTENER}", f"# binary listener_trendleak sha256 {MUTANT}"]
        hdr += [f"# scored {n} sha256 {trend.sha(trend.ROOT / n)}" for n in trend.SCORED]
        hdr += [f"# clip {n} sha256 {'0' * 64} blocks {b}" for n, b in CLIPS.items()]
        (self.dir / "header.txt").write_text("\n".join(hdr) + "\n")
        frames = ['{"n": 1, "frame": {"state": "LISTENING", "trend": "unknown", "side": "right"}}',
                  '{"n": 2, "frame": {"state": "SIREN", "trend": "passing", "side": "right"}}']
        (self.dir / "frames.jsonl").write_text("\n".join(frames) + "\n")

    def tearDown(self):
        trend.expected_clips = self.saved
        self.tmp.cleanup()

    def write(self, **logs):
        for mode in trend.MODES:
            (self.dir / f"raw-{mode}.log").write_text(logs.get(mode) or pass_log(mode, good_clips(mode)))

    def summary(self):
        rc = trend.score(self.dir)
        return rc, (self.dir / "summary.txt").read_text()

    def test_valid_run(self):
        self.write()
        rc, s = self.summary()
        self.assertIn("RUN VALID", s)
        self.assertIn("SAFETY PASS", s)
        self.assertIn("FRAMES PASS", s)
        self.assertEqual(rc, 0)

    def test_missing_or_repeated_clip(self):
        self.write(on=pass_log("on", good_clips("on")[:1]))
        rc, s = self.summary()
        self.assertIn("RUN INVALID", s)
        self.assertNotEqual(rc, 0)
        self.write(off=pass_log("off", good_clips("off") + good_clips("off")[1:]))
        self.assertIn("RUN INVALID", self.summary()[1])

    def test_leak_must_run_the_mutant_and_follow_a_passing_word(self):
        self.write(leak=pass_log("leak", good_clips("leak"), binary=LISTENER))
        self.assertIn("RUN INVALID", self.summary()[1])
        self.write(leak=pass_log("leak", good_clips("leak"), settings="ai=0 trend=0 all_words=0"))
        self.assertIn("RUN INVALID", self.summary()[1])
        # differs, but with no passing word before the difference: not a detection
        leak = good_clips("leak")
        leak[0] = [x for x in leak[0] if "trend=passing" not in x]
        self.write(leak=pass_log("leak", leak))
        rc, s = self.summary()
        self.assertIn("SAFETY FAIL", s)
        self.assertNotEqual(rc, 0)
        # identical leak: nothing detected
        self.write(leak=pass_log("leak", good_clips("on")))
        self.assertIn("SAFETY FAIL", self.summary()[1])

    def test_on_and_off_must_match(self):
        off = good_clips("off")
        off[0] = clip_text("x.wav", 100, 40, 10, [(0, "INCONCLUSIVE", "LISTENING"), (5, "LISTENING", "SIREN"),
                                                  (31, "SIREN", "CLEARING"), (35, "CLEARING", "LISTENING")])
        self.write(off=pass_log("off", off))
        rc, s = self.summary()
        self.assertIn("RUN VALID", s)
        self.assertIn("SAFETY FAIL", s)
        self.assertEqual(rc, 1)

    def test_failed_replay_and_lost_lines(self):
        bad = good_clips("on")
        bad[1] = clip_text("y.wav", 140, 30, 50, [(0, "INCONCLUSIVE", "LISTENING")], rc=1)
        self.write(on=pass_log("on", bad))
        self.assertIn("did not finish with rc 0", self.summary()[1])
        # a block not judged
        bad = good_clips("on")
        bad[1] = [x.replace("blocks=80 ", "blocks=79 ") for x in bad[1]]
        self.write(on=pass_log("on", bad))
        self.assertIn("judged 29 of 30", self.summary()[1])
        # the last two change lines lost: the replay's final state no longer matches
        bad = good_clips("on")
        bad[0] = [x for x in bad[0] if "SIREN -> CLEARING" not in x and "CLEARING -> LISTENING" not in x]
        self.write(on=pass_log("on", bad))
        self.assertIn("RUN INVALID", self.summary()[1])
        # a middle change lost: the next change does not start from the state held
        bad = good_clips("on")
        bad[0] = [x for x in bad[0] if "SIREN -> CLEARING" not in x]
        self.write(on=pass_log("on", bad))
        self.assertIn("change from CLEARING, but the state was SIREN", self.summary()[1])
        # a truncated line, an unknown word, no end marker, a failed guest, an empty side
        for mutate in (lambda t: t.replace(f"LISTENING -> SIREN {LINE}", "LISTENING -> SIREN score=0.7"),
                       lambda t: t.replace("trend=passing", "trend=banana"),
                       lambda t: t.replace("== end\n", ""),
                       lambda t: t.replace("guest_rc=0", "guest_rc=124"),
                       lambda t: t.replace("SIDE right", "SIDE ")):
            self.write(on=mutate(pass_log("on", good_clips("on"))))
            self.assertIn("RUN INVALID", self.summary()[1])

    def test_frames(self):
        self.write()
        (self.dir / "frames.jsonl").write_text('{"n": 1, "frame": {"state": "NO_SOUND", "trend": "passing", '
                                               '"side": "right"}}\n')
        rc, s = self.summary()
        self.assertIn("FRAMES FAIL", s)
        self.assertNotEqual(rc, 0)
        (self.dir / "frames.jsonl").write_text("")
        self.assertIn("FRAMES FAIL", self.summary()[1])
        (self.dir / "frames.jsonl").write_text(
            '{"n": 1, "frame": {"state": "SIREN", "trend": "passing", "side": "right"}}\n'.replace("1,", "1,") * 1
            + '{"n": 2, "frame": {"state": "SIREN", "trend": "passing", "side": "right"}}\n')
        self.write(on=pass_log("on", good_clips("on")))
        self.assertIn("FRAMES PASS", self.summary()[1])
        self.write(on=pass_log("on", good_clips("on")).replace("connections=1", "connections=2"))
        self.assertIn("FRAMES FAIL", self.summary()[1])
        self.write(on=pass_log("on", good_clips("on")).replace("BRIDGE_END 1", "BRIDGE_END 0"))
        self.assertIn("FRAMES FAIL", self.summary()[1])

    def test_scored_files_bound_to_the_run(self):
        self.write()
        hdr = (self.dir / "header.txt").read_text()
        (self.dir / "header.txt").write_text(hdr.replace("# scored ml/trend/truth.csv sha256 ", "# scored ml/trend/truth.csv sha256 0"))
        self.assertEqual(trend.score(self.dir), 2)


class FrameReaderTest(unittest.TestCase):
    def test_only_state_events_are_kept(self):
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
        saved = trend.BRIDGE_URL
        trend.BRIDGE_URL = f"http://127.0.0.1:{srv.server_address[1]}/state"
        try:
            with tempfile.TemporaryDirectory() as d:
                f = trend.Frames(Path(d) / "frames.jsonl")
                f.start()
                for _ in range(50):
                    if f.connections >= 1 and f.count >= 2:
                        break
                    threading.Event().wait(0.05)
                f.stop.set()
                f.join(timeout=5)
                kept = (Path(d) / "frames.jsonl").read_text().splitlines()
                self.assertGreaterEqual(len(kept), 2)
                self.assertTrue(all('"state"' in x and "age_ms" not in x for x in kept))
                self.assertGreaterEqual(f.heartbeats, 1)
        finally:
            trend.BRIDGE_URL = saved
            srv.shutdown()


class RedactTest(unittest.TestCase):
    def test_block_ages_are_redacted(self):
        self.assertEqual(trend.redact("seq=5 not judged: older than 812 ms when reached (3 so far)"),
                         "seq=5 not judged: older than <redacted> ms when reached (3 so far)")


if __name__ == "__main__":
    unittest.main()
