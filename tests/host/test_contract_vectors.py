"""Check the shared client fixture format and its documented reason IDs."""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "docs" / "contract"
LINK_STATES = {"CONNECTING", "LIVE", "LOST", "ERROR"}


class ContractVectorsTest(unittest.TestCase):
    def test_shared_vectors(self):
        data = json.loads((CONTRACT / "vectors.json").read_text(encoding="utf-8"))
        self.assertEqual(set(data), {"pairing", "addresses", "base_frame", "frames", "links", "should_links"})
        readme = (CONTRACT / "README.md").read_text(encoding="utf-8")
        reasons = set(re.findall(r"^\| `([a-z_]+)` \|", readme, flags=re.MULTILINE))
        used_reasons = set()
        for group in ("pairing", "addresses"):
            self.assertTrue(data[group])
            for row in data[group]:
                with self.subTest(group=group, input=row["input"]):
                    self.assertEqual(set(row), {"input", "expect"})
                    self.assertIsInstance(row["input"], str)
                    expect = row["expect"]
                    if "reason" in expect:
                        self.assertEqual(set(expect), {"reason"})
                        used_reasons.add(expect["reason"])
                    elif group == "pairing":
                        self.assertEqual(set(expect), {"url", "code"})
                        self.assertTrue(expect["url"].startswith("http://"))
                        if expect["code"] is not None:
                            self.assertRegex(expect["code"], r"\A[A-Za-z0-9-]{1,32}\Z")
                    else:
                        self.assertEqual(expect, {"ok": True})
        self.assertEqual(used_reasons, reasons)

        protocol = (ROOT / "docs" / "STATE-PROTOCOL.md").read_text(encoding="utf-8")
        required = set(re.findall(r"^\| `([a-z_]+)` \|", protocol, flags=re.MULTILINE))
        self.assertTrue(required)
        self.assertEqual(set(data["base_frame"]), required)
        frames = data["frames"]
        self.assertEqual(frames["valid"], {"expect": "LIVE"})
        self.assertEqual({row["omit"] for row in frames.values() if "omit" in row}, required)
        for row in frames.values():
            self.assertLessEqual(set(row), {"omit", "set", "text", "after", "expect"})
            self.assertIn(row["expect"], {"LIVE", "ERROR"})
            self.assertLessEqual(len(set(row) & {"omit", "set", "text"}), 1)
            if "set" in row:
                self.assertLessEqual(set(row["set"]), required)
            if "text" in row:
                self.assertIsInstance(row["text"], str)
            if "after" in row:
                self.assertEqual(row["after"], "valid")

        # Every source value the protocol lists is accepted on the wire; anything else is not.
        row = re.search(r"^\| `source` \| ([^|]+) \|", protocol, flags=re.MULTILINE)
        self.assertIsNotNone(row)
        listed = set(re.findall(r"`([A-Z]+)`", row.group(1)))
        self.assertEqual(listed, {"LIVE", "REPLAY", "MIXED", "NONE"})
        accepted = {"REPLAY"} | {r["set"]["source"] for r in frames.values()
                                 if r.get("expect") == "LIVE" and "source" in r.get("set", {})}
        self.assertTrue({"NONE"} <= accepted, "a frame with source NONE must be accepted")
        self.assertEqual(frames["unknown_source"], {"set": {"source": "OTHER"}, "expect": "ERROR"})

        self.assertTrue(data["links"])
        self.assertTrue(data["should_links"])
        self.assertFalse(set(data["links"]) & set(data["should_links"]))
        arguments = {"frame": "frame", "http_status": "status", "content_type": "content_type"}
        for events in list(data["links"].values()) + list(data["should_links"].values()):
            self.assertTrue(events)
            previous = 0
            for event in events:
                kind = event["type"]
                self.assertIn(kind, {"open", "close", "tick", "heartbeat"} | arguments.keys())
                self.assertIn(event["expect"], LINK_STATES)
                extra = {arguments[kind]} if kind in arguments else set()
                self.assertEqual(set(event), {"at_ms", "type", "expect"} | extra)
                self.assertIs(type(event["at_ms"]), int)
                self.assertGreaterEqual(event["at_ms"], previous)
                previous = event["at_ms"]
                if kind == "frame":
                    self.assertIn(event["frame"], frames)
                if kind == "http_status":
                    self.assertIn(event["status"], range(201, 600))
                if kind == "content_type":
                    self.assertIsInstance(event["content_type"], str)
