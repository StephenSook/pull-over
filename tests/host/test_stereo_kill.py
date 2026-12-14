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
FIRST = int(re.search(r"^replay \S+ source=\S+ first_seq=(\d+)", RAW, re.M).group(1))
LAST = FIRST + stereo_kill.BLOCKS[stereo_kill.SIREN] - 1
RAISE = re.compile(r"^seq=(\d+) LISTENING -> SIREN .*\n", re.M)
RAISED = next(m for m in RAISE.finditer(RAW) if int(m.group(1)) >= FIRST)


def failed(raw: str, rc: int = 0) -> list[str]:
    return [what for what, ok, _ in stereo_kill.checks(raw, rc) if not ok]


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
    (re.sub(r"^watch_lines_mixed=\d+$", "watch_lines_mixed=0", RAW, flags=re.M), "the stereo's whole song"),
    (RAW.replace(" siren_raises=0", " siren_raises=1"), "the stereo's whole song"),
    (RAW.replace(" read_failures=0", " read_failures=3"), "the stereo's whole song"),
    (re.sub(r"^(== case c2) to=\d+$", r"\1 to=20", RAW, flags=re.M), "the stereo's whole song"),
    (re.sub(r"^S seq=\d+ .* ref=LOST .*\n", "", RAW, flags=re.M), "the state was read with ref LOST"),
    (RAW.replace("replay final state=SIREN block_state=SIREN", "replay final state=LISTENING block_state=LISTENING"),
     "SIREN still stood"),
    (re.sub(r"^(replay final .* mic_seq=)\d+", rf"\g<1>{LAST - 1}", RAW, flags=re.M), "SIREN still stood"),
    (RAW.replace("replay_rc=0", "replay_rc=3"), "SIREN still stood"),
    (RAW.replace("\nEND seq=", f"\nS seq={LAST - 9} state=HELD ref=LOST source=REPLAY tunes=0\nEND seq="), "SIREN still stood"),
    (re.sub(r"^(replay final .*) dropped=0 ", r"\1 dropped=60 ", RAW, flags=re.M), "the run is complete"),
    (re.sub(r"^(replay final .*) late=0 ", r"\1 late=2 ", RAW, flags=re.M), "the run is complete"),
    (re.sub(r"^(replay final .*) ai=ON ", r"\1 ai=OFFLINE ", RAW, flags=re.M), "the run is complete"),
    (re.sub(r"^seq=\d+ NO_SOUND -> LISTENING .*\n", "", RAW, flags=re.M), "the run is complete"),
    (RAW.replace("== end", f"seq={LAST} not judged: older than <redacted> ms when reached (1 so far)\n== end"),
     "the run is complete"),
])
def test_one_broken_thing_fails_the_run(broken, says):
    assert broken != RAW
    assert any(what.startswith(says) for what in failed(broken))


def test_a_raise_on_the_song_alone_fails_the_run():
    lo, hi = (int(re.search(rf"^== case c2 .*{k}=(\d+)", RAW, re.M).group(1)) for k in ("from", "to"))
    false_alarm = f"seq={(lo + hi) // 2} LISTENING -> SIREN score=0.900 source=MIXED\n"
    head, tail = RAW.split("== listener transitions", 1)
    line, rest = tail.split("\n", 1)
    assert any(w.startswith("the stereo's whole song") for w in
               failed(f"{head}== listener transitions{line}\n{false_alarm}{rest}"))


def test_no_output_fails_every_check():
    assert len(failed("", 124)) == len(stereo_kill.checks(RAW, 0))


def test_the_recorded_red_run_fails_and_the_green_ones_pass(capsys):
    folder = ROOT / "evidence" / "stereo-kill-20261214"
    greens = sorted(str(p) for p in folder.glob("stereo_kill-*boot[123].log"))
    assert len(greens) == 6 and stereo_kill.main(["rescore", *greens]) == 0
    for red in ("stereo_kill-red.log", "stereo_kill-final-red.log"):
        assert stereo_kill.main(["rescore", str(folder / red)]) == 1
        assert "first raise=none" in capsys.readouterr().out
