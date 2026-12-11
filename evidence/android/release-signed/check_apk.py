"""Facts about a Pull Over Android APK, read from the file only.

    python3 -I evidence/android/release-signed/check_apk.py <apk>

Prints the APK's SHA-256, the SHA-256 of the bundled recorded run, and counts of fixed
strings in the app's dex files. Exit 0 when every check passes, 1 when one fails, 2 when
the APK can not be read.
"""
import hashlib
import io
import sys
import zipfile

REPLAY = "assets/replays/wow-siren-under-music.jsonl"
REPLAY_SHA = "8c8c7ffda928bb7a9c09ae65ac9ba8464dbc540cc78727f6b9f266b928807649"
PRESENT = ["Siren detected.", "No siren warning."]
ABSENT = ["Emergency vehicle near.", "No siren heard."]


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    try:
        raw = open(sys.argv[1], "rb").read()  # read once: the hash and the checks are of the same bytes
        z = zipfile.ZipFile(io.BytesIO(raw))
        dexes = [z.read(n) for n in z.namelist() if n.startswith("classes") and n.endswith(".dex")]
        manifest = z.read("AndroidManifest.xml")
        replay = z.read(REPLAY)
    except (OSError, KeyError, zipfile.BadZipFile) as e:
        print(f"CAN NOT READ: {type(e).__name__}: {e}")
        return 2
    # Every dex file starts "dex\n" and a three-digit version; the manifest is binary XML (0x0003).
    if not dexes or any(not d.startswith(b"dex\n") for d in dexes) or sum(map(len, dexes)) < 100_000:
        print("CAN NOT READ: no valid dex code found")
        return 2
    if not manifest.startswith(b"\x03\x00"):
        print("CAN NOT READ: AndroidManifest.xml is not binary XML")
        return 2
    dex = b"".join(dexes)
    failed = 0
    print(f"apk sha256 {hashlib.sha256(raw).hexdigest()} ({len(raw)} bytes)")
    got = hashlib.sha256(replay).hexdigest()
    ok = got == REPLAY_SHA
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'} {REPLAY} sha256 {got}")
    for word in PRESENT:
        n = dex.count(word.encode())
        failed += n == 0
        print(f"{'PASS' if n else 'FAIL'} present {word!r}: {n}")
    for word in ABSENT:
        n = dex.count(word.encode())
        failed += n != 0
        print(f"{'PASS' if n == 0 else 'FAIL'} absent  {word!r}: {n}")
    print(f"{failed} check(s) failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
