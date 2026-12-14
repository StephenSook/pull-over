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

  1. The stereo plays alone for 42 s. Nothing may be raised.
  2. The stereo starts the song again and a recorded siren plays under it. SIREN must come up
     within 8 blocks of the siren's onset, with source MIXED.
  3. The stereo is killed (kill -9) at that SIREN, and its pid must be gone.
  4. The reference must show LOST and the warning must stay up to the clip's last block. The
     stereo's song stops with it, so from here the microphone holds the siren alone.

The two clips are made here from the data of steps 1, 1b, 2 and 3 in ml/README.md and must
match tests/target/prereg2_clips.sha256. With `no-siren` a silent clip of the same length
takes the siren's place, so step 2 must fail. Exit code 0 means every check passed.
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
TEST = ROOT / "tests" / "target"


def checks(raw: str, rc: int, blocks: dict[str, int]) -> list[tuple[str, bool, str]]:
    """(what, passed, what was seen) for the guest script's output. No output is a failure."""
    row = prereg2.score(raw, "normal", blocks)
    sec = prereg2.sections(raw)
    cut = prereg2.cut_info(sec.get("r2", ""))
    win = prereg2.replay_window(sec.get("r2", ""))
    onset = win[0] + prereg2.LEAD_BLOCKS if win else None
    trigger = int(cut["trigger"]) if cut["trigger"] else None
    raises = prereg2.raises_in(prereg2.transitions(sec.get("trans", "").splitlines()), *win) if win else []
    lead = raises[0] - onset if raises else None
    samples = prereg2.field(sec.get("c2", ""), r"^watch done samples=(\d+)")
    return [
        ("the run is complete: every process started, the load held, the listener logged its changes",
         rc == 0 and row["run_valid"] == "1", f"guest rc={rc} {row['invalid_why'] or 'ok'}"),
        ("the stereo's song alone raised nothing", row["c2_false_alarms"] == "0",
         f"false alarms={row['c2_false_alarms']} in {samples or 0} state readings"),
        ("SIREN came up on the siren under the song (source MIXED), 0 to 8 blocks after its onset",
         row["r2_up"] == "1" and lead is not None and 0 <= lead <= prereg2.K,
         f"first raise={'none' if lead is None else f'{lead} blocks after the onset'}"),
        ("the stereo was killed with SIREN up, and its pid is gone",
         trigger is not None and cut["kill_rc"] == "0" and cut["gone"] is not None,
         f"pid={cut['pid'] or 'none'} kill_rc={cut['kill_rc'] or 'none'} gone={'yes' if cut['gone'] else 'no'}"),
        ("the reference showed LOST after the kill", row["r2_ref_lost"] == "1", f"ref_lost={row['r2_ref_lost']}"),
        ("SIREN still stood after the kill, to the clip's last block",
         row["r2_dropped"] == "0" and row["r2_final"] == "SIREN",
         f"drops={row['r2_dropped']} state at the last block={row['r2_final']} "
         f"blocks after the kill={win[1] - trigger if win and trigger is not None else 'none'}"),
    ]


def main(argv: list[str]) -> int:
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
    blocks = {name: prereg2.clip_blocks(prereg2.CLIPDIR / name) for name in made}
    if argv:
        siren = prereg2.CLIPDIR / "silence.wav"
        prereg2.write(siren, bytes(2 * prereg2.BLOCK * blocks[SIREN]))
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
    bad = 0
    for what, ok, seen in checks(raw, rc, blocks):
        bad += not ok
        print(f"{'PASS' if ok else 'FAIL'} {what}: {seen}")
    counters = re.search(r"^COUNTERS_END \d+ (\d+) (\d+)", raw, re.M)
    print(f"reported: late blocks={counters.group(1) if counters else '?'} "
          f"dropped blocks={counters.group(2) if counters else '?'}")
    print(f"STEREO_KILL verdict failed_checks={bad} rc={1 if bad else 0}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
