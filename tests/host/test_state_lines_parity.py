"""The dash and both phone apps show the same line under each state word.

The fixed lines live in three files: web/shared/view.ts (the dash), the iOS
Presenter.swift and the Android Presenter.kt. This test reads the fixed line of each
state from the dash's state switch, then reads the same state's branch in each phone
presenter, and checks that the branch carries exactly the same fixed line. It fails when
one surface changes its words alone, as happened with "Emergency vehicle near." (the
dash moved to "Siren detected."). The Android drive notification is checked too for the
states whose notification repeats the board line.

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

# Each state of the car's state object, in the order of the dash's switch, with the iOS case name.
STATES = {
    "SIREN": "siren", "LISTENING": "listening", "CLEARING": "clearing", "INCONCLUSIVE": "inconclusive",
    "NO_SOUND": "noSound", "HELD": "held", "RESTARTING": "restarting", "STATE_DOWN": "stateDown",
}
# States whose Android notification text is the board line itself.
NOTIFICATION_SAME = ("LISTENING", "CLEARING", "INCONCLUSIVE")


def section(text: str, start: str, end: str) -> str:
    """The text between two markers; fails loudly when either is missing."""
    i = text.index(start)
    return text[i:text.index(end, i + len(start))]


def blocks(body: str, pattern: str) -> dict[str, str]:
    """Split a switch body at each branch label that `pattern` (one group: the name) matches."""
    found = list(re.finditer(pattern, body))
    return {m.group(1): body[m.end():found[i + 1].start() if i + 1 < len(found) else len(body)]
            for i, m in enumerate(found)}


def fixed(literals: list[str]) -> list[str]:
    """Whole-sentence literals only: a letter in them and no interpolation."""
    return [s for s in literals if re.search(r"[A-Za-z]", s) and "${" not in s and "\\(" not in s]


def dash_lines() -> dict[str, list[str]]:
    """The quoted literals of each state's `line:` value in view.ts (single or double quotes)."""
    switch = section(VIEW.read_text(encoding="utf-8"), "switch (obj.state)", "default:")
    out: dict[str, list[str]] = {}
    for state, block in blocks(switch, r"case '([A-Z_]+)':").items():
        found: list[str] = []
        for m in re.finditer(r"line:\s*(.+?)(?:,\n|\n\s*\}|,\s*\}|\s*\};)", block, flags=re.S):
            # Every quoted literal, scanned left to right so an empty '' is its own token.
            found += [a or b for a, b in re.findall(r"'((?:[^'\\\n]|\\.)*)'|\"((?:[^\"\\\n]|\\.)*)\"", m.group(1))]
        out[state] = fixed(found)
    return out


def quoted(text: str) -> list[str]:
    """Double-quoted literals (Swift and Kotlin)."""
    return re.findall(r"\"((?:[^\"\\\n]|\\.)*)\"", text)


def ios_lines() -> dict[str, list[str]]:
    """The fixed literals in each case of Presenter.liveScreen's switch, in its `line:` argument."""
    body = section(IOS.read_text(encoding="utf-8"), "public static func liveScreen(", "public static func liveFacts(")
    out: dict[str, list[str]] = {}
    for name, block in blocks(body, r"case \.(\w+):").items():
        m = re.search(r"line:\s*(.+?),\s*(?:notices|recall):", block, flags=re.S)
        out[name] = fixed(quoted(m.group(1))) if m else []
    return out


def android_lines(start: str, end: str) -> dict[str, list[str]]:
    """The fixed literals in each `Warning.X ->` branch between two markers of Presenter.kt."""
    body = section(ANDROID.read_text(encoding="utf-8"), start, end)
    return {name: fixed(quoted(block)) for name, block in blocks(body, r"Warning\.([A-Z_]+) ->").items()}


class StateLinesParityTest(unittest.TestCase):
    def test_dash_has_a_fixed_line_for_every_state_but_held(self):
        lines = dash_lines()
        self.assertEqual(tuple(lines), tuple(STATES))
        for state in STATES:
            with self.subTest(state=state):
                if state == "HELD":
                    # HELD carries the sound age, so its line is a template, not a fixed literal.
                    self.assertEqual(lines[state], [])
                else:
                    self.assertEqual(len(lines[state]), 1, lines[state])
        self.assertEqual(lines["SIREN"], ["Siren detected."])
        self.assertEqual(lines["LISTENING"], ["No siren warning."])

    def test_each_ios_branch_has_the_dash_line(self):
        ios = ios_lines()
        self.assertEqual(sorted(ios), sorted(STATES.values()), "iOS liveScreen must have one case per state")
        for state, lines in dash_lines().items():
            with self.subTest(state=state):
                self.assertEqual(ios[STATES[state]], lines, f"iOS liveScreen case .{STATES[state]}")

    def test_each_android_branch_has_the_dash_line(self):
        board = android_lines("private fun state(", "\n    }\n}")
        self.assertEqual(sorted(board), sorted(STATES), "Android state() must have one branch per state")
        for state, lines in dash_lines().items():
            with self.subTest(state=state):
                self.assertEqual(board[state], lines, f"Android state() branch Warning.{state}")

    def test_android_notification_repeats_the_board_line(self):
        notes = android_lines("fun notification(", "fun screen(")
        dash = dash_lines()
        for state in NOTIFICATION_SAME:
            with self.subTest(state=state):
                self.assertEqual(notes[state], dash[state], f"Android notification branch Warning.{state}")

    def test_old_lines_are_gone_from_both_phones(self):
        for path in (IOS, ANDROID):
            text = path.read_text(encoding="utf-8")
            for old in ("Emergency vehicle near.", "No siren heard."):
                with self.subTest(path=path.name, old=old):
                    self.assertFalse(old in text, f"{path.name} still says {old!r}")


if __name__ == "__main__":
    unittest.main()
