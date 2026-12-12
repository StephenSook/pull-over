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
"""


def test_a_run_whose_prerequisites_passed_is_valid_with_its_outcomes():
    row = live_counted.parse(LOG, "music")
    assert row["valid"] == "1", row["invalid_why"]
    assert (row["false_alarms"], row["hit"], row["nosound_after_stop"]) == ("5", "1", "1")
    assert (row["blocks"], row["late"], row["dropped"]) == ("506", "0", "0")


def test_each_missing_prerequisite_makes_the_run_invalid():
    for line, why in (("PASS this run's sender", "sender"), ("PASS every siren play", "siren-play"),
                      ("PASS the stereo reached", "stereo"), ("PASS the input was live", "live-before-stop")):
        row = live_counted.parse(LOG.replace(line, line.replace("PASS", "FAIL")), "music")
        assert row["valid"] == "0" and why in row["invalid_why"], (line, row["invalid_why"])


def test_a_room_run_does_not_need_the_stereo_line():
    log = LOG.replace("PASS the stereo reached the speaker (sink player exit status 0)\n", "")
    assert live_counted.parse(log, "room")["valid"] == "1"


L = "a" * 64
C = "b" * 64
BINARIES = f"""\
running listener /tmp/po/bin/listener
running classifier /tmp/po/bin/classifier
/proc/boot/listener {'c' * 64}
/tmp/po/bin/listener {L}
/tmp/po/bin/classifier {C}
"""


def test_under_a_later_amendment_the_run_must_show_the_built_binaries_running():
    want = {"listener": L, "classifier": C}
    assert live_counted.parse(LOG + BINARIES, "music", want)["valid"] == "1"
    for old, new, why in ((f"/tmp/po/bin/listener {L}", f"/tmp/po/bin/listener {'d' * 64}", "listener-binary"),
                          ("running classifier /tmp/po/bin/classifier", "running classifier /proc/boot/classifier",
                           "classifier-binary"),
                          ("running listener /tmp/po/bin/listener\n", "", "listener-binary")):
        row = live_counted.parse(LOG + BINARIES.replace(old, new), "music", want)
        assert row["valid"] == "0" and why in row["invalid_why"], (old, row["invalid_why"])
    # A second listener from elsewhere is refused too.
    row = live_counted.parse(LOG + BINARIES + "running listener /proc/boot/listener\n", "music", want)
    assert row["valid"] == "0" and "listener-binary" in row["invalid_why"]
    # Without an amendment header nothing about binaries is required.
    assert live_counted.parse(LOG, "music")["valid"] == "1"
