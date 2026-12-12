"""The console half of a Pull Over film take (docs: ~/dev/qnx-films/SHOTLIST.md, PO-T1, T3, T4, T5).

Each step's command is printed as `$ <command>`, then run on the QNX guest's serial console
through tools/guest.py, and its output printed. Holds between steps are part of the list.
film_take_po.py runs this inside macOS `script -r`, so the console pane is a real recording
of this process's terminal. State ages are redacted from the output (run.py's redact); the
guest login, the password and the pairing code never reach this process.

  python3 -I tests/target/po_film_steps.py po-t1|po-t3|po-t4|po-t4b|po-t5|po-link <marks-file>

Writes one JSON line per step start to <marks-file> (Mac wall clock; private).
Exit 0 when every command's guest exit status was 0.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import run as harness  # noqa: E402

P = "/proc/boot/pullctl"
CLIP = "/tmp/po/clips/under-music.wav"  # a held-out siren 6 dB under one of our songs (REPLAY)
STACK = "mic listener pullover bridge classifier tunes pogate"
# PO-T5: counted case r2's clip (pinned in tests/target/prereg2_clips.sha256, pushed from .private/prereg2/)
# and its length in microphone blocks, as prereg2_run.sh passes it to the cut helper.
LONG = "/tmp/po/prereg2/siren-long.wav"
LONG_BLOCKS = 173

STEPS: dict[str, list[tuple]] = {
    # The whole stack under its SLM instance, one row per process with its priority.
    "po-t3": [
        ("cmd", "sudo -n pidin -p mic -F '%a %b %N %U %p' | head -1; "
                f"for n in {STACK}; do sudo -n pidin -p $n -F '%a %b %N %U %p' | tail -n +2; done", "pidin stack"),
        ("hold", 3.0),
    ],
    # The spine: the stereo's song into the cabin path, a recorded siren, the stereo killed,
    # the same siren again.
    "po-t1": [
        ("cmd", "uname -a", "uname"),
        ("cmd", "sudo -n pidin -p listener -F '%a %b %N %U %p'", "pidin listener"),
        ("cmd", f"sudo -n {P} source none --mix", "source none --mix"),
        ("hold", 6.0),
        ("cmd", f"sudo -n {P} replay {CLIP}", "replay 1"),
        # The clip over, the cabin hears the stereo again (as the wow run does), so it is the
        # kill that takes the sound away.
        ("cmd", f"sudo -n {P} source none --mix", "source none --mix again"),
        ("hold", 4.0),
        ("cmd", "t=$(sudo -n pidin -p tunes -F '%a' | grep -v pid | head -1 | tr -d ' '); echo tunes=$t; "
                "sudo -n kill -9 $t", "kill tunes"),
        ("cmd", "sudo -n pidin -p tunes", "pidin tunes"),
        ("hold", 4.0),
        ("cmd", f"sudo -n {P} replay {CLIP}", "replay 2"),
        ("hold", 3.0),
    ],
    # PO-T2's link shot, from a cold boot (the boot's own stereo running): the phone's link is
    # cut (by the phone lane, on the Mac) while the dash keeps warning. The stereo's song into
    # the cabin path, then the clip looped so the warning lasts while the link is cut.
    # (Starting tunes again by hand, as the first try did, left two of them and the reference
    # LOST: po-link-20261211T094334Z.)
    "po-link": [
        ("cmd", f"sudo -n {P} source none --mix", "source none --mix"),
        ("hold", 4.0),
        ("cmd", f"sudo -n {P} source wav {CLIP} --loop", "clip looped"),
        ("hold", 25.0),  # the phone lane cuts its relay about 3 s after SIREN, for about 10 s
        ("cmd", f"sudo -n {P} source none --mix", "loop stopped"),
        ("hold", 3.0),
    ],
    # PO-T4 with the AI check kept down: SLM restarts a killed classifier at once (po-t4's
    # first take, po-t4-20261211T095012Z, had it back before the clip), so our SLM instance is
    # paused (SIGSTOP) for the shot and continued after it, when it restarts the classifier.
    "po-t4b": [
        ("cmd", "s=$(sudo -n pidin -p slm arguments | grep slm-po | awk '{print $1}'); echo slm-po=$s; "
                "sudo -n kill -STOP $s", "pause our SLM"),
        ("cmd", "c=$(sudo -n pidin -p classifier -F '%a' | grep -v pid | head -1 | tr -d ' '); "
                "echo classifier=$c; sudo -n kill -9 $c", "kill classifier"),
        ("hold", 4.0),
        ("cmd", f"sudo -n {P} replay {CLIP}", "replay"),
        ("hold", 3.0),
        ("cmd", "s=$(sudo -n pidin -p slm arguments | grep slm-po | awk '{print $1}'); sudo -n kill -CONT $s; "
                "sleep 2; sudo -n pidin -p classifier -F '%a %b %N %U %p'", "continue our SLM"),
        ("hold", 3.0),
    ],
    # The AI check killed; SLM restarts it (the first PO-T4 take).
    "po-t4": [
        ("cmd", "c=$(sudo -n pidin -p classifier -F '%a' | grep -v pid | head -1 | tr -d ' '); "
                "echo classifier=$c; sudo -n kill -9 $c", "kill classifier"),
        ("hold", 4.0),
        ("cmd", f"sudo -n {P} replay {CLIP}", "replay"),
        ("hold", 3.0),
    ],
    # The stereo killed during an active warning (research/private/films/PO-CAPTURE.md, Step 3):
    # counted case r2's commands (tests/target/prereg2_run.sh) on the boot image's own stereo,
    # its own SLM instance and its own songs. The long siren under the stereo's song; the cut
    # helper kills the stereo pid that status names at the first SIREN with the song MIXED in,
    # and prints each change of state, reference, source and stereo pid as it happens.
    "po-t5": [
        ("cmd", "uname -a", "uname"),
        ("cmd", "sudo -n pidin -p tunes -F '%a %b %N %U %p'", "pidin tunes"),
        ("cmd", f"sudo -n {P} source none --mix", "source none --mix"),
        ("hold", 5.0),
        ("stream", [f"b=$({P} status | sed -n 's/.* mic_seq=\\([0-9]*\\) .*/\\1/p')",
                    f"sudo -n {P} replay {LONG} --mix > /tmp/po/log/film-r2.log 2>&1 &",
                    f"python3 /tmp/po/tests/prereg2_cut.py {P} siren 0 $b {LONG_BLOCKS}",
                    "wait"], "siren, stereo killed"),
        ("cmd", "sudo -n pidin -p tunes", "pidin tunes after"),
        ("hold", 3.0),
    ],
}


def guest_module():
    """tools/guest.py as a module, for live output (its `run` returns only when a command ends)."""
    spec = importlib.util.spec_from_file_location("po_guest", ROOT / "tools" / "guest.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def stream(cmds: list[str], timeout: float = 180) -> int:
    """Shows each command as its own `$` line, runs them as one guest command (so the shell
    variable and the background job carry between them), and prints each output line as the
    console prints it. Same console lock, login and redaction as the `cmd` steps."""
    for c in cmds:
        print(f"$ {c}", flush=True)
    g = guest_module()
    g.load_local_env()
    sock = os.environ.get("QNX_GUEST_SOCK")
    if not sock:
        print("no socket: set QNX_GUEST_SOCK in .private/guest.env", file=sys.stderr, flush=True)
        return 2
    try:
        rc, _ = g.run(sock, join(cmds), timeout,
                      on_line=lambda ln: print(harness.redact(ln).rstrip(), flush=True))
    except g.HarnessError as e:
        print(f"stream: {e}", file=sys.stderr, flush=True)
        return 2
    if rc != 0:
        print(f"stream: guest exit status {rc}", file=sys.stderr, flush=True)
    return rc


def join(cmds: list[str]) -> str:
    """One shell line: `;` between commands, but none after a command sent to the background
    (`a &; b` is a syntax error, and the whole line, its begin marker too, would never run)."""
    line = ""
    for c in cmds:
        line += c + (" " if c.rstrip().endswith("&") else "; ")
    return line.rstrip("; ").rstrip()


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in STEPS:
        print(__doc__)
        return 2
    marks = Path(argv[1])
    bad = 0
    with marks.open("a") as m:
        for step in STEPS[argv[0]]:
            if step[0] == "hold":
                time.sleep(step[1])
                continue
            if step[0] == "stream":
                m.write(json.dumps({"name": step[2], "t": round(time.time(), 3)}) + "\n")
                m.flush()
                bad += stream(step[1]) != 0
                continue
            _, cmd, name = step
            m.write(json.dumps({"name": name, "t": round(time.time(), 3)}) + "\n")
            m.flush()
            print(f"$ {cmd}", flush=True)
            p = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "guest.py"), "run", "--", cmd],
                               cwd=ROOT, capture_output=True, text=True, timeout=120)
            out = harness.redact(p.stdout + p.stderr).rstrip("\n")
            if out:
                print(out, flush=True)
            bad += p.returncode != 0
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
