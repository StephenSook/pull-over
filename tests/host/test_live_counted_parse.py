"""The live condition's log parser (tests/target/live_counted.py parse()) on the check lines live.py writes."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))

import live_counted  # noqa: E402

LOG = """\
# rc: 1
PASS pullctl doctor exits 0 (the alert stack is up under our SLM instance): rc=0
PASS the state stream answers (GET /state on the bridge): 4 objects
PASS tunes plays the song to the Mac speaker (sink connected)
PASS pullctl source gate --live is accepted (rc=0): rc=0
PASS the stream shows source LIVE and a live judgment: seq=10 state=LISTENING
PASS the stream kept coming while listening (at least one object every 2 s): 26 objects
FAIL no SIREN raised while no siren was played (false alarms): 5 raised at seq [11, 14, 25, 30, 32]
PASS every siren play ran (ffmpeg rc=0): rc=0
PASS SIREN raised with source LIVE while the siren played: first at seq 37
PASS the input was live just before the stop (source LIVE, not NO_SOUND): seq=64 state=LISTENING
PASS the stream shows NO_SOUND when the live input stops, and stays there: first seq=66
our counters over the run (listener): blocks=506 late=0 dropped=0
PASS blocks advanced on the live input (counters read before and after)
PASS this run's sender was the one connected (accepted the guest's QEMU) and sent frames: frames=1739
PASS the stereo reached the speaker (sink player exit status 0)
VERDICT FAIL (1 failed checks)
"""


def test_a_run_whose_prerequisites_passed_is_valid_with_its_outcomes():
    row = live_counted.parse(LOG, "music")
    assert row["valid"] == "1", row["invalid_why"]
    assert (row["false_alarms"], row["hit"], row["nosound_after_stop"]) == ("5", "1", "1")
    assert (row["blocks"], row["late"], row["dropped"]) == ("506", "0", "0")


def test_missing_completion_or_outcome_makes_the_run_invalid():
    for prefix in ("# rc:", "VERDICT ", "PASS the stream shows NO_SOUND", "our counters over the run",
                   "FAIL no SIREN", "PASS SIREN raised"):
        log = "\n".join(line for line in LOG.splitlines() if not line.startswith(prefix))
        assert live_counted.parse(log, "music")["valid"] == "0", prefix


def test_measured_miss_and_failed_stop_are_still_results():
    log = LOG.replace("PASS SIREN raised", "FAIL SIREN raised")
    log = log.replace("PASS the stream shows NO_SOUND", "FAIL the stream shows NO_SOUND")
    row = live_counted.parse(log.replace("1 failed checks", "3 failed checks"), "music")
    assert (row["valid"], row["hit"], row["nosound_after_stop"]) == ("1", "0", "0")


def test_each_missing_prerequisite_makes_the_run_invalid():
    for line, why in (("PASS this run's sender", "sender"), ("PASS every siren play", "siren-play"),
                      ("PASS the stereo reached", "stereo"), ("PASS the input was live", "live-before-stop")):
        row = live_counted.parse(LOG.replace(line, line.replace("PASS", "FAIL")), "music")
        assert row["valid"] == "0" and why in row["invalid_why"], (line, row["invalid_why"])


def test_a_room_run_does_not_need_the_stereo_line():
    log = LOG.replace("PASS the stereo reached the speaker (sink player exit status 0)\n", "")
    assert live_counted.parse(log, "room")["valid"] == "1"


SHA = {n: f"{i:x}" * 64 for i, n in enumerate(live_counted.STACK, start=1)}
BOOT_TUNES, SONG = "e" * 64, "f" * 64
OUT = "evidence/x/live"
WANT = {"bins": dict(SHA), "files": {live_counted.BOOT_TUNES: BOOT_TUNES, live_counted.GUEST_SONG: SONG},
        "commit": "abc1234"}


def amended(tag: str = "music-2", music: str = "late-drive_take1.wav") -> str:
    lines = [f"# commit: abc1234 (code under test clean)",
             f"# run: python3 -I tests/target/live.py --tag {tag} --music {music} --siren-plays 3 "
             f"--listen-seconds 20 --outdir {OUT}"]
    lines += [f"running {n} /tmp/po/bin/{n}" for n in live_counted.STACK]
    lines += [f"/tmp/po/bin/{n} {d}" for n, d in SHA.items()]
    lines += [f"{live_counted.BOOT_TUNES} {BOOT_TUNES}", f"{live_counted.GUEST_SONG} {SONG}",
              "PASS tunes loaded the song (songs=1)",
              "PASS the sink received the song (seconds of sound above -50 dBFS at least the listening time): 41 of 41 s"]
    return LOG + "\n".join(lines) + "\n"


def test_under_a_later_amendment_the_run_must_show_its_own_build_commit_and_arguments():
    assert live_counted.parse(amended(), "music", WANT, "music-2", OUT)["valid"] == "1"
    log = amended()
    for old, new, why in (
            (f"/tmp/po/bin/listener {SHA['listener']}", f"/tmp/po/bin/listener {'0' * 64}", "listener-binary"),
            ("running pogate /tmp/po/bin/pogate", "running pogate /proc/boot/pogate", "pogate-binary"),
            ("running bridge /tmp/po/bin/bridge\n", "", "bridge-binary"),
            ("# commit: abc1234", "# commit: 9999999", "commit"),
            ("--tag music-2", "--tag music-1", "run-arguments"),
            ("--siren-plays 3 --listen-seconds 20", "--siren-plays 1 --listen-seconds 2", "run-arguments"),
            (f"{live_counted.GUEST_SONG} {SONG}", f"{live_counted.GUEST_SONG} {'0' * 64}", "file"),
            (f"{live_counted.BOOT_TUNES} {BOOT_TUNES}", f"{live_counted.BOOT_TUNES} {'0' * 64}", "file"),
            ("PASS tunes loaded the song", "FAIL tunes loaded the song", "song-loaded"),
            ("PASS the sink received the song", "FAIL the sink received the song", "sink-sound"),
            ("PASS tunes plays the song", "FAIL tunes plays the song", "song-start")):
        row = live_counted.parse(log.replace(old, new), "music", WANT, "music-2", OUT)
        assert row["valid"] == "0" and why in row["invalid_why"], (old, row["invalid_why"])
    # A second listener from elsewhere is refused too.
    row = live_counted.parse(log + "running listener /proc/boot/listener\n", "music", WANT, "music-2", OUT)
    assert row["valid"] == "0" and "listener-binary" in row["invalid_why"]
    # A header naming only some programs, or no commit, makes every run invalid.
    for partial in ({**WANT, "bins": {"listener": SHA["listener"]}}, {**WANT, "commit": ""}):
        assert "header" in live_counted.parse(log, "music", partial, "music-2", OUT)["invalid_why"]
    # A room run needs neither the song nor the stereo lines.
    room = amended("room-3", "none").replace("PASS the stereo reached the speaker (sink player exit status 0)\n", "")
    room = "\n".join(line for line in room.splitlines() if "song" not in line and live_counted.GUEST_SONG not in line)
    assert live_counted.parse(room + "\n", "room", WANT, "room-3", OUT)["valid"] == "1"
    # An earlier batch (no header) is read as before.
    assert live_counted.parse(LOG, "music")["valid"] == "1"


def test_a_rescore_needs_the_header_and_every_log(tmp_path):
    assert live_counted.rescore(str(tmp_path)) == 2
    (tmp_path / "live-header.txt").write_text(
        "# commit: abc1234; built\n" + "".join(f"# running {n} /tmp/po/bin/{n} sha256 {d}\n" for n, d in SHA.items()))
    assert live_counted.rescore(str(tmp_path)) == 1
    assert live_counted.wanted(tmp_path)["commit"] == "abc1234"


def test_the_header_the_harness_writes_is_the_one_it_reads(tmp_path):
    (tmp_path / "live-header.txt").write_text("\n".join(
        ["# live counted runs under x (committed y)", "# commit: abc1234; built"]
        + live_counted.pin_lines(SHA, BOOT_TUNES, SONG)) + "\n")
    assert live_counted.wanted(tmp_path) == WANT
    # Every run present and valid exits 0; an empty log, like a missing one, exits 1.
    for cabin, music in live_counted.SETS:
        for k in range(1, live_counted.RUNS + 1):
            text = amended(f"{cabin}-{k}", music).replace(f"--outdir {OUT}", f"--outdir {tmp_path}")
            if cabin == "room":
                text = text.replace("PASS the stereo reached the speaker (sink player exit status 0)\n", "")
                text = "\n".join(line for line in text.splitlines()
                                  if "song" not in line and live_counted.GUEST_SONG not in line) + "\n"
            (tmp_path / f"live-{cabin}-{k}.log").write_text(text)
    assert live_counted.rescore(str(tmp_path)) == 0
    (tmp_path / "live-music-3.log").write_text("")
    assert live_counted.rescore(str(tmp_path)) == 1
