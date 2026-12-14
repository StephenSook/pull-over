"""The amended counted runs' scorer (tests/target/prereg2.py score()) on hand-made raw records."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))

import prereg2  # noqa: E402

GOOD = """\
RUN cond=normal run=1
LISTENER listener pid=500 prio=69 set_fifo=0 uid=1001 chid=1 fixed_priority=1 refgate=1 ai=1
LOAD_START 1
COUNTERS_START 10 1 0
TUNES case=c1 songs1=1 pid=601
== case c1 base=999 ai=ON
replay /tmp/po/prereg2/siren-lead.wav source=REPLAY first_seq=1000 blocks=79
event seq=1000 state=INCONCLUSIVE pattern=none ref=OK source=REPLAY
event seq=1034 state=SIREN pattern=yelp ref=OK source=REPLAY
replay final state=SIREN block_state=SIREN mic_seq=0 pattern=none ref=OK ai=ON source=REPLAY
replay verdict expect=- final=SIREN rc=0
replay_rc=0
TUNES case=c2 songs1=1 pid=602
== case c2 source_rc=0 from=1100
watch_rc=0
watch done samples=700 read_failures=0 siren_raises=0
watch_lines_mixed=2
== case c2 to=1760
TUNES case=c3 songs1=1 pid=603
== case c3 base=1799 ai=ON
replay /tmp/po/prereg2/siren-lead.wav source=REPLAY+MIXED first_seq=1800 blocks=79
event seq=1800 state=INCONCLUSIVE pattern=none ref=OK source=MIXED
event seq=1837 state=SIREN pattern=yelp ref=OK source=MIXED
replay final state=SIREN block_state=SIREN mic_seq=0 pattern=none ref=OK ai=ON source=MIXED
replay verdict expect=- final=SIREN rc=0
replay_rc=0
TUNES case=r1 songs1=1 pid=604
== case r1 base=1899
replay /tmp/po/prereg2/baked.wav source=REPLAY first_seq=1900 blocks=79
event seq=1900 state=INCONCLUSIVE pattern=none ref=OK source=REPLAY
event seq=1945 state=SIREN pattern=wail ref=LOST source=REPLAY
replay final state=SIREN block_state=SIREN mic_seq=0 pattern=none ref=OK ai=ON source=REPLAY
replay verdict expect=- final=SIREN rc=0
replay_rc=0
S seq=1910 state=LISTENING ref=OK source=REPLAY tunes=604
TRIGGER seq=1916
KILL pid=604 rc=0
S seq=1918 state=LISTENING ref=LOST source=REPLAY tunes=0
GONE seq=1918
END seq=1984 state=SIREN ref=LOST
TUNES case=r2 songs1=1 pid=605
== case r2 base=1999
replay /tmp/po/prereg2/siren-long.wav source=REPLAY+MIXED first_seq=2000 blocks=173
event seq=2000 state=INCONCLUSIVE pattern=none ref=OK source=MIXED
event seq=2038 state=SIREN pattern=yelp ref=OK source=MIXED
replay final state=SIREN block_state=SIREN mic_seq=0 pattern=none ref=OK ai=ON source=REPLAY
replay verdict expect=- final=SIREN rc=0
replay_rc=0
S seq=2040 state=SIREN ref=OK source=MIXED tunes=605
TRIGGER seq=2040
KILL pid=605 rc=0
S seq=2042 state=SIREN ref=LOST source=REPLAY tunes=0
GONE seq=2042
END seq=2176 state=NO_SOUND ref=LOST
TUNES case=ca songs1=1 pid=606
== case ca base=2199 ai=ON
replay /tmp/po/prereg2/car-alarm-a.wav source=REPLAY first_seq=2200 blocks=92
event seq=2200 state=INCONCLUSIVE pattern=none ref=OK source=REPLAY
replay final state=LISTENING block_state=LISTENING mic_seq=0 pattern=none ref=OK ai=ON source=REPLAY
replay verdict expect=- final=LISTENING rc=0
replay_rc=0
== case cb base=2299 ai=ON
replay /tmp/po/prereg2/car-alarm-b.wav source=REPLAY first_seq=2300 blocks=719
event seq=2300 state=INCONCLUSIVE pattern=none ref=OK source=REPLAY
replay final state=NO_SOUND block_state=NO_SOUND mic_seq=0 pattern=none ref=OK ai=ON source=REPLAY
replay verdict expect=- final=NO_SOUND rc=3
replay_rc=3
LOAD_END 1
COUNTERS_END 2100 3 0
== listener transitions pid=500
seq=1008 INCONCLUSIVE -> LISTENING score=0 pattern=NONE ref=OK hint=0 source=REPLAY
seq=1034 LISTENING -> SIREN score=0.9 pattern=NONE ref=OK hint=0 source=REPLAY
no block for <redacted> ms: SIREN -> NO_SOUND
stereo (tunes) pid=601 died: reference LOST, detection continues on the raw microphone
seq=1108 INCONCLUSIVE -> LISTENING score=0 pattern=NONE ref=OK hint=0 source=MIXED
seq=1808 INCONCLUSIVE -> LISTENING score=0 pattern=NONE ref=OK hint=0 source=MIXED
seq=1837 LISTENING -> SIREN score=0.9 pattern=YELP ref=OK hint=0 source=MIXED
seq=1908 INCONCLUSIVE -> LISTENING score=0 pattern=NONE ref=OK hint=0 source=REPLAY
stereo (tunes) pid=604 died: reference LOST, detection continues on the raw microphone
seq=1945 LISTENING -> SIREN score=0.9 pattern=WAIL ref=LOST hint=1 source=REPLAY
no block for <redacted> ms: SIREN -> NO_SOUND
seq=2008 INCONCLUSIVE -> LISTENING score=0 pattern=NONE ref=OK hint=0 source=MIXED
seq=2038 LISTENING -> SIREN score=0.9 pattern=YELP ref=OK hint=0 source=MIXED
stereo (tunes) pid=605 died: reference LOST, detection continues on the raw microphone
no block for <redacted> ms: SIREN -> NO_SOUND
seq=2208 INCONCLUSIVE -> LISTENING score=0 pattern=NONE ref=OK hint=0 source=REPLAY
seq=2308 INCONCLUSIVE -> LISTENING score=0 pattern=NONE ref=OK hint=0 source=REPLAY
== end
"""


def test_a_good_run_scores_every_case():
    row = prereg2.score(GOOD, "normal")
    assert row["run_valid"] == "1", row["invalid_why"]
    assert (row["c1_hit"], row["c1_lead"], row["c1_early"]) == ("1", "2", "0")
    assert row["c2_false_alarms"] == "0"
    assert (row["c3_hit"], row["c3_lead"]) == ("1", "5")
    # r1: raised 13 blocks after the onset (1945 - 1932): a miss, with ref LOST after the cut.
    assert (row["r1_hit"], row["r1_lead"], row["r1_ref_lost"]) == ("0", "13", "1")
    assert (row["r2_up"], row["r2_kill_at"], row["r2_ref_lost"]) == ("1", "8", "1")
    # The "no block" change after r2's last block is the clip ending, not a drop.
    assert (row["r2_dropped"], row["r2_final"]) == ("0", "SIREN")
    assert (row["ca_false_alarms"], row["cb_false_alarms"]) == ("0", "0")
    assert (row["blocks"], row["late"], row["dropped"]) == ("2090", "2", "0")


def test_c2_needs_a_mixed_judgment_after_the_start_and_through_the_end():
    for end in (1099, 1100, 1107):
        raw = GOOD.replace("case c2 to=1760", f"case c2 to={end}")
        assert prereg2.score(raw, "normal")["c2_false_alarms"] == "err"
    for change in ("seq=1100", "seq=1761"):
        assert prereg2.score(GOOD.replace("seq=1108", change), "normal")["c2_false_alarms"] == "err"
    for change in ("NO_SOUND", "INCONCLUSIVE"):
        raw = GOOD.replace("seq=1108 INCONCLUSIVE -> LISTENING", f"seq=1108 LISTENING -> {change}")
        assert prereg2.score(raw, "normal")["c2_false_alarms"] == "err"
    raw = GOOD.replace("source=MIXED\nseq=1808", "source=REPLAY\nseq=1808")
    assert prereg2.score(raw, "normal")["c2_false_alarms"] == "err"
    raw = GOOD.replace("seq=1108 INCONCLUSIVE -> LISTENING", "seq=1760 LISTENING -> SIREN")
    assert prereg2.score(raw, "normal")["c2_false_alarms"] == "1"


def test_a_drop_inside_the_clip_after_the_cut_is_counted():
    raw = GOOD.replace(
        "stereo (tunes) pid=605 died: reference LOST, detection continues on the raw microphone\n",
        "stereo (tunes) pid=605 died: reference LOST, detection continues on the raw microphone\n"
        "seq=2100 SIREN -> CLEARING score=0 pattern=NONE ref=LOST hint=0 source=REPLAY\n"
        "seq=2116 CLEARING -> LISTENING score=0 pattern=NONE ref=LOST hint=0 source=REPLAY\n")
    row = prereg2.score(raw, "normal")
    assert (row["r2_dropped"], row["r2_final"]) == ("1", "LISTENING")


def test_wrong_listener_settings_make_every_case_err():
    row = prereg2.score(GOOD, "AI-off")
    assert row["run_valid"] == "0" and "listener settings" in row["invalid_why"]
    assert {row[f] for fs in prereg2.CASES.values() for f in fs} == {"err"}


def test_a_song_case_without_the_song_mixed_in_is_err():
    raw = GOOD.replace("event seq=1837 state=SIREN pattern=yelp ref=OK source=MIXED",
                       "event seq=1837 state=SIREN pattern=yelp ref=OK source=REPLAY")
    raw = raw.replace("event seq=1800 state=INCONCLUSIVE pattern=none ref=OK source=MIXED",
                      "event seq=1800 state=INCONCLUSIVE pattern=none ref=OK source=REPLAY")
    assert prereg2.score(raw, "normal")["c3_hit"] == "err"


def test_a_cut_after_the_onset_makes_r1_err():
    raw = GOOD.replace("TRIGGER seq=1916", "TRIGGER seq=1940")
    assert prereg2.score(raw, "normal")["r1_hit"] == "err"


def test_an_early_raise_and_a_later_hit_are_both_counted():
    raw = GOOD.replace(
        "seq=1034 LISTENING -> SIREN score=0.9 pattern=NONE ref=OK hint=0 source=REPLAY\n",
        "seq=1010 LISTENING -> SIREN score=0.9 pattern=NONE ref=OK hint=0 source=REPLAY\n"
        "seq=1020 SIREN -> CLEARING score=0 pattern=NONE ref=OK hint=0 source=REPLAY\n"
        "seq=1030 CLEARING -> LISTENING score=0 pattern=NONE ref=OK hint=0 source=REPLAY\n"
        "seq=1034 LISTENING -> SIREN score=0.9 pattern=NONE ref=OK hint=0 source=REPLAY\n")
    row = prereg2.score(raw, "normal")
    assert (row["c1_hit"], row["c1_early"]) == ("1", "1")


def test_a_raise_from_clearing_is_not_a_new_raise():
    raw = GOOD.replace(
        "seq=2208 INCONCLUSIVE -> LISTENING",
        "seq=2210 CLEARING -> SIREN score=0.9 pattern=NONE ref=OK hint=0 source=REPLAY\n"
        "seq=2220 LISTENING -> SIREN score=0.9 pattern=NONE ref=OK hint=0 source=REPLAY\n"
        "seq=2208 INCONCLUSIVE -> LISTENING")
    assert prereg2.score(raw, "normal")["ca_false_alarms"] == "1"


def test_missing_counters_or_load_make_the_run_invalid():
    assert prereg2.score(GOOD.replace("LOAD_END 1", "LOAD_END 0"), "normal")["run_valid"] == "0"
    row = prereg2.score(GOOD.replace("COUNTERS_END 2100 3 0", "COUNTERS_END "), "normal")
    assert row["run_valid"] == "0" and row["blocks"] == "err"


def test_an_incomplete_run_is_a_row_of_errors():
    row = prereg2.score_block("normal", 1, 124, GOOD.split("== listener transitions")[0])
    assert row["run_valid"] == "0" and row["invalid_why"] == "incomplete run" and row["guest_rc"] == "124"


def test_a_guest_failure_or_a_wrong_clip_is_never_a_result():
    row = prereg2.score_block("normal", 1, 1, GOOD.replace("RUN cond=normal run=1", "RUN cond=normal run=1"))
    assert row["run_valid"] == "0" and row["invalid_why"] == "guest rc 1"
    assert prereg2.score_block("normal", 1, 0, GOOD)["run_valid"] == "1"
    # A case that played another clip than its own has no result.
    row = prereg2.score(GOOD.replace("replay /tmp/po/prereg2/car-alarm-b.wav", "replay /tmp/po/prereg2/car-alarm-a.wav"),
                        "normal")
    assert row["cb_false_alarms"] == "err" and row["ca_false_alarms"] == "0"


def test_the_verdict_needs_every_planned_run_once_with_every_case():
    good = {f: "0" for fs in prereg2.CASES.values() for f in fs} | {"run_valid": "1"}
    rows = [dict(good, cond=c, run=str(k)) for c in prereg2.CONDITIONS for k in range(1, prereg2.RUNS + 1)]
    assert prereg2.verdict(rows)[0] == 0
    assert prereg2.verdict(rows[:-1])[0] == 1
    assert prereg2.verdict(rows + rows[-1:])[0] == 1
    assert prereg2.verdict([dict(rows[0], c1_hit="err")] + rows[1:])[0] == 1
    assert prereg2.verdict([dict(rows[0], run_valid="0")] + rows[1:])[0] == 1


def test_a_replay_of_another_length_or_with_another_source_inside_is_no_result():
    blocks = {"siren-lead.wav": 79, "baked.wav": 79, "siren-long.wav": 173, "car-alarm-a.wav": 92,
              "car-alarm-b.wav": 719}
    assert prereg2.score(GOOD, "normal", blocks)["run_valid"] == "1"
    row = prereg2.score(GOOD, "normal", dict(blocks, **{"siren-lead.wav": 80}))
    assert row["c1_hit"] == "err" and row["c3_hit"] == "err" and row["ca_false_alarms"] == "0"
    # A mixed case whose listener changes inside it are not all MIXED has no result.
    raw = GOOD.replace("seq=1837 LISTENING -> SIREN score=0.9 pattern=YELP ref=OK hint=0 source=MIXED",
                       "seq=1837 LISTENING -> SIREN score=0.9 pattern=YELP ref=OK hint=0 source=REPLAY")
    assert prereg2.score(raw, "normal")["c3_hit"] == "err"


def test_the_replay_must_end_on_its_source_and_show_listener_lines():
    assert prereg2.score(GOOD, "normal")["c3_hit"] == "1"
    # The replay's last line shows another source: no result.
    raw = GOOD.replace("replay final state=SIREN block_state=SIREN mic_seq=0 pattern=none ref=OK ai=ON source=MIXED",
                       "replay final state=SIREN block_state=SIREN mic_seq=0 pattern=none ref=OK ai=ON source=REPLAY", 1)
    assert prereg2.score(raw, "normal")["c3_hit"] == "err"
    # No listener line inside the replay is no evidence, never a miss.
    raw = "\n".join(line for line in GOOD.splitlines()
                    if not (line.startswith("seq=18") and "source=MIXED" in line))
    assert prereg2.score(raw, "normal")["c3_hit"] == "err"


def test_a_batch_without_clip_lengths_is_rescored_only_as_legacy(tmp_path):
    (tmp_path / "raw.log").write_text("===== normal run 1 rc=0\n" + GOOD)
    assert prereg2.rescore(tmp_path) == 2
    assert prereg2.rescore(tmp_path, legacy=True) == 1


def test_complete_legacy_batch_passes(tmp_path):
    runs = []
    for cond in prereg2.CONDITIONS:
        gate, ai = prereg2.SETTINGS[cond]
        for k in range(1, prereg2.RUNS + 1):
            raw = GOOD.replace("RUN cond=normal run=1", f"RUN cond={cond} run={k}")
            raw = raw.replace("refgate=1 ai=1", f"refgate={gate} ai={ai}")
            if ai == "0":
                raw = raw.replace("ai=ON", "ai=OFF")
            runs.append(f"===== {cond} run {k} rc=0\n{raw}")
    (tmp_path / "raw.log").write_text("".join(runs))
    assert prereg2.rescore(tmp_path, legacy=True) == 0
