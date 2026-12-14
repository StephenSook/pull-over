"""The MIXED-path set's scorer (tests/target/prereg_ml.py score()) on a hand-made pass."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))

import prereg_ml  # noqa: E402

PASS = """\
RUN cond=normal run=1
LISTENER listener pid=500 prio=69 refgate=1 ai=1
TR seq=1 INCONCLUSIVE -> LISTENING score=0 pattern=NONE ref=OK hint=0 source=NONE
LOAD_START 1
COUNTERS_START 10 0 0
TUNES case=m01_s01_15 songs1=1 pid=601
== case m01_s01_15 base=99 ai=ON clip=siren-s01-15dBFS.wav
replay /tmp/po/prereg-ml/siren-s01-15dBFS.wav source=REPLAY+MIXED first_seq=100 blocks=79
event seq=100 state=INCONCLUSIVE pattern=none ref=OK source=MIXED
replay verdict expect=- final=SIREN rc=0
replay_rc=0
TR seq=108 INCONCLUSIVE -> LISTENING score=0 pattern=NONE ref=OK hint=0 source=MIXED
TR seq=135 LISTENING -> SIREN score=0.9 pattern=YELP ref=OK hint=0 source=MIXED
TR no block for <redacted> ms: SIREN -> NO_SOUND
TUNES case=n01_s01_21 songs1=1 pid=602
== case n01_s01_21 base=199 ai=ON clip=siren-s01-21dBFS.wav
replay /tmp/po/prereg-ml/siren-s01-21dBFS.wav source=REPLAY+MIXED first_seq=200 blocks=79
event seq=200 state=INCONCLUSIVE pattern=none ref=OK source=MIXED
replay verdict expect=- final=LISTENING rc=0
replay_rc=0
TR seq=208 INCONCLUSIVE -> LISTENING score=0 pattern=NONE ref=OK hint=0 source=MIXED
TR seq=215 LISTENING -> SIREN score=0.9 pattern=NONE ref=OK hint=0 source=MIXED
TR seq=230 SIREN -> CLEARING score=0 pattern=NONE ref=OK hint=0 source=MIXED
TUNES case=watch_n01 songs1=1 pid=603
== case watch_n01 source_rc=0 ai=ON from=300
watch_rc=0
watch done samples=600 read_failures=0 siren_raises=1
watch_lines_mixed=3
== case watch_n01 to=900
TR seq=310 LISTENING -> SIREN score=0.9 pattern=NONE ref=OK hint=0 source=MIXED
LOAD_END 1
COUNTERS_END 900 0 0
== end
"""


def test_a_pass_scores_hits_early_raises_and_songs_alone():
    rows = {r["case"]: r for r in prereg_ml.score(PASS, "normal")}
    assert (rows["m01_s01_15"]["hit"], rows["m01_s01_15"]["lead"]) == ("1", "3")
    # n01: a raise 17 blocks before the onset is an early raise (a false alarm), not a hit.
    assert (rows["n01_s01_21"]["hit"], rows["n01_s01_21"]["early"], rows["n01_s01_21"]["level"]) == ("0", "1", "-21dBFS")
    assert rows["watch_n01"]["false_alarms"] == "1"


def test_lost_listener_lines_or_wrong_settings_make_every_case_invalid():
    for raw, cond in ((PASS.replace("COUNTERS_START", "TR_GAP\nCOUNTERS_START"), "normal"), (PASS, "AI-off")):
        rows = prereg_ml.score(raw, cond)
        assert rows and all(r["valid"] == "0" for r in rows)


def test_cases_without_their_inputs_are_invalid():
    def case(raw, name):
        return {r["case"]: r for r in prereg_ml.score(raw, "normal")}[name]

    unmixed = PASS.replace("event seq=100 state=INCONCLUSIVE pattern=none ref=OK source=MIXED",
                           "event seq=100 state=INCONCLUSIVE pattern=none ref=OK source=REPLAY")
    assert case(unmixed, "m01_s01_15")["valid"] == "0"
    raw_tr = PASS.replace("TR seq=135 LISTENING -> SIREN score=0.9 pattern=YELP ref=OK hint=0 source=MIXED",
                          "TR seq=135 LISTENING -> SIREN score=0.9 pattern=YELP ref=OK hint=0 source=REPLAY")
    assert case(raw_tr, "m01_s01_15")["hit"] == "err"
    no_ai = PASS.replace("base=99 ai=ON", "base=99 ai=OFFLINE")
    assert case(no_ai, "m01_s01_15")["valid"] == "0"
    short = PASS.replace("== case watch_n01 to=900", "== case watch_n01 to=301")
    assert case(short, "watch_n01")["false_alarms"] == "err"
    wrong_clip = PASS.replace("/tmp/po/prereg-ml/siren-s01-15dBFS.wav", "/tmp/po/prereg-ml/siren-s01-15.wav")
    assert case(wrong_clip, "m01_s01_15")["valid"] == "0"


def test_a_failed_guest_run_or_missing_counters_invalidate_the_pass():
    for raw, rc in ((PASS, 124), (PASS.replace("COUNTERS_END 900 0 0", ""), 0)):
        rows = prereg_ml.score(raw, "normal", rc=rc)
        assert sorted(r["case"] for r in rows) == ["m01_s01_15", "n01_s01_21", "watch_n01"]
        assert all(r["valid"] == "0" for r in rows)


def test_finish_requires_every_planned_case_once_and_valid(tmp_path):
    import csv

    with (ROOT / "evidence/prereg-2026-12-11-ml/mixed/runs.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert prereg_ml.finish(tmp_path, rows, []) == 0
    for bad in (rows[:-1], rows + rows[:1], [dict(rows[0], valid="0")] + rows[1:]):
        assert prereg_ml.finish(tmp_path, bad, []) == 1


def test_rescore_rejects_complete_but_invalid_passes(tmp_path):
    raw = (ROOT / "evidence/prereg-2026-12-11-ml/mixed/raw.log").read_text()
    (tmp_path / "raw.log").write_text(raw.replace("LOAD_END 1", "LOAD_END 0"))
    assert prereg_ml.rescore(tmp_path) == 1
