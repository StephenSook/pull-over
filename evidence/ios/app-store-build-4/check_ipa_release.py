"""Release facts of an iPhone IPA, read from the file only.

    python3 -I evidence/ios/app-store-build-4/check_ipa_release.py <PullOver.ipa> <expected build number>

Checks the app and the Live Activity extension: CFBundleVersion, CFBundleShortVersionString,
UIDeviceFamily [1], ITSAppUsesNonExemptEncryption false (app), the bundled demo drive's
SHA-256, the privacy manifest, no debug launch code, no bundled TLS library, and the http(s)
URLs in the app executable. Exit 0 when every check passes, 1 when one fails, 2 when the
IPA can not be read.
"""
import hashlib
import io
import plistlib
import re
import sys
import zipfile

APP = "Payload/PullOver.app/"
EXT = APP + "PlugIns/PullOverLiveActivity.appex/"
DEMO_SHA = "8c8c7ffda928bb7a9c09ae65ac9ba8464dbc540cc78727f6b9f266b928807649"
DEBUG_WORDS = [b"-po-drive", b"-po-gallery", b"-po-memory-log", b"DebugLaunch"]
TLS_WORDS = [b"OpenSSL", b"BoringSSL", b"CRYPTO_malloc"]
MACHO_MAGIC = (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf")
ALLOWED_URLS = {
    "https://github.com/StephenSook/pull-over/blob/main/mobile/ios/PRIVACY.md",
    "https://github.com/StephenSook/pull-over/issues",
}


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    path, build = sys.argv[1], sys.argv[2]
    try:
        raw = open(path, "rb").read()  # read once: the hash and the checks are of the same bytes
        z = zipfile.ZipFile(io.BytesIO(raw))
        names = z.namelist()
        app_plist = plistlib.loads(z.read(APP + "Info.plist"))
        ext_plist = plistlib.loads(z.read(EXT + "Info.plist"))
        app_bin = z.read(APP + "PullOver")
        ext_bin = z.read(EXT + "PullOverLiveActivity")
        privacy = plistlib.loads(z.read(APP + "PrivacyInfo.xcprivacy"))
    except (OSError, KeyError, zipfile.BadZipFile, plistlib.InvalidFileException) as e:
        print(f"CAN NOT READ {path}: {type(e).__name__}: {e}")
        return 2
    for label, blob in (("app", app_bin), ("extension", ext_bin)):
        if len(blob) < 10_000 or not blob.startswith(MACHO_MAGIC):
            print(f"CAN NOT READ {path}: the {label} executable is not a Mach-O of plausible size")
            return 2
    print(f"ipa sha256 {hashlib.sha256(raw).hexdigest()} ({len(raw)} bytes)")
    failed = 0

    def check(ok: bool, text: str) -> None:
        nonlocal failed
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'} {text}")

    for label, plist in (("app", app_plist), ("extension", ext_plist)):
        check(plist.get("CFBundleVersion") == build, f"{label} CFBundleVersion {plist.get('CFBundleVersion')!r}")
        check(plist.get("CFBundleShortVersionString") == "0.1.0", f"{label} version {plist.get('CFBundleShortVersionString')!r}")
        check(plist.get("UIDeviceFamily") == [1], f"{label} UIDeviceFamily {plist.get('UIDeviceFamily')!r}")
    check(app_plist.get("ITSAppUsesNonExemptEncryption") is False,
          f"app ITSAppUsesNonExemptEncryption {app_plist.get('ITSAppUsesNonExemptEncryption')!r}")
    demo = [n for n in names if n.startswith(APP) and n.endswith(".jsonl")]
    check(len(demo) == 1, f"bundled replay files: {[n[len(APP):] for n in demo]}")
    for n in demo:
        got = hashlib.sha256(z.read(n)).hexdigest()
        check(got == DEMO_SHA, f"demo drive sha256 {got}")
    check(not any("PLACEHOLDER" in n for n in names), "no PLACEHOLDER file in the IPA")
    check(privacy.get("NSPrivacyTracking") is False and isinstance(privacy.get("NSPrivacyAccessedAPITypes"), list),
          f"PrivacyInfo.xcprivacy in the app: tracking {privacy.get('NSPrivacyTracking')!r}, "
          f"{len(privacy.get('NSPrivacyAccessedAPITypes') or [])} accessed-API entries, "
          f"{len(privacy.get('NSPrivacyCollectedDataTypes') or [])} collected-data entries")
    both = app_bin + ext_bin
    for word in DEBUG_WORDS:
        check(word not in both, f"debug code absent: {word.decode()!r}")
    for word in TLS_WORDS:
        check(word not in both, f"no bundled TLS library: {word.decode()!r}")
    urls = sorted({u.decode() for u in re.findall(rb"https?://[A-Za-z0-9./_\-?=&%#~:+]+", app_bin)})
    # apple.com URLs come from the code signature appended to the executable (Apple's
    # certificate chain and the entitlements plist header), not from the app's code.
    ours = [u for u in urls if not re.match(r"https?://([a-z0-9-]+\.)*apple\.com/", u)]
    print(f"urls in the app executable, apple.com signature URLs left out: {ours}")
    check(set(ours) <= ALLOWED_URLS, "only the privacy policy and support URLs")
    print(f"{failed} check(s) failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
