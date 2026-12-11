#!/usr/bin/env python3
"""Check that every symbol our QNX binaries import exists in the guest's own libraries.

The SDP in the build box is newer (8.0.6 package level) than the 8.0.5-level guest image,
so a binary can link against a libc symbol the guest does not have and fail only at load.
This tool catches that before deploy:

  python3 -I tools/symdiff.py build-qnx/po/*            # pulls libs from the po guest
  python3 -I tools/symdiff.py --libdir DIR build-qnx/po/*  # use libs already pulled

For each binary it reads NEEDED and the undefined dynamic symbols (llvm nm/objdump read
ELF on macOS), fetches each NEEDED library from the guest in loader order (tools/guest.py
pull, into .private/guestlibs/, never committed), and lists every strong undefined
symbol that none of the NEEDED libraries defines. Exit 0 when nothing is missing,
1 when something is, 2 on a tool error (a failed fetch is an error, never "clean").
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUEST = [sys.executable, "-I", str(ROOT / "tools" / "guest.py")]
SEARCH = ["/usr/lib", "/proc/boot", "/lib", "/system/lib"]  # LD_LIBRARY_PATH order on the guest


def run(cmd: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def needed(binary: Path) -> list[str]:
    p = run(["objdump", "-p", str(binary)])
    if p.returncode != 0:
        raise RuntimeError(f"objdump failed on {binary}: {p.stderr.strip()}")
    return [ln.split()[1] for ln in p.stdout.splitlines() if ln.strip().startswith("NEEDED")]


def symbols(path: Path, undefined: bool) -> set[str]:
    p = run(["nm", "-D", "--undefined-only" if undefined else "--defined-only", str(path)])
    if p.returncode != 0:
        raise RuntimeError(f"nm failed on {path}: {p.stderr.strip()}")
    out = set()
    for ln in p.stdout.splitlines():
        parts = ln.split()
        if len(parts) < 2:
            continue
        kind, name = parts[-2], parts[-1]
        if undefined and kind == "U":  # strong undefined only; weak (w/v) may be absent
            out.add(name.split("@")[0])
        elif not undefined and kind not in ("U", "w", "v"):
            out.add(name.split("@")[0])
    return out


def fetch(lib: str, libdir: Path) -> Path:
    dest = libdir / lib
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    for d in SEARCH:
        p = run([*GUEST, "run", f"test -f {d}/{lib} && echo FOUND; echo"], timeout=90)
        if "FOUND" in p.stdout:
            q = run([*GUEST, "pull", f"{d}/{lib}", str(dest)], timeout=180)
            if q.returncode != 0 or not dest.exists() or dest.stat().st_size == 0:
                raise RuntimeError(f"pull {d}/{lib} failed rc={q.returncode}: {q.stdout[-200:]} {q.stderr[-200:]}")
            print(f"fetched {d}/{lib} ({dest.stat().st_size} bytes)")
            return dest
    raise RuntimeError(f"{lib} not found on the guest in {SEARCH}")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--libdir", type=Path, default=ROOT / ".private" / "guestlibs")
    ap.add_argument("binaries", nargs="+", type=Path)
    a = ap.parse_args(argv)
    a.libdir.mkdir(parents=True, exist_ok=True)
    bins = [b for b in a.binaries if b.is_file() and b.read_bytes()[:4] == b"\x7fELF"]
    if not bins:
        print("symdiff: no ELF binaries given")
        return 2
    exports: dict[str, set[str]] = {}
    missing_total = 0
    try:
        for b in bins:
            libs = needed(b)
            have: set[str] = set()
            for lib in libs:
                if lib not in exports:
                    exports[lib] = symbols(fetch(lib, a.libdir), undefined=False)
                    if not exports[lib]:
                        raise RuntimeError(f"{lib}: no exported symbols read (refusing a vacuous pass)")
                have |= exports[lib]
            want = symbols(b, undefined=True)
            missing = sorted(want - have)
            missing_total += len(missing)
            print(f"{b.name}: {len(want)} imports, {len(libs)} libs, missing {len(missing)}"
                  + (f": {' '.join(missing)}" if missing else ""))
    except (RuntimeError, subprocess.TimeoutExpired) as e:
        print(f"symdiff error: {e}")
        return 2
    print(f"symdiff: {len(bins)} binaries, {missing_total} missing symbols")
    return 1 if missing_total else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
