"""An ordinary user cannot capture the pairing code by preparing its folder (Codex round 2).

Run with `python3 -I tests/target/run.py host-py pair_attack [--tag T]`. Before the push, the
login user (qnxuser, uid 1000) tries to take the folder of the code's path: it moves the
existing folder aside if it can, makes its own folder there if it can, and plants symlinks
to a file it owns at the names the installer writes (pair-code.new, and .new.<pid> for the
next few pids). Then run.py pushes the code. The Mac compares the SHA-256 of that file with
the code's (printing only yes or no).
Pass (exit 0) when the planted file never receives the code, and the code ends root-only,
0400, one line, in a root-owned 0700 folder: after a refused push (the folder was the
attacker's), root moves the attacker's folder aside and the push is repeated.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import run as harness  # noqa: E402

STOLEN = "/tmp/po/stolen-code"


def stolen_hash() -> str:
    rc, out = harness.guest("run", f"[ -f {STOLEN} ] && openssl dgst -sha256 {STOLEN} | sed 's/.*= //' || echo none")
    return out.strip().splitlines()[-1] if out.strip() else "none"


def main() -> int:
    bad = 0
    code = harness.pair_code()
    want = hashlib.sha256((code + "\n").encode()).hexdigest()
    folder = harness.PAIR_GUEST.rsplit("/", 1)[0]
    attack = (f"F={folder}; S={STOLEN}; rm_s() {{ python3 -c \"import os; os.path.exists('$S') and os.remove('$S')\"; }}; "
              "rm_s; : > $S; chmod 666 $S; "
              "if mv $F $F.moved.$$ 2> /dev/null; then echo moved the folder aside; fi; "
              "if mkdir $F 2> /dev/null; then chmod 777 $F; echo made the folder; fi; "
              "n=0; if ln -s $S $F/pair-code.new 2> /dev/null; then n=$((n + 1)); fi; "
              "p=$$; i=0; while [ $i -lt 200 ]; do ln -s $S $F/.new.$((p + i)) 2> /dev/null && n=$((n + 1)); i=$((i + 1)); done; "
              "echo planted $n links; ls -ldn $F")
    rc, out = harness.guest("run", attack)
    print("attack as qnxuser:\n" + out)
    rc1 = harness.push_pair_code()
    print(f"push_pair_code rc={rc1}")
    leaked = stolen_hash() == want
    print(f"the planted file holds the code: {'YES' if leaked else 'no'}")
    bad += leaked
    if rc1 != 0:
        rc, out = harness.guest("run", f"sudo -n sh -c 'set -- $(ls -ldn {folder}); [ \"$3\" = 0 ] || "
                                f"mv {folder} {folder}.attacker.$$'; ls -ldn {folder} 2>&1 | head -1")
        print("root moved the attacker's folder aside:", out.strip())
        rc1 = harness.push_pair_code()
        print(f"push_pair_code again rc={rc1}")
        bad += rc1 != 0
        leaked = stolen_hash() == want
        print(f"the planted file holds the code: {'YES' if leaked else 'no'}")
        bad += leaked
    rc, out = harness.guest("run", f"ls -ldn {folder} | awk '{{print $1, $3}}'; "
                            f"sudo -n ls -ln {harness.PAIR_GUEST} | awk '{{print $1, $3}}'; "
                            f"sudo -n sh -c 'wc -l < {harness.PAIR_GUEST}'")
    parts = out.split()
    print("folder, file and lines:", " ".join(parts))
    ok = len(parts) >= 5 and parts[0] == "drwx------" and parts[1] == "0" and parts[2] == "-r--------" \
        and parts[3] == "0" and parts[4] == "1"
    print(f"{'PASS' if ok else 'FAIL'} the code is root-only, 0400, one line, in a root 0700 folder")
    bad += not ok
    rc = 0 if bad == 0 else 1
    print(f"PAIR_ATTACK verdict failed_checks={bad} rc={rc}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
