"""The held-out negatives' scorer (tests/target/prereg_ml2.py score()) on a hand-made pass."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))

import prereg_ml2  # noqa: E402

PASS = """\
RUN cond=normal run=1
LISTENER listener pid=500 prio=69 refgate=1 ai=1
TR seq=1 INCONCLUSIVE -> LISTENING score=0 pattern=NONE ref=OK hint=0 source=NONE
LOAD_START 1
COUNTERS_START 10 0 0
TUNES case=a807730 songs1=1 pid=601
== case a807730 base=99 ai=ON
replay /tmp/po/prereg-ml2-abc/alarm-807730.wav source=REPLAY first_seq=100 blocks=150
event seq=100 state=INCONCLUSIVE pattern=none ref=OK source=REPLAY
replay final state=LISTENING block_state=LISTENING mic_seq=249 pattern=none ref=OK ai=ON source=REPLAY listener=500 mic=501 pullover=502 classifier=503 tunes=601 hints=0 blocks=150 late=0 dropped=0
replay verdict expect=- final=LISTENING rc=0
replay_rc=0
TUNES_END case=a807730 pid=601
TR seq=108 INCONCLUSIVE -> LISTENING score=0 pattern=NONE ref=OK hint=0 source=REPLAY
TR seq=180 LISTENING -> SIREN score=0.9 pattern=YELP ref=OK hint=0 source=REPLAY
TR seq=200 SIREN -> CLEARING score=0 pattern=NONE ref=OK hint=0 source=REPLAY
TR seq=205 CLEARING -> SIREN score=0.9 pattern=YELP ref=OK hint=0 source=REPLAY
TR seq=230 SIREN -> CLEARING score=0 pattern=NONE ref=OK hint=0 source=REPLAY
TR seq=240 CLEARING -> LISTENING score=0 pattern=NONE ref=OK hint=0 source=REPLAY
TUNES case=b807730 songs1=1 pid=602
== case b807730 base=299 ai=ON
replay /tmp/po/prereg-ml2-abc/alarm-807730.wav source=REPLAY+MIXED first_seq=300 blocks=150
event seq=300 state=INCONCLUSIVE pattern=none ref=OK source=MIXED
replay final state=LISTENING block_state=LISTENING mic_seq=449 pattern=none ref=OK ai=ON source=MIXED listener=500 mic=501 pullover=502 classifier=503 tunes=602 hints=0 blocks=150 late=0 dropped=0
replay verdict expect=- final=LISTENING rc=0
replay_rc=0
TUNES_END case=b807730 pid=602
TR seq=308 INCONCLUSIVE -> LISTENING score=0 pattern=NONE ref=OK hint=0 source=MIXED
TUNES case=a680073 songs1=1 pid=603
== case a680073 base=499 ai=ON
replay /tmp/po/prereg-ml2-abc/alarm-680073.wav source=REPLAY first_seq=500 blocks=100
event seq=500 state=INCONCLUSIVE pattern=none ref=OK source=REPLAY
replay final state=LISTENING block_state=LISTENING mic_seq=599 pattern=none ref=OK ai=ON source=REPLAY listener=500 mic=501 pullover=502 classifier=503 tunes=603 hints=0 blocks=100 late=0 dropped=0
replay verdict expect=- final=LISTENING rc=0
replay_rc=0
TUNES_END case=a680073 pid=603
TR seq=508 INCONCLUSIVE -> LISTENING score=0 pattern=NONE ref=OK hint=0 source=REPLAY
TR seq=520 LISTENING -> SIREN score=0.9 pattern=NONE ref=OK hint=0 source=REPLAY
TR seq=540 SIREN -> CLEARING score=0 pattern=NONE ref=OK hint=0 source=REPLAY
TUNES case=b680073 songs1=1 pid=604
== case b680073 base=699 ai=ON
replay /tmp/po/prereg-ml2-abc/alarm-680073.wav source=REPLAY+MIXED first_seq=700 blocks=100
event seq=700 state=INCONCLUSIVE pattern=none ref=OK source=MIXED
replay final state=LISTENING block_state=LISTENING mic_seq=799 pattern=none ref=OK ai=ON source=MIXED listener=500 mic=501 pullover=502 classifier=503 tunes=604 hints=0 blocks=100 late=0 dropped=0
replay verdict expect=- final=LISTENING rc=0
replay_rc=0
TUNES_END case=b680073 pid=604
TR seq=708 INCONCLUSIVE -> LISTENING score=0 pattern=NONE ref=OK hint=0 source=MIXED
LOAD_END 1
COUNTERS_END 900 0 0
== end
"""


GDIR = "/tmp/po/prereg-ml2-abc"
BLOCKS = {"807730": 150, "680073": 100}


def rows(raw: str, cond: str = "normal", rc: int = 0, gdir: str = GDIR,
         blocks: dict[str, int] | None = None) -> dict[str, dict[str, str]]:
    return {r["case"]: r for r in prereg_ml2.score(raw, cond, 1, rc, gdir, BLOCKS if blocks is None else blocks)}


def test_a_pass_counts_raises_inside_each_replay():
    r = rows(PASS)
    assert set(r) == {"a807730", "b807730", "a680073", "b680073"}
    assert all(x["valid"] == "1" for x in r.values()), r
    # a807730: CLEARING -> SIREN continues a warning, so only the first SIREN counts (prereg2's rule).
    assert r["a807730"]["false_alarms"] == "1"
    assert (r["b807730"]["false_alarms"], r["a680073"]["false_alarms"], r["b680073"]["false_alarms"]) == ("0", "1", "0")
    assert (r["a807730"]["kind"], r["a680073"]["kind"]) == ("car", "other")
    assert (r["a807730"]["situation"], r["b807730"]["situation"]) == ("a", "b")


def test_a_pass_wide_problem_makes_every_case_invalid():
    for raw, cond, rc in ((PASS.replace("COUNTERS_START", "TR_GAP\nCOUNTERS_START"), "normal", 0),
                          (PASS, "AI-off", 0), (PASS, "normal", 124),
                          (PASS.replace("LOAD_END 1", "LOAD_END 0"), "normal", 0),
                          (PASS.replace("== end\n", ""), "normal", 0),
                          (PASS.replace("RUN cond=normal run=1", "RUN cond=normal run=2"), "normal", 0)):
        r = rows(raw, cond, rc)
        assert r and all(x["valid"] == "0" and x["false_alarms"] == "err" for x in r.values()), (cond, rc)


def test_a_case_without_its_input_is_invalid():
    unmixed = PASS.replace("event seq=300 state=INCONCLUSIVE pattern=none ref=OK source=MIXED",
                           "event seq=300 state=INCONCLUSIVE pattern=none ref=OK source=REPLAY")
    assert rows(unmixed)["b807730"]["valid"] == "0"
    other_line = PASS.replace("TR seq=520 LISTENING -> SIREN score=0.9 pattern=NONE ref=OK hint=0 source=REPLAY",
                              "TR seq=520 LISTENING -> SIREN score=0.9 pattern=NONE ref=OK hint=0 source=LIVE")
    assert rows(other_line)["a680073"]["false_alarms"] == "err"
    wrong_clip = PASS.replace("/tmp/po/prereg-ml2-abc/alarm-807730.wav source=REPLAY ",
                              "/tmp/po/prereg-ml2-abc/alarm-575557.wav source=REPLAY ")
    assert rows(wrong_clip)["a807730"]["valid"] == "0"
    no_tunes = PASS.replace("TUNES case=b680073 songs1=1", "TUNES case=b680073 songs1=0")
    assert rows(no_tunes)["b680073"]["valid"] == "0"
    no_ai = PASS.replace("base=499 ai=ON", "base=499 ai=OFFLINE")
    assert rows(no_ai)["a680073"]["valid"] == "0"
    twice = PASS.replace("TUNES case=b680073", "== case a680073 base=650 ai=ON\nTUNES case=b680073")
    assert rows(twice)["a680073"]["valid"] == "0"


def test_a_case_needs_its_own_evidence():
    # No listener line at all: nothing inside any replay, so no case can count as zero false alarms.
    no_tr = "\n".join(line for line in PASS.splitlines() if not line.startswith("TR ")) + "\n"
    assert all(x["false_alarms"] == "err" for x in rows(no_tr).values())
    # A replay shorter than its clip (a truncated or stale clip), or from another folder.
    short = PASS.replace("first_seq=100 blocks=150", "first_seq=100 blocks=1")
    assert rows(short)["a807730"]["valid"] == "0"
    assert all(x["valid"] == "0" for x in rows(PASS, gdir="/tmp/po/prereg-ml2-old").values())
    assert all(x["valid"] == "0" for x in rows(PASS, blocks={}).values())
    # An event outside its own replay window.
    outside = PASS.replace("event seq=500 state=INCONCLUSIVE", "event seq=400 state=INCONCLUSIVE")
    assert rows(outside)["a680073"]["valid"] == "0"
    # The stereo that started the case was gone (or another one) at its end.
    died = PASS.replace("source=MIXED listener=500 mic=501 pullover=502 classifier=503 tunes=602",
                        "source=MIXED listener=500 mic=501 pullover=502 classifier=503 tunes=0")
    assert rows(died)["b807730"]["valid"] == "0"
    unmixed_end = PASS.replace("ai=ON source=MIXED listener=500 mic=501 pullover=502 classifier=503 tunes=604",
                               "ai=ON source=REPLAY listener=500 mic=501 pullover=502 classifier=503 tunes=604")
    assert rows(unmixed_end)["b680073"]["valid"] == "0"


def test_the_plan_comes_from_the_manifest():
    ids = sorted(r["freesound_id"] for r in prereg_ml2.heldout())
    assert len(ids) == 13
    assert prereg_ml2.planned() == [f"{s}{i}" for i in ids for s in "ab"]
    assert prereg_ml2.pins_match_manifest() is None
    # A pass with every planned case valid is complete; one missing case or one invalid case is not.
    good = [{"cond": c, "run": str(k), "case": n, "valid": "1"} for c, k in prereg_ml2.PLAN for n in prereg_ml2.planned()]
    assert prereg_ml2.verdict(good)[0] == 0
    assert prereg_ml2.verdict(good[1:])[0] == 1
    assert prereg_ml2.verdict([dict(good[0], valid="0")] + good[1:])[0] == 1
    assert prereg_ml2.verdict([])[0] == 1


def test_the_stereo_must_last_the_case_and_gate_off_reads_it_from_the_guest():
    # The stereo replaced during the case: invalid.
    r = rows(PASS.replace("TUNES_END case=a807730 pid=601", "TUNES_END case=a807730 pid=699"))
    assert r["a807730"]["valid"] == "0" and "did not last" in r["a807730"]["why"]
    r = rows(PASS.replace("TUNES_END case=a807730 pid=601\n", ""))
    assert r["a807730"]["valid"] == "0"
    # REFGATE=0: the listener names no stereo (tunes=0, ref NONE); the guest's own pid check stands in.
    off = (PASS.replace("refgate=1", "refgate=0").replace("ref=OK", "ref=NONE")
           .replace("RUN cond=normal", "RUN cond=REFGATE=0"))
    off = re.sub(r"(replay final .*?) tunes=\d+ ", r"\1 tunes=0 ", off)
    r = rows(off, cond="REFGATE=0")
    assert all(v["valid"] == "1" for v in r.values()), {k: v["why"] for k, v in r.items()}
    # With the gate on, a listener that names no stereo is still invalid.
    r = rows(re.sub(r"(replay final .*?) tunes=\d+ ", r"\1 tunes=0 ", PASS))
    assert all(v["valid"] == "0" for v in r.values())
