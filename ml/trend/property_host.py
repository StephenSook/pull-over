#!/usr/bin/env python3
"""The trend's safety property on the host, over every pinned clip set at hand:

    python3 -I ml/trend/property_host.py <po_trend binary> <pin file>=<clip folder> ...

For each clip a pin file lists (checked against its SHA-256 first), runs po_trend with the
trend on and with --off and compares the two runs' state of every block. They must be
byte-identical. Prints one line per clip and a total; exit 0 only when every clip matched and
at least one clip ran. Before the clips, the comparison itself is checked: two lists that
differ in one block must be reported as different (so a pass is not a comparison that cannot
fail). A clip whose run printed no block, or blocks out of order, fails. The total also gives
the number of distinct clips (the same clip can sit in two pin files). The QNX twin of this
check, with a planted mutant, is tests/target/trend.py.
Prototype, not for real-world use.
"""
import hashlib, os, subprocess, sys


def states(binary, wav, off):
    out = subprocess.run([binary, wav] + (["--off"] if off else []), capture_output=True, text=True, check=True).stdout
    return [" ".join(line.split()[:2]) for line in out.splitlines()]  # "seq state"


def identical(a, b):
    return len(a) == len(b) and all(x == y for x, y in zip(a, b))


def transitions(rows):
    out, prev = [], None
    for r in rows:
        seq, st = r.split()
        if st != prev:
            out.append(f"{seq} {st}")
            prev = st
    return out


def main():
    binary, sets = sys.argv[1], sys.argv[2:]
    probe = ["0 LISTENING", "1 SIREN", "2 SIREN"]
    if identical(probe, probe[:2] + ["2 CLEARING"]) or identical(probe, probe[:2]) or not identical(probe, list(probe)):
        print("FAIL the comparison cannot see a difference")
        return 1
    clips = same = 0
    digests = set()
    for item in sets:
        pins, folder = item.split("=", 1)
        for line in open(pins):
            digest, name = line.split()
            wav = os.path.join(folder, name)
            if hashlib.sha256(open(wav, "rb").read()).hexdigest() != digest:
                print(f"FAIL {name}: SHA-256 differs from {os.path.basename(pins)}")
                return 1
            on, off = states(binary, wav, False), states(binary, wav, True)
            clips += 1
            digests.add(digest)
            seqs = [int(r.split()[0]) for r in on]
            ok = identical(on, off) and len(on) > 0 and seqs == list(range(seqs[0], seqs[0] + len(seqs)))
            same += ok
            t = transitions(on)
            raises = sum(1 for x in t if x.endswith(" SIREN"))
            print(f"{'same' if ok else 'DIFFERENT'} {os.path.basename(pins)} {name} blocks={len(on)} "
                  f"state_changes={len(t)} siren_raises={raises}")
    print(f"total clips={clips} distinct={len(digests)} identical={same}")
    return 0 if clips > 0 and same == clips else 1


if __name__ == "__main__":
    sys.exit(main())
