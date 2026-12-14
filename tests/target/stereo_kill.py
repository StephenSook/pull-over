"""The stereo is killed while its own song hides a siren, and the warning stays up: one short run.

  python3 -I tests/target/run.py push                    first, for the programs and scripts
  python3 -I tests/target/run.py host-py stereo_kill [--tag T]
  python3 -I tests/target/run.py host-py stereo_kill --tag T --args no-siren   the red run

This is case c2 and then case r2 of the counted runs (tests/target/prereg2_run.sh, condition
"normal"), once, on the same two clips: the same guest script kills the stereo
(tests/target/prereg2_cut.py) and the same code scores it (tests/target/prereg2.py). It stops
the stack the boot image started, and starts its own from /tmp/po/bin. All sound is recorded:
the stereo plays the first 40 s of our own song, and the microphone process adds that song to
its input in software (source MIXED).

  1. The stereo plays alone for 42 s, longer than its song. Nothing may be raised.
  2. The stereo starts the song again and a recorded siren plays under it. SIREN must come up
     within 8 blocks of the siren's onset, with source MIXED.
  3. The stereo is killed (kill -9) at that SIREN, and its pid must be gone.
  4. The state must be read with ref LOST, and the warning must stay up until the clip's last
     block is judged SIREN. The stereo's song stops with it, so from here the microphone holds
     the siren alone.

The two clips are made here from the data of steps 1, 1b, 2 and 3 in ml/README.md and must
match tests/target/prereg2_clips.sha256. With `no-siren` a silent clip of the same length
takes the siren's place, so step 2 must fail. Exit code 0 means every check passed.

  python3 -I tests/target/stereo_kill.py rescore <log> ...   score recorded runs again (no guest)
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import prereg2  # noqa: E402

SONG, SIREN = "song40.wav", "siren-long.wav"
BLOCKS = {SONG: 625, SIREN: 173}  # the pinned clips' lengths in 64 ms blocks
TEST = ROOT / "tests" / "target"


def number(text: str, pattern: str) -> int | None:
    found = prereg2.field(text, pattern)
    return int(found) if found is not None else None


def checks(raw: str, rc: int) -> list[tuple[str, bool, str]]:
    """(what, passed, what was seen) for the guest script's output. No output is a failure, and
    so is a reading that is not there: nothing is taken from the absence of a line."""
    row = prereg2.score(raw, "normal", BLOCKS)
    sec = prereg2.sections(raw)
    song, kill, log = sec.get("c2", ""), sec.get("r2", ""), sec.get("trans", "")
    cut = prereg2.cut_info(kill)
    trigger = int(cut["trigger"]) if cut["trigger"] else None
    win = prereg2.replay_window(kill)
    last = win[1] if win else None
    raises = prereg2.raises_in(prereg2.transitions(log.splitlines()), *win) if win else []
    lead = raises[0] - win[0] - prereg2.LEAD_BLOCKS if raises else None
    # The listener numbers the lines it logs, so a lost line shows as a gap.
    numbered = [int(n) for n in re.findall(r"\bline=(\d+)$", log, re.M)]
    complete = bool(numbered) and numbered == list(range(1, len(numbered) + 1))
    lo, hi = number(song, r"from=(\d+)"), number(song, r"to=(\d+)")
    watched = hi - lo if lo is not None and hi is not None else 0
    watch = re.search(r"^watch done samples=(\d+) read_failures=(\d+) siren_raises=(\d+)", song, re.M)
    final = re.search(r"^replay final .*?\bblock_state=(\S+) .*?\bmic_seq=(\d+) .*?\bref=(\S+)", kill, re.M)
    replay_rc = number(kill, r"^replay_rc=(\d+)")
    # Counted from the listener's start to the clip's last block, so they cover the song too.
    counts = re.search(r"^replay final .*?\bai=(\S+) .*?\bclassifier=(\d+) .*?\blate=(\d+) dropped=(\d+)", kill, re.M)
    whole = counts is not None and counts.group(1) == "ON" and int(counts.group(2)) > 0 and counts.group(3, 4) == ("0", "0")
    after = [(int(n), state) for n, state in re.findall(r"^S seq=(\d+) state=(\S+)", kill, re.M)]
    broke = [f"{state} at {n}" for n, state in after if trigger is not None and last is not None
             and trigger <= n < last and state not in ("SIREN", "CLEARING")]
    skipped = [int(n) for n in re.findall(r"^seq=(\d+) not judged", log, re.M)]
    lost = [n for n in cut["lost_seqs"] if trigger is not None and last is not None and trigger < n <= last]
    return [
        ("the run is complete: every process started, the AI check ran, the load held, no block was late or dropped, "
         "and no line of the listener's log is missing",
         rc == 0 and row["run_valid"] == "1" and complete and not skipped and whole,
         f"guest rc={rc} {row['invalid_why'] or 'ok'}, listener lines={len(numbered)}, blocks not judged={len(skipped)}, "
         + (f"ai={counts.group(1)} late={counts.group(3)} dropped={counts.group(4)}" if counts else "no counters")),
        ("the stereo's whole song alone raised nothing, in the listener's log and in the state",
         row["c2_false_alarms"] == "0" and watch is not None and watch.group(2) == "0" and watch.group(3) == "0"
         and watched >= BLOCKS[SONG],
         f"raises in the log={row['c2_false_alarms']}, in {watch.group(1) if watch else 0} state readings="
         f"{watch.group(3) if watch else '?'}, blocks watched={watched} (the song is {BLOCKS[SONG]})"),
        ("SIREN came up on the siren under the song (source MIXED), 0 to 8 blocks after its onset",
         row["r2_up"] == "1" and lead is not None and 0 <= lead <= prereg2.K,
         f"first raise={'none' if lead is None else f'{lead} blocks after the onset'}"),
        ("the stereo was killed with SIREN up, and its pid is gone",
         trigger is not None and cut["kill_rc"] == "0" and cut["gone"] is not None,
         f"pid={cut['pid'] or 'none'} kill_rc={cut['kill_rc'] or 'none'} gone={'yes' if cut['gone'] else 'no'}"),
        ("the state was read with ref LOST after the kill", bool(lost) and final is not None and final.group(3) == "LOST",
         f"readings with ref LOST={len(lost)}, ref at the last block={final.group(3) if final else 'none'}"),
        ("SIREN still stood after the kill, and the clip's last block was judged SIREN",
         row["r2_dropped"] == "0" and not broke and row["r2_final"] == "SIREN" and replay_rc == 0 and final is not None
         and final.group(1) == "SIREN" and int(final.group(2)) == last,
         f"drops={row['r2_dropped']}, other states read={', '.join(broke) or 'none'}, "
         f"{final.group(1) if final else 'nothing'} judged at block "
         f"{final.group(2) if final else 'none'} (the clip ends at {last}), replay_rc={replay_rc}, "
         f"blocks after the kill={last - trigger if last and trigger is not None else 'none'}"),
    ]


def report(raw: str, rc: int) -> int:
    bad = 0
    for what, ok, seen in checks(raw, rc):
        bad += not ok
        print(f"{'PASS' if ok else 'FAIL'} {what}: {seen}")
    print(f"STEREO_KILL verdict failed_checks={bad} rc={1 if bad else 0}")
    return 1 if bad else 0


def rescore(logs: list[str]) -> int:
    """Scores recorded runs again from their own output. Needs no guest."""
    bad = 0
    for name in logs:
        text = Path(name).read_text(encoding="utf-8")
        m = re.search(r"^RUN cond=.*?(?=^== checks)", text, re.M | re.S)
        print(f"== {name}")
        bad += report(m.group(0) if m else "", number(text, r"\bguest rc=(\d+)") if m else 1)
    return 1 if bad else 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["rescore"] and len(argv) > 1:
        return rescore(argv[1:])
    if argv not in ([], ["no-siren"]):
        print(__doc__)
        return 2
    try:
        made = prereg2.make([SONG, SIREN])
    except FileNotFoundError as e:
        print(f"stereo_kill: no {Path(e.filename).name}: do steps 1, 1b, 2 and 3 of ml/README.md first")
        return 2
    pins = prereg2.pins()
    for name, digest in made.items():
        print(f"clip {name} sha256 {digest}")
        if digest != pins[name]:
            print(f"stereo_kill: {name} differs from tests/target/prereg2_clips.sha256")
            return 2
    siren = prereg2.CLIPDIR / SIREN
    if argv:
        siren = prereg2.CLIPDIR / "silence.wav"
        prereg2.write(siren, bytes(2 * prereg2.BLOCK * BLOCKS[SIREN]))
        print(f"RED RUN: silence plays in place of {SIREN}, sha256 {hashlib.sha256(siren.read_bytes()).hexdigest()}")
    rc, out = prereg2.harness.guest("run", "mkdir -p /tmp/po/tests /tmp/po/prereg2; echo ok")
    items = [(TEST / name, f"/tmp/po/tests/{name}") for name in prereg2.SCRIPTS]
    items += [(prereg2.CLIPDIR / SONG, f"/tmp/po/prereg2/{SONG}"), (siren, f"/tmp/po/prereg2/{SIREN}")]
    for src, dst in items:
        rc, out = prereg2.harness.guest("push", str(src), dst)
        if rc != 0:
            print(f"stereo_kill: push of {src.name} failed rc={rc}\n{out}")
            return 2
    rc, raw = prereg2.harness.guest("run", "--timeout", "600", "sh /tmp/po/tests/prereg2_run.sh normal 1 'c2 r2'",
                                    timeout=600)
    print(raw)
    print("\n== checks")
    counters = re.search(r"^COUNTERS_END \d+ (\d+) (\d+)", raw, re.M)
    print(f"reported: late blocks={counters.group(1) if counters else '?'} "
          f"dropped blocks={counters.group(2) if counters else '?'}")
    return report(raw, rc)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
