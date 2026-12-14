"""Lane PO-ML3's scorers (tests/target/prereg_ml3.py) on hand-made passes, and its merge rule."""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))

import prereg_ml3  # noqa: E402

GDIR = "/tmp/po/ml3-alarms-abc"
SDIR = "/tmp/po/ml3-sirens-abc"


def test_inputs_prefer_this_checkout_independently(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(sys, "path", sys.path.copy())
    old = tmp_path / "dev/pull-over"
    local = tmp_path / "clone"
    script = local / "tests/target/prereg_ml3.py"
    script.parent.mkdir(parents=True)
    script.write_bytes(Path(prereg_ml3.__file__).read_bytes())
    paths = {"RAW": "ml/data/raw/alarm-ml3", "SONG": "ml/data/clean/own-music/late-drive_take1.wav",
             "OLD_ML": ".private/prereg-ml", "OLD_P2": ".private/prereg2"}
    for root in (old, local):
        for name, path in paths.items():
            if name == "SONG":
                (root / path).parent.mkdir(parents=True)
                (root / path).touch()
            else:
                (root / path).mkdir(parents=True)
        inputs = runpy.run_path(str(script))
        for name, path in paths.items():
            assert inputs[name] == root / path


def case(name: str, clip: str, gdir: str, first: int, blocks: int, src: str, pid: int, trs: list[str]) -> str:
    mixed = src == "MIXED"
    return "\n".join([
        f"TUNES case={name} songs1=1 pid={pid}",
        f"== case {name} base={first - 1} ai=ON",
        f"replay {gdir}/{clip} source={'REPLAY+MIXED' if mixed else 'REPLAY'} first_seq={first} blocks={blocks}",
        f"event seq={first} state=INCONCLUSIVE pattern=none ref=OK source={src}",
        f"replay final state=LISTENING block_state=LISTENING mic_seq={first + blocks - 1} pattern=none ref=OK ai=ON "
        f"source={src} listener=500 mic=501 pullover=502 classifier=503 tunes={pid} hints=0 blocks={blocks} late=0 dropped=0",
        "replay verdict expect=- final=LISTENING rc=0",
        "replay_rc=0",
        f"TUNES_END case={name} pid={pid}",
        *trs,
    ])


def tr(seq: int, a: str, b: str, src: str) -> str:
    return f"TR seq={seq} {a} -> {b} score=0.9 pattern=NONE ref=OK hint=0 source={src}"


def wrap(mode: str, body: str, cond: str = "normal") -> str:
    return "\n".join([
        f"RUN cond={cond} run=1 mode={mode}",
        "LISTENER listener pid=500 prio=69 refgate=1 ai=1",
        "LOAD_START 1",
        "COUNTERS_START 10 0 0",
        body,
        "LOAD_END 1",
        "COUNTERS_END 900 0 0",
        "== end",
    ]) + "\n"


ALARMS = wrap("alarms", "\n".join([
    case("a111", "alarm-111.wav", GDIR, 100, 150, "REPLAY", 601,
         [tr(108, "INCONCLUSIVE", "LISTENING", "REPLAY"), tr(180, "LISTENING", "SIREN", "REPLAY"),
          tr(200, "SIREN", "CLEARING", "REPLAY"), tr(205, "CLEARING", "SIREN", "REPLAY"),
          tr(230, "SIREN", "CLEARING", "REPLAY"), tr(240, "CLEARING", "LISTENING", "REPLAY")]),
    case("b111", "alarm-111.wav", GDIR, 300, 150, "MIXED", 602, [tr(308, "INCONCLUSIVE", "LISTENING", "MIXED")]),
    case("a222", "alarm-222.wav", GDIR, 500, 100, "REPLAY", 603,
         [tr(508, "INCONCLUSIVE", "LISTENING", "REPLAY"), tr(520, "LISTENING", "SIREN", "REPLAY"),
          tr(540, "SIREN", "CLEARING", "REPLAY"), tr(560, "CLEARING", "LISTENING", "REPLAY"),
          tr(570, "LISTENING", "SIREN", "REPLAY")]),
    case("b222", "alarm-222.wav", GDIR, 700, 100, "MIXED", 604, [tr(708, "INCONCLUSIVE", "LISTENING", "MIXED")]),
]))

ALONE = wrap("alone", "\n".join([
    case("a_s9_15", "siren-s9-15dBFS.wav", SDIR, 100, 80, "REPLAY", 601,
         [tr(108, "INCONCLUSIVE", "LISTENING", "REPLAY"), tr(137, "LISTENING", "SIREN", "REPLAY")]),
    case("a_s9_21", "siren-s9-21dBFS.wav", SDIR, 300, 80, "REPLAY", 602,
         [tr(308, "INCONCLUSIVE", "LISTENING", "REPLAY"), tr(345, "LISTENING", "SIREN", "REPLAY")]),
]))

BLOCKS = {"alarm-111.wav": 150, "alarm-222.wav": 100, "siren-s9-15dBFS.wav": 80, "siren-s9-21dBFS.wav": 80}
GDIRS = {"alarms": GDIR, "sirens": SDIR}


@pytest.fixture(autouse=True)
def fake_manifest(monkeypatch):
    monkeypatch.setattr(prereg_ml3, "manifest", lambda: [
        {"freesound_id": "111", "kind": "car"}, {"freesound_id": "222", "kind": "other"},
        {"freesound_id": "9", "kind": "siren"}])


def rows(raw: str, set_name: str, cond: str = "normal", rc: int = 0, blocks=None) -> dict[str, dict]:
    got = prereg_ml3.score_pass(set_name, cond, 1, rc, raw, GDIRS, BLOCKS if blocks is None else blocks)
    return {r["case"]: r for r in got}


def test_alarm_raises_are_counted_inside_each_replay():
    r = rows(ALARMS, "alarms")
    assert set(r) == {"a111", "b111", "a222", "b222"}
    assert all(x["valid"] == "1" for x in r.values())
    # 180 and 205 (CLEARING -> SIREN is a hold, not a raise) give 1; 520 and 570 give 2.
    assert (r["a111"]["false_alarms"], r["b111"]["false_alarms"]) == ("1", "0")
    assert (r["a222"]["false_alarms"], r["b222"]["false_alarms"]) == ("2", "0")
    assert (r["a111"]["kind"], r["a222"]["kind"], r["b111"]["situation"]) == ("car", "other", "b")


def test_siren_alone_hit_is_a_raise_0_to_8_blocks_after_block_32():
    r = rows(ALONE, "alone")
    # onset 100 + 32 = 132: a raise at 137 is a hit; 300 + 32 = 332: a raise at 345 is 13 late, a miss.
    assert (r["a_s9_15"]["hit"], r["a_s9_15"]["lead"]) == ("1", "5")
    assert (r["a_s9_21"]["hit"], r["a_s9_21"]["level"]) == ("0", "21")


def test_a_wrong_condition_or_a_failed_guest_makes_every_case_err():
    for raw, cond, rc in ((ALARMS, "AI-off", 0), (ALARMS, "normal", 1), (ALARMS.replace("LOAD_END 1", "LOAD_END 0"), "normal", 0)):
        r = rows(raw, "alarms", cond, rc)
        assert r and all(x["valid"] == "0" and x["false_alarms"] == "err" for x in r.values())


def test_a_case_of_another_length_or_another_clip_is_err():
    r = rows(ALARMS, "alarms", blocks={**BLOCKS, "alarm-111.wav": 151})
    assert r["a111"]["valid"] == "0" and r["a222"]["valid"] == "1"
    r = rows(ALARMS.replace(f"{GDIR}/alarm-222.wav", f"{GDIR}/alarm-111.wav", 1), "alarms")
    assert r["a222"]["valid"] == "0" and "pinned clip" in r["a222"]["why"]


def test_a_listener_line_of_another_source_inside_the_case_is_err():
    r = rows(ALARMS.replace(tr(180, "LISTENING", "SIREN", "REPLAY"), tr(180, "LISTENING", "SIREN", "MIXED")), "alarms")
    assert r["a111"]["valid"] == "0" and r["b111"]["valid"] == "1"


def test_software_rows_are_err_when_the_case_is_err(monkeypatch):
    base = {"run_valid": "1", "c1_hit": "1", "c1_near": "0", "c1_early": "0", "c1_lead": "3",
            "c3_hit": "err", "c3_near": "err", "c3_early": "err", "c3_lead": "err",
            "c2_false_alarms": "0", "ca_false_alarms": "2", "cb_false_alarms": "err"}
    monkeypatch.setattr(prereg_ml3.prereg2, "score_block", lambda *a, **k: dict(base))
    r = {x["case"]: x for x in prereg_ml3.score_software("", "normal", 1, 0, {})}
    assert (r["c1"]["valid"], r["c3"]["valid"], r["ca"]["valid"], r["cb"]["valid"]) == ("1", "0", "1", "0")


def full_rows(alarm_fa: dict[str, int], hits: dict[str, int], songs: dict[str, int]) -> list[dict]:
    """One valid row per planned case of both builds: alarm false alarms, siren hits and song
    false alarms spread over the planned cases."""
    monkey = []
    for build in prereg_ml3.BUILDS:
        left = {"fa": alarm_fa[build], "hit": hits[build], "song": songs[build]}
        for set_name, cond, k in prereg_ml3.PLAN:
            for name in prereg_ml3.expected(set_name):
                r = {"build": build, "set": set_name, "cond": cond, "run": str(k), "case": name, "valid": "1"}
                if set_name == "alarms":
                    r.update(situation=name[0], kind="car", false_alarms=str(min(1, left["fa"])))
                    left["fa"] -= int(r["false_alarms"])
                elif name.startswith("watch_"):
                    r.update(situation="watch", song=name[6:], false_alarms=str(min(1, left["song"])))
                    left["song"] -= int(r["false_alarms"])
                elif set_name == "software" and name in ("c2", "ca", "cb"):
                    r.update(situation="negative", false_alarms="0")
                else:
                    r.update(situation="alone" if set_name in ("alone",) or name == "c1" else "mixed", hit="1")
                monkey.append(r)
    return monkey


@pytest.fixture
def small_plan(monkeypatch):
    monkeypatch.setattr(prereg_ml3, "alarms", lambda: [{"freesound_id": "111", "kind": "car"},
                                                       {"freesound_id": "222", "kind": "other"}])
    monkeypatch.setattr(prereg_ml3, "onsets", lambda: [{"freesound_id": "9", "onset_s": "1.0"}])
    monkeypatch.setattr(prereg_ml3, "pins", lambda kind: {"siren-s9-15dBFS.wav": "x", "siren-s9-21dBFS.wav": "x"})
    monkeypatch.setattr(prereg_ml3.prereg_ml, "pins", lambda: {"siren-s1-15dBFS.wav": "x"})


def test_merge_rule_passes_only_on_strictly_fewer_alarm_false_alarms(small_plan):
    code, lines = prereg_ml3.verdict(full_rows({"b3": 3, "ml3": 2}, {"b3": 0, "ml3": 0}, {"b3": 1, "ml3": 1}))
    assert code == 0, lines
    code, lines = prereg_ml3.verdict(full_rows({"b3": 3, "ml3": 3}, {"b3": 0, "ml3": 0}, {"b3": 1, "ml3": 1}))
    assert code == 1 and any("NO  new alarms" in x for x in lines)


def test_merge_rule_fails_on_more_song_raises_or_fewer_hits_or_a_missing_case(small_plan):
    rows = full_rows({"b3": 3, "ml3": 2}, {"b3": 0, "ml3": 0}, {"b3": 0, "ml3": 1})
    assert prereg_ml3.verdict(rows)[0] == 1
    rows = full_rows({"b3": 3, "ml3": 2}, {"b3": 0, "ml3": 0}, {"b3": 0, "ml3": 0})
    miss = next(r for r in rows if r["build"] == "ml3" and r["set"] == "sirens" and r.get("hit") == "1")
    miss["hit"] = "0"
    assert prereg_ml3.verdict(rows)[0] == 1
    rows = full_rows({"b3": 3, "ml3": 2}, {"b3": 0, "ml3": 0}, {"b3": 0, "ml3": 0})
    assert prereg_ml3.verdict(rows)[0] == 0
    assert prereg_ml3.verdict(rows[:-1])[0] == 1
    rows[0]["valid"] = "0"
    assert prereg_ml3.verdict(rows)[0] == 1
