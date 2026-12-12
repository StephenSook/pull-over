"""The QNX state object's trend field against the protocol and the core.

src/common/statejson.h is QNX-only C++ (it includes QNX devctl headers), so this test reads
it as text. It checks:
1. the object's fields keep the protocol's order (docs/contract/vectors.json base_frame);
2. "trend" is a formatted value, not a fixed "unknown", and the value is
   proto::trend_name(proto::shown_trend(v));
3. proto::trend_name, proto::TrendCode and core::Trend list the same four words in the same
   order, and they are the protocol's words (docs/STATE-PROTOCOL.md);
4. shown_trend gives unknown unless the published state is SIREN or CLEARING.

    python3 -m pytest -q tests/host/test_statejson_trend.py
"""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATEJSON = ROOT / "src" / "common" / "statejson.h"
PROTO = ROOT / "src" / "common" / "proto.h"
TREND_HPP = ROOT / "src" / "core" / "trend.hpp"
TREND_CPP = ROOT / "src" / "core" / "trend.cpp"
VECTORS = ROOT / "docs" / "contract" / "vectors.json"
PROTOCOL = ROOT / "docs" / "STATE-PROTOCOL.md"
WORDS = ["unknown", "closer", "passing", "steady"]


def format_string(text: str) -> str:
    """The snprintf format of statejson::format: the adjacent string literals, joined."""
    body = text[text.index("std::snprintf("):]
    body = body[: body.index(");")]
    return "".join(re.findall(r'"((?:[^"\\]|\\.)*)"', body)).replace('\\"', '"')


class StateJsonTrendTest(unittest.TestCase):
    def test_field_order_matches_the_contract(self):
        fmt = format_string(STATEJSON.read_text(encoding="utf-8"))
        keys = re.findall(r'"([a-z_]+)":', fmt)
        top = [k for k in keys if k not in ("mic", "listener", "pullover", "classifier", "tunes")]
        base = list(json.loads(VECTORS.read_text(encoding="utf-8"))["base_frame"])
        self.assertEqual(top, base)

    def test_trend_is_the_published_value(self):
        text = STATEJSON.read_text(encoding="utf-8")
        fmt = format_string(text)
        self.assertIn('"trend":"%s"', fmt)
        self.assertNotIn('"trend":"unknown"', fmt)
        # The arguments after the format: the trend's is the 7th %-conversion (v, seq, boot_id,
        # state, since_ms, age_ms, pattern, trend): count conversions before "trend".
        before = fmt[: fmt.index('"trend"')]
        index = len(re.findall(r"%[a-z]+", before))
        args = text[text.index("std::snprintf("):]
        args = args[args.index('}",') + len('}",'):]  # past the format's last literal
        parts = [p.strip() for p in re.split(r",(?![^()]*\))", args.split(");")[0]) if p.strip()]
        self.assertEqual(parts[index], "proto::trend_name(proto::shown_trend(v))")

    def test_four_words_in_one_order(self):
        proto = PROTO.read_text(encoding="utf-8")
        names = re.search(r"trend_name\(unsigned t\) noexcept \{\s*static const char\* const k\[\] = \{([^}]*)\}", proto)
        self.assertIsNotNone(names)
        self.assertEqual(re.findall(r'"([a-z]+)"', names.group(1)), WORDS)
        codes = re.search(r"enum TrendCode : std::uint8_t \{([^}]*)\}", proto).group(1)
        self.assertEqual([c.strip().split(" ")[0] for c in codes.split(",")],
                         ["kTrendUnknown", "kTrendCloser", "kTrendPassing", "kTrendSteady"])
        self.assertIn("kTrendUnknown = 0", codes)
        core = re.search(r"enum class Trend : std::uint8_t \{([^}]*)\}", TREND_HPP.read_text(encoding="utf-8")).group(1)
        self.assertEqual([c.split("=")[0].strip() for c in core.split(",")], ["UNKNOWN", "CLOSER", "PASSING", "STEADY"])
        self.assertEqual([int(c.split("=")[1]) for c in core.split(",")], [0, 1, 2, 3])
        cpp = TREND_CPP.read_text(encoding="utf-8")
        for word, member in zip(WORDS, ["UNKNOWN", "CLOSER", "PASSING", "STEADY"]):
            self.assertIn(f'case Trend::{member}: return "{word}";', cpp)
        row = next(line for line in PROTOCOL.read_text(encoding="utf-8").splitlines() if line.startswith("| `trend` |"))
        self.assertEqual(sorted(re.findall(r"`([a-z]+)`", row.split("|")[2])), sorted(WORDS))

    def test_shown_only_with_a_warning_up(self):
        proto = PROTO.read_text(encoding="utf-8")
        body = re.search(r"inline unsigned shown_trend\(const StateView& v\) noexcept \{(.*?)\n\}", proto, re.S).group(1)
        self.assertIn("v.state == kSiren || v.state == kClearing ? v.trend", body)
        self.assertIn("kTrendUnknown", body)


if __name__ == "__main__":
    unittest.main()
