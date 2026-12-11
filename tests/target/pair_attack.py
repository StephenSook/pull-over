"""An ordinary user cannot capture the pairing code by preparing its folder (Codex round 2).

Run with `python3 -I tests/target/run.py host-py pair_attack [--tag T]`. Before the push, the
login user (qnxuser, uid 1000) tries to take the folder of the code's path (root first moves
an existing folder aside, as on a fresh guest): it moves the
existing folder aside if it can, makes its own folder there if it can, creates the files the
installer would write (pair-code.new, and .new.<pid> for the next 400 pids) as its own, mode
0666, and keeps them open in a reader that reads them every 10 ms for 40 s. (Symlinks are not
supported on this guest's /tmp: ENOSYS, so a held read descriptor is the attack.) Then run.py
pushes the code. The reader records the SHA-256 of every line it reads; the Mac checks
whether one is the code's, printing only yes or no.
Pass (exit 0) when the reader never reads the code, and the code ends root-only, 0400, one
line, in a root-owned 0700 folder. If the push is refused because the folder was the
attacker's, root moves that folder aside and the push is repeated.
"""
from __future__ import annotations

import hashlib
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import run as harness  # noqa: E402

SEEN = "/tmp/po/log/pair-attack-seen.txt"
READER = """import glob, hashlib, os, sys, time
fds = []
for f in glob.glob(sys.argv[2] + "/pair-code.new") + glob.glob(sys.argv[2] + "/.new.*"):
    try:
        fds.append(os.open(f, os.O_RDONLY))
    except OSError:
        pass
seen = set()
end = time.time() + 40
while time.time() < end:
    for fd in fds:
        for line in os.pread(fd, 4096, 0).splitlines():
            seen.add(hashlib.sha256(line.strip()).hexdigest())
    time.sleep(0.01)
open(sys.argv[1], "w").write("files=%d\\n" % len(fds) + "\\n".join(sorted(seen)) + "\\n")
"""


def main() -> int:
    bad = 0
    code = harness.pair_code()
    folder = harness.PAIR_GUEST.rsplit("/", 1)[0]
    harness.guest("run", f"cat > /tmp/po/log/pair-attack.py << 'EOP'\n{READER}EOP\necho written")
    # A fresh guest has no folder yet: root moves the current one aside first, so the attacker
    # can be first to the name, as on a first install.
    rc, out = harness.guest("run", f"sudo -n sh -c '[ -e {folder} ] && mv {folder} {folder}.prev.$$; true'; echo cleared")
    attack = (f"F={folder}; p=$$; "
              "if mv $F $F.moved.$$ 2> /dev/null; then echo moved the folder aside; fi; "
              "if mkdir $F 2> /dev/null; then chmod 777 $F; echo made the folder; fi; "
              "n=0; i=0; for f in $F/pair-code.new; do (: > $f && chmod 666 $f) 2> /dev/null && n=$((n + 1)); done; "
              "while [ $i -lt 400 ]; do f=$F/.new.$((p + i)); (: > $f && chmod 666 $f) 2> /dev/null && n=$((n + 1)); "
              "i=$((i + 1)); done; echo created $n files; ls -ldn $F; "
              f"nohup python3 /tmp/po/log/pair-attack.py {SEEN} $F > /dev/null 2>&1 & echo reader started")
    rc, out = harness.guest("run", attack)
    print("attack as qnxuser:\n" + out)
    time.sleep(2)
    rc1 = harness.push_pair_code()
    print(f"push_pair_code rc={rc1}")
    if rc1 != 0:
        rc, out = harness.guest("run", f"sudo -n sh -c 'set -- $(ls -ldn {folder}); [ \"$3\" = 0 ] || "
                                f"mv {folder} {folder}.attacker.$$'; ls -ldn {folder} 2>&1 | head -1")
        print("root moved the attacker's folder aside:", out.strip())
        rc1 = harness.push_pair_code()
        print(f"push_pair_code again rc={rc1}")
        bad += rc1 != 0
    time.sleep(42)
    rc, out = harness.guest("run", f"cat {SEEN} 2>/dev/null")
    print("reader:", out.splitlines()[0] if out else "(no output)")
    leaked = hashlib.sha256(code.encode()).hexdigest() in out
    print(f"the attacker's reader read the code: {'YES' if leaked else 'no'}")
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
