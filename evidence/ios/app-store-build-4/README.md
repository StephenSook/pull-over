# iPhone build 4 (0.1.0 (4)) release records, 2026-12-11

Build 4 removes "Prototype, not for real-world use" from the app (the warning screen says "Advisory only."; the Live tab and Settings say "Advisory only. Do not handle your phone while you drive.") and uses the dash's state lines ("Siren detected.", "No siren warning."). The archive and the IPAs are kept outside the repository.

| File | What it records |
|---|---|
| `words-build-3-red.log` | `check_ipa_words.py` on the build 3 App Store IPA: "Prototype" and "Emergency vehicle near." are in it (exit 1) |
| `words-build-4-green.log` | the same check on the build 4 App Store IPA (exit 0) |
| `release-build-4.log` | `check_ipa_release.py` on the build 4 IPA: build number, iPhone only, encryption flag, demo drive hash, privacy manifest, no debug code, no TLS library, URLs (exit 0) |
| `planted-fake-ipa.log` | both checks refuse an IPA whose executables are not Mach-O (exit 2) |
| `signing-build-4.log` | codesign on both exports, entitlements, executables identical without the signature |
| `tests-ios27.2.log` | unit and UI tests on an iPhone 17 Pro Simulator, iOS 27.2: passed |
| `tests-ios26.5-run3.log` | the same on an iPhone 16e Simulator, iOS 26.5: passed |
| `tests-ios26.5-run1.log`, `tests-ios26.5-run2.log` | two earlier iOS 26.5 runs in which the test runner was lost ("Lost connection to testmanagerd"): in run 1 on the cold-launch UI test and on an opt-in test that skips before it starts the app; in run 2 only on that opt-in test, while the cold-launch test passed. Run 3 skipped the two opt-in suites with `-skip-testing` and passed every test |
| `device-cold-launch.log` | the development export on a physical iPhone 17 Pro: launched with `devicectl`, same process for 20 s, no crash log. The app's screen was not observed |
| `upload.log` | `altool` validate and upload (delivery `81cb6f0b-d525-4092-bb07-c342cf7261ab`) and the build status: VALID |
| `xcresult_receipt.py` | writes the test receipts from the result bundles |

Limits: Swift keeps strings of 15 bytes or fewer inside the code, so "Siren detected." is checked in the source and the unit tests, not in the binary. The lowest iOS tested is 26.5; the app's minimum is iOS 18.0.
