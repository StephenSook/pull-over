"""The dash and both phone apps show the same line under each state word.

The fixed lines live in three files: web/shared/view.ts (the dash), the iOS
Presenter.swift and the Android Presenter.kt. This test reads every fixed line
from the dash's state switch and checks that both phone presenters carry the
same string literal. It fails when one surface changes its words alone, as
happened with "Emergency vehicle near." (the dash moved to "Siren detected.").

    python3 -m pytest -q tests/host/test_state_lines_parity.py
    python3 tests/host/test_state_lines_parity.py
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VIEW = ROOT / "web" / "shared" / "view.ts"
IOS = ROOT / "mobile" / "ios" / "PullOverCore" / "Sources" / "PullOverCore" / "Presenter.swift"
ANDROID = ROOT / "mobile" / "android" / "app" / "src" / "main" / "java" / "com" / "stephensookra" / "pullover" / "Presenter.kt"

# Each state of the car's state object, in the order of the dash's switch.
STATES = ("SIREN", "LISTENING", "CLEARING", "INCONCLUSIVE", "NO_SOUND", "HELD", "RESTARTING", "STATE_DOWN")


def dash_lines() -> dict[str, list[str]]:
    """The single-quoted line literals in each `case 'STATE'` block of view.ts."""
    text = VIEW.read_text(encoding="utf-8")
    switch = text[text.index("switch (obj.state)"):]
    starts = [(m.start(), m.group(1)) for m in re.finditer(r"case '([A-Z_]+)':", switch)]
    out: dict[str, list[str]] = {}
    for i, (start, state) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else switch.index("default:")
        block = switch[start:end]
        found: list[str] = []
        for m in re.finditer(r"line:\s*(.+?)(?:,\n|\n\s*\}|,\s*\}|\s*\};)", block, flags=re.S):
            # Every single-quoted literal, scanned left to right so an empty '' is its own token.
            found += [lit for lit in re.findall(r"'((?:[^'\\\n]|\\.)*)'", m.group(1)) if lit]
        out[state] = found
    return out


class StateLinesParityTest(unittest.TestCase):
    def test_dash_has_a_fixed_line_for_every_state_but_held(self):
        lines = dash_lines()
        self.assertEqual(tuple(lines), STATES)
        for state in STATES:
            with self.subTest(state=state):
                if state == "HELD":
                    # HELD carries the sound age, so its line is a template, not a fixed literal.
                    self.assertEqual(lines[state], [])
                else:
                    self.assertEqual(len(lines[state]), 1, lines[state])
        self.assertEqual(lines["SIREN"], ["Siren detected."])
        self.assertEqual(lines["LISTENING"], ["No siren warning."])

    def test_both_phones_use_the_dash_lines(self):
        ios = IOS.read_text(encoding="utf-8")
        android = ANDROID.read_text(encoding="utf-8")
        for state, lines in dash_lines().items():
            for line in lines:
                with self.subTest(state=state, line=line):
                    # assertTrue, not assertIn, so a failure names the line instead of printing the file.
                    self.assertTrue(f'"{line}"' in ios, f"iOS Presenter.swift lacks the dash line for {state}")
                    self.assertTrue(f'"{line}"' in android, f"Android Presenter.kt lacks the dash line for {state}")

    def test_old_lines_are_gone_from_both_phones(self):
        for path in (IOS, ANDROID):
            text = path.read_text(encoding="utf-8")
            for old in ("Emergency vehicle near.", "No siren heard."):
                with self.subTest(path=path.name, old=old):
                    self.assertFalse(old in text, f"{path.name} still says {old!r}")


if __name__ == "__main__":
    unittest.main()
