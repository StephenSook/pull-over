"""Check the words inside the app executable of an iPhone IPA.

    python3 -I evidence/ios/app-store-build-4/check_ipa_words.py <PullOver.ipa>

Reads Payload/PullOver.app/PullOver and the Live Activity extension's executable from the
IPA (a zip) and checks fixed strings. Exit 0 when every check passes, 1 when one fails,
2 when the IPA can not be read (a broken read never passes).

Checks (build 4 and later):
  absent : "Prototype", "Emergency vehicle near.", "safety system"
  present: "Advisory only. Do not handle your phone while you drive.", "No siren warning."

Limit: Swift keeps a string of 15 bytes or fewer inside the instructions (a "small string"),
not as bytes in the file, so a search of the executable can not see it. "Siren detected.",
"No siren heard." and a standalone "Advisory only." are 15 bytes or fewer; the unit tests and
tests/host/test_state_lines_parity.py check those in the source instead. The script does not
search for a short string it must find. "Prototype" and "safety system" are short: the search
finds them inside longer strings (as in build 3), and the source search in this folder's
README covers a standalone one.
"""
import hashlib
import io
import sys
import zipfile

ABSENT = ["Prototype", "Emergency vehicle near.", "safety system"]
PRESENT = ["Advisory only. Do not handle your phone while you drive.", "No siren warning."]
SMALL = 15  # bytes; a Swift string this short is not stored as bytes in the file
# A thin 64-bit Mach-O (little-endian) or a fat binary.
MACHO_MAGIC = (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf")
EXECUTABLES = ["Payload/PullOver.app/PullOver",
               "Payload/PullOver.app/PlugIns/PullOverLiveActivity.appex/PullOverLiveActivity"]


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    path = sys.argv[1]
    try:
        with open(path, "rb") as f:
            raw = f.read()  # read once: the hash and the checks are of the same bytes
        digest = hashlib.sha256(raw).hexdigest()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            blobs = {name: z.read(name) for name in EXECUTABLES}
    except (OSError, KeyError, zipfile.BadZipFile) as e:
        print(f"CAN NOT READ {path}: {type(e).__name__}: {e}")
        return 2
    for word in PRESENT + ["Emergency vehicle near."]:
        assert len(word.encode()) > SMALL, word
    print(f"ipa sha256 {digest}")
    for name, blob in blobs.items():
        print(f"{name}: {len(blob)} bytes")
        if len(blob) < 10_000 or not blob.startswith(MACHO_MAGIC):
            print("CAN NOT READ: not a Mach-O executable of plausible size")
            return 2
    app = blobs[EXECUTABLES[0]]
    both = b"".join(blobs.values())
    failed = 0
    for word in ABSENT:
        n = both.count(word.encode())
        ok = n == 0
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'} absent  {word!r}: {n} hit(s)")
    for word in PRESENT:
        n = app.count(word.encode())
        ok = n > 0
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'} present {word!r}: {n} hit(s)")
    print(f"{failed} check(s) failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
