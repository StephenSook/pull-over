"""A refused secret install never sends the secret over the serial line (Codex round 3).

Run with `python3 -I tests/target/run.py host-py pair_refuse [--tag T]`. The login user
(qnxuser, uid 1000) makes its own folder /tmp/po-evil (mode 0755). tools/guest.py put-secret
is asked to install a throwaway 8-letter test code (made here, never the real pairing code)
at /tmp/po-evil/code. The privileged helper refuses that folder (exit 3) and reads nothing.
Wanted: rc 3, and the test code nowhere in what the guest sent back on the serial line
(QEMU's serial log, serial-boot.log, read from before the request to after it). The old
put-secret sent the line as soon as the login shell printed its marker, before the helper
had checked the folder; a refused helper left it for the login shell, which echoed it and
ran it as a command. Prints only yes or no, never the code.
"""
from __future__ import annotations

import os
import secrets
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import run as harness  # noqa: E402

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ"


def serial_log() -> Path:
    env = (ROOT / ".private" / "guest.env").read_text()
    sock = next(line.split("=", 1)[1].strip().strip('"') for line in env.splitlines()
                if line.startswith("export QNX_GUEST_SOCK="))
    return Path(sock).parent / "serial-boot.log"


def main() -> int:
    bad = 0
    log = serial_log()
    code = "".join(secrets.choice(ALPHABET) for _ in range(8))
    stage = ROOT / ".private" / "pair-refuse.tmp"
    fd = os.open(stage, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(code + "\n")
    rc, out = harness.guest("run", "mkdir -m 755 /tmp/po-evil && ls -ldn /tmp/po-evil | awk '{print $1, $3}'")
    print("attacker folder: " + out.strip().splitlines()[-1] if out.strip() else "attacker folder: (none)")
    start = log.stat().st_size
    try:
        p = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "guest.py"), "put-secret", str(stage),
                            "/tmp/po-evil/code"], capture_output=True, text=True, timeout=120)
        prc = p.returncode
    finally:
        os.remove(stage)
    harness.guest("run", "sleep 2; stty echo; echo settled")
    with open(log, "rb") as f:
        f.seek(start)
        seen = f.read().decode("latin-1")
    leaked = code in seen
    print(f"put-secret rc={prc} (want 3: the folder belongs to uid 1000)")
    print("the test code in the serial log after the request: " + ("yes" if leaked else "no"))
    bad += prc != 3
    bad += leaked
    harness.guest("run", "sudo -n python3 -c \"import shutil; shutil.rmtree('/tmp/po-evil')\"; echo removed")
    print(f"PAIR_REFUSE verdict rc={1 if bad else 0}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
