# PO-PHONE: iPhone build 4 and Android release

Lane notes for the docs lane. Plain facts, each with its file and its evidence.

## 1. The iPhone app no longer calls itself a prototype

- New: the warning screen says "Advisory only." The Live tab and Settings say "Advisory only. Do not handle your phone while you drive." No screen of the app says "Prototype". Stephen asked for this on 11 Dec 2026 (App Store guideline 2.2 risk).
- Code: `mobile/ios/PullOverCore/Sources/PullOverCore/Presenter.swift` (`Presenter.advisoryLine`, `Presenter.advisoryLong`), used by `PullOver/Views/WarningBoard.swift` (`bottomBar`), `PullOver/Views/LiveView.swift` (`IdleView`) and `PullOver/Views/SettingsView.swift`.
- Tests: `ReplayAndPresenterTests.theAdvisoryLineIsAdvisoryOnly` (every screen string, no "prototype" and no "safety system"); `ReviewerPathUITests` cold launch, demo drive and Settings assert the new words and that no element says "Prototype".
- The do-not-handle line was in the App Store description only; it is now in the app too.
- Binary check: `evidence/ios/app-store-build-4/` (red on the build 3 IPA, green on the build 4 IPA).
- Not changed: the Android app still says "Prototype, not for real-world use. Advisory, not a safety system." (`Presenter.kt`, `PROTOTYPE_LINE`, `PROTOTYPE_LONG`). Stephen's request named the iPhone app, and the Android APK is not in a store.

## 2. SIREN and LISTENING lines match the dash on both apps

- New: under SIREN (no pattern or trend known) both apps say "Siren detected."; under LISTENING they say "No siren warning." These are the dash's words (`web/shared/view.ts`, `viewOf`). The old words were "Emergency vehicle near." and "No siren heard.".
- Code: iOS `Presenter.liveScreen`; Android `Presenter.state` and `Presenter.notification` (the ongoing drive notification).
- Guard: `tests/host/test_state_lines_parity.py` reads every fixed state line from the dash's switch and fails if either phone presenter lacks it or still holds an old line. It runs in CI (guard job). Red log `evidence/phone-lines/red.log` (tree of `01de868`, 6 failures), green log `evidence/phone-lines/green.log`.
- The shared contract vectors (`docs/contract/vectors.json`) hold no display lines, so they did not change.

## 3. The iPhone app read the live QNX bridge (Simulator)

- New: first run of the iPhone app against the real QNX bridge. Ends "iPhone not yet tested with QNX" for the Simulator; a physical iPhone has still not read the bridge.
- Test: `mobile/ios/PullOverUITests/LiveBridgeUITests.swift` (`testPairStartADriveAndShowTheLiveState`), opt-in with `TEST_RUNNER_PO_LIVE_BRIDGE=1` and `TEST_RUNNER_PO_BRIDGE_ADDRESS`. It pairs by typed address, starts a drive with no debug arguments, samples the board for 30 s, opens Details and ends the drive. Read only: no pairing code, no settings request.
- Evidence: `evidence/ios/live-bridge/` (README, relay log, app record, three screenshots, `summarize.py`). iPhone 17 Pro Simulator, iOS 27.2, Debug build of `449ea55`. 45 state frames and 77 heartbeats, `seq` always up, protocol 1, boot `c9104846`, `QNX qnxqemu 8.0.0 x86pc`. The board showed NO SOUND with NO INPUT for the whole drive (the guest's input and stereo were set by PO-Q1's work at the time). Details showed the car's pids.
- Not shown: a live SIREN on the iPhone app (no siren was played on the guest in that window), a physical iPhone on a network, haptics, the Lock Screen and the Dynamic Island.
- Red for this item: before this run no record existed (the audit found none). There is no failing-then-passing code change here; the record itself is the new fact.

## 4. iPhone build 4 (0.1.0 (4)): tests, archive, phone, upload

- Build number: `mobile/ios/project.yml` `CURRENT_PROJECT_VERSION` 4 (`18a22bb`). Archive and exports are outside the repo (`~/dev/_release/pull-over/`).
- Binary checks (`evidence/ios/app-store-build-4/`): `check_ipa_words.py` red on the build 3 IPA (`words-build-3-red.log`: "Prototype" 2 hits, "Emergency vehicle near." 1 hit) and green on the build 4 IPA (`words-build-4-green.log`). `check_ipa_release.py` (`release-build-4.log`): CFBundleVersion 4 in the app and extension, iPhone only, encryption flag false, demo drive hash `8c8c7ffd...`, privacy manifest, no debug code, no bundled TLS library, only the privacy and support URLs. `signing-build-4.log`: codesign passes on both exports, `get-task-allow` false, the two exports' executables are byte-identical without the signature. Limit: Swift strings of 15 bytes or fewer are not stored as bytes, so "Siren detected." is checked in source and tests, not in the binary.
- App Store IPA SHA-256 `ee66b3ecc229091139c7bbfce353af6368f1ed22fbc8a59b2edfc21ef908fa56` (1,820,637 bytes).
- Physical iPhone (HR260, `device-cold-launch.log`): the development export was installed on the iPhone 17 Pro with no saved data and launched with `devicectl`; same pid at 4, 10, 15 and 20 s; no Pull Over crash log among 345 on the device. Limit: the phone was in use by another app, so the app's screen was not seen; the screenshot was deleted and nothing more was done on the phone.
- Upload (`upload.log`): `altool --validate-app` and `--upload-app` exit 0, delivery UUID `81cb6f0b-d525-4092-bb07-c342cf7261ab`; `--build-status` reports VALID, App Store eligible.
- `mobile/ios/RELEASE.md` updated: build 4 values, the removed line and the new texts, audit item 30 PASS with its limit, item 36 rewritten, totals PASS 29 and OPEN 6, review notes and review risks, the screenshot command (the `TEST_RUNNER_` variable must be in the environment of `xcodebuild`; given as a build setting after the arguments, the opt-in test skips).

## 5. Android: release-signed APK

- New: the first APK signed with a release key (not the Android debug key). `pullover-0.1-release.apk`, 32,287,626 bytes, SHA-256 `dce1c7be020c6cbde482f17c7dae7bdebf8aa97b266d28f5942d4bb0e9475f4a`, built from `18a22bb` (`./gradlew :app:assembleRelease`, then `apksigner sign`), v2 and v3 signatures, one signer `CN=Pull Over, O=Stephen Sookra`, RSA 4096, certificate SHA-256 `8bd2f1ab978db2497a062c55b169031ec364a7fae123d55d189728946c06d945`. Version 0.1 (code 1), minSdk 26, targetSdk 36.
- Key: a PKCS12 keystore at `~/dev/_release/pull-over/android-keystore/pullover-release.jks` (outside the repo, mode 600), password in the macOS Keychain (service `pull-over-android-release-keystore`, account `release`). Never printed or committed. Losing it means no update can be signed for phones that installed this APK: back it up privately.
- The APK file is at `~/dev/_release/pull-over/android-release/pullover-0.1-release.apk` (not in the repo).
- Evidence: `evidence/android/release-signed/` (README, `check_apk.py`, `words-red.log`, `words-green.log`, `planted-fake-apk.log`, `signature.log`).
- Android unit tests: 110 run, 0 failures, 0 skipped (`./gradlew :app:testDebugUnitTest`, JDK 25 from Android Studio) at `0682b2f`.
- GitHub Release (prepared, NOT run; the orchestrator publishes). Run from a checkout of `main` after this PR merges, and only if `git diff 18a22bb origin/main -- mobile/android mobile/shared` is empty (otherwise rebuild and re-sign the APK, and update the hash):

```
shasum -a 256 ~/dev/_release/pull-over/android-release/pullover-0.1-release.apk
# must print dce1c7be020c6cbde482f17c7dae7bdebf8aa97b266d28f5942d4bb0e9475f4a
gh release create android-v0.1 \
  ~/dev/_release/pull-over/android-release/pullover-0.1-release.apk \
  --repo StephenSook/pull-over --target main --draft \
  --title "Pull Over for Android 0.1" \
  --notes "Android APK of the Pull Over phone companion, signed with the project's release key. SHA-256 dce1c7be020c6cbde482f17c7dae7bdebf8aa97b266d28f5942d4bb0e9475f4a. Signing certificate SHA-256 8bd2f1ab978db2497a062c55b169031ec364a7fae123d55d189728946c06d945. Android 8.0 or later. Install by sideloading; if an earlier test build is on the phone, uninstall it first. The car computer decides every warning; the phone only shows it. Advisory only. Do not handle your phone while you drive."
gh release edit android-v0.1 --repo StephenSook/pull-over --draft=false   # publish, when ready
```
- App Store screenshots for build 4 (all 7, both sizes), outside the repo: `~/dev/_release/pull-over/screenshots-build-4/6.9in-iPhone18ProMax/` (1320 x 2868, iOS 27.2) and `6.5in-iPhone14Plus/` (1284 x 2778, iOS 26.5), from `AppStoreScreenshots` on a Debug build of the build 4 app code. Checked by eye: LISTENING says "No siren warning.", SIREN says "Siren detected.", the warning screens say "Advisory only.", no "Prototype". The listing agent should swap these in.
- Simulator test receipts (`evidence/ios/app-store-build-4/`): iOS 27.2 iPhone 17 Pro passed 131 of 131 (`tests-ios27.2.log`); iOS 26.5 iPhone 16e passed 131 of 131 on run 3 (`tests-ios26.5-run3.log`). Runs 1 and 2 on iOS 26.5 each lost the test runner ("Lost connection to testmanagerd"); both receipts are committed. Run 1 lost it on the cold-launch UI test, which passed in runs 2 and 3. Runs 3 and the 27.2 run skip the two opt-in suites with `-skip-testing`.

## Review

- Codex (GPT, `codex exec`, read-only) reviewed `c7c35fe..a61aa27`. 1 high, 7 medium. Fixed: the parity test now checks each state's branch (it had passed with only the Android board line changed; `1a93247`, planted logs); the IPA and APK checks refuse non-Mach-O, non-dex and empty-manifest archives and read the file once (`24697d3`); the relay summary fails on cut, doubled or mixed logs (`f4b25fa`); the live UI test checks the saved address and fails on a dropped link, and no longer refuses a bridge-streamed REPLAY (`b964b2c`); the signature log names the APK hash and manifest (`24697d3`); the live-bridge README says no SIREN frame arrived and states the per-chunk redaction limit.
- Not changed, for Stephen: the high finding. With "Prototype, not for real-world use" gone, the app no longer says anywhere that it is not for real-world use; it says "Advisory only. Do not handle your phone while you drive." This is what Stephen asked for. The App Store description and review notes still call the car computer a prototype.
- One review round only: the fixes were to tests and evidence tools, not product code.

## Local CI (mirrors `.github/workflows/ci.yml`), final tree

- guard: `tools/check_repo.py` 0, `tools/check_banned_api.py` 0, `tools/check_map.py` 0, AI trailer check 0 (0 commits), `tests/host/test_state_lines_parity.py` 0.
- host: cmake configure 0, build 0, `ctest` 0 (9 of 9).
- gate: `cargo fmt --check` 0, `cargo clippy -- -D warnings` 0, `cargo test` 0, pytest of the three gate files 0 (8 passed).
- ios-core: `swift test` 0 (126 tests). Local Xcode is 27.2, not the workflow's pinned 16.4.
- web: NOT RUN. `node` and `npm` are blocked for agents in this workspace. This lane changed no web file.
- Also: `python3 -m pytest -q tests/host` 0 (18 passed); Android `testDebugUnitTest` 0 (110 tests).

## Not done

- Android on the Pixel (QR pairing, lock-screen full-screen alert, vibration, live bridge over `adb reverse`): NOT DONE, FORCED. The Pixel 10 was not on USB at any check between 12:45 and 13:45 EST (`adb devices` empty, not in the USB device tree). Needs: plug the Pixel in, unlock it, allow USB debugging. Then: uninstall the debug-key build (different signing key), install `pullover-0.1-release.apk`, `adb reverse tcp:8090 tcp:8090`, open `pullover://pair?url=http%3A%2F%2Flocalhost%3A8090` with `adb shell am start` (the same payload path as a scan) and tap Use this address, start a drive, lock the phone, wait for a SIREN (from the bridge or the demo drive), then read `dumpsys vibrator_manager` and `dumpsys notification` and take a screen record. A real camera scan of the dash QR needs a person to point the phone at the dash.
- iPhone app screen on the physical phone (demo drive, haptics, Lock Screen, Dynamic Island): NOT DONE, FORCED. The phone was in use by another app during the launch check; nothing more was done on it.
- A live SIREN on the iPhone app from the QNX bridge, and a run of the tightened live UI test: NOT DONE, FORCED. No SIREN frame arrived in the run; the bridge then stopped answering from 13:26 EST while its guest was worked on.
- Oldest iOS: the app's minimum is iOS 18.0; the lowest tested is 26.5 (audit item 43, still OPEN).

## Update 2026-12-12: a physical iPhone read the live QNX bridge

- New evidence: `evidence/ios/physical-iphone/` (README, `frames.jsonl`, `summarize.py` and `summarize.log` with five planted refusals, one masked SIREN frame, `extract.py`, `relay_lan.py`). iPhone 17 Pro, iOS 27.2.1, build 4 (`PullOver/4`), over the Mac's Wi-Fi. Guest boot `fa8f67a8`, image from `8eb8864` (image sources identical to `6619e4c`).
- This closes two items above in part: "a physical iPhone has still not read the bridge" (line 23) and "A live SIREN on the iPhone app from the QNX bridge" (line 79). The bridge sent 142 SIREN frames in four playbacks of the pinned clip `siren-long.wav` (source REPLAY, not a microphone). With the app open, the phone showed the SIREN screen each time. In take 1, the locked phone showed SIREN in the Lock Screen Live Activity and got a notification.
- Still open: in take 2 the locked phone's Lock Screen showed NO SOUND during the second SIREN (cause not known). A locked phone loses the stream within about a minute, and in take 1 its Lock Screen kept showing SIREN for minutes after the stream closed, although the app asks for a 4 s stale time. The tightened live UI test, haptics and the Dynamic Island are still not run on the physical phone.
