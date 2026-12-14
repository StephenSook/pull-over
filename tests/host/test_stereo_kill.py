"""tests/target/stereo_kill.py's checks, on the output of a recorded green run and on the same
output with one thing broken at a time: each break must fail the run. No guest runs here."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))

import prereg2  # noqa: E402
import stereo_kill  # noqa: E402

LOG = (ROOT / "evidence" / "stereo-kill-20261214" / "stereo_kill-boot1.log").read_text(encoding="utf-8")
RAW = LOG[LOG.index("\nRUN cond=") + 1: LOG.index("\n== checks")]
BLOCKS = {"song40.wav": 625, "siren-long.wav": 173}
FIRST = int(re.search(r"^replay \S+ source=\S+ first_seq=(\d+)", RAW, re.M).group(1))
RAISE = re.compile(r"^seq=(\d+) LISTENING -> SIREN .*\n", re.M)
RAISED = next(m for m in RAISE.finditer(RAW) if int(m.group(1)) >= FIRST)


def failed(raw: str, rc: int = 0) -> list[str]:
    return [what for what, ok, _ in stereo_kill.checks(raw, rc, BLOCKS) if not ok]


def test_the_recorded_run_passes():
    assert failed(RAW) == []


@pytest.mark.parametrize("broken, says", [
    (RAW.replace(RAISED.group(0), ""), "SIREN came up"),
    (RAW.replace(RAISED.group(0), RAISED.group(0).replace(
        f"seq={RAISED.group(1)} ", f"seq={FIRST + prereg2.LEAD_BLOCKS - 5} ")), "SIREN came up"),
    (re.sub(r"^TRIGGER .*\n", "", RAW, flags=re.M), "the stereo was killed"),
    (re.sub(r"^(KILL pid=\d+) rc=0$", r"\1 rc=1", RAW, flags=re.M), "the stereo was killed"),
    (re.sub(r"^GONE .*\n", "", RAW, flags=re.M), "the stereo was killed"),
    (RAW.replace(RAISED.group(0), RAISED.group(0)
                 + f"seq={int(RAISED.group(1)) + 20} SIREN -> LISTENING score=0.000 source=REPLAY\n"), "SIREN still stood"),
    (RAW.replace("LOAD_END 1", "LOAD_END 0"), "the run is complete"),
    (re.sub(r"^watch_lines_mixed=\d+$", "watch_lines_mixed=0", RAW, flags=re.M), "the stereo's song alone"),
])
def test_one_broken_thing_fails_the_run(broken, says):
    assert broken != RAW
    assert any(what.startswith(says) for what in failed(broken))


def test_a_raise_on_the_song_alone_fails_the_run():
    lo, hi = (int(re.search(rf"^== case c2 .*{k}=(\d+)", RAW, re.M).group(1)) for k in ("from", "to"))
    false_alarm = f"seq={(lo + hi) // 2} LISTENING -> SIREN score=0.900 source=MIXED\n"
    head, tail = RAW.split("== listener transitions", 1)
    line, rest = tail.split("\n", 1)
    assert any(w.startswith("the stereo's song alone") for w in
               failed(f"{head}== listener transitions{line}\n{false_alarm}{rest}"))


def test_no_output_fails_every_check():
    assert len(failed("", 124)) == len(stereo_kill.checks(RAW, 0, BLOCKS))
