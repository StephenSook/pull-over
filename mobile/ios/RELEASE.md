# Pull Over for iPhone: App Store release

How the iPhone app is built and released, the answers it gives App Store Connect, and the pre-submission audit. The current release candidate is **0.1.0 (4)**. It is submitted for review. On 2026-12-12 the App Store Connect API read version 0.1.0 as WAITING_FOR_REVIEW, with release after approval. Build 3 was uploaded earlier and is superseded by build 4, because build 4 removes the word "Prototype" from the app and matches the dash's state lines. Builds 1 and 2 were never uploaded. Build artifacts are kept outside the repository; the build 4 records are in `evidence/ios/app-store-build-4/`.

After 0.1.0 (4), we fixed stale Details, pairing during alerts, canceled checks, car changes, reconnect alerts, Lock Screen speech, drive log errors and retries when the car is busy.

## 1. The build

| Item | Value |
|---|---|
| Version and build | **0.1.0 (4)** |
| Code | app code of commit `18a22bb`; archived at `3354319`, whose later commits add only evidence files |
| App Store IPA | 1,820,637 bytes, SHA-256 `ee66b3ecc229091139c7bbfce353af6368f1ed22fbc8a59b2edfc21ef908fa56` |
| Development IPA | exported from the same archive, for a physical iPhone; its executable without the signature is byte-identical to the App Store one |
| Toolchain | Xcode 27.2 (27B52), iOS 27.2 SDK, minimum iOS 18.0, arm64, iPhone only (`UIDeviceFamily` [1] in the app and the extension) |
| Signing | Apple Distribution certificate of the developer account named in `project.yml`, App Store provisioning profiles for the app and the Live Activity extension. Entitlements: time-sensitive notifications; `get-task-allow` false |
| Bundle ids | `com.stephensookra.pullover`, `com.stephensookra.pullover.LiveActivity` |

Rebuild the same way, with the archive and export folders outside the repository:

```
cd mobile/ios
xcodebuild archive -project PullOver.xcodeproj -scheme PullOver -configuration Release \
  -destination 'generic/platform=iOS' -archivePath <release folder>/PullOver-0.1.0-4.xcarchive \
  -allowProvisioningUpdates
cd <release folder>
xcodebuild -exportArchive -archivePath PullOver-0.1.0-4.xcarchive -exportPath export-appstore \
  -exportOptionsPlist ExportOptions-appstore.plist -allowProvisioningUpdates
```

`ExportOptions-appstore.plist` is method `app-store-connect`, destination `export`, automatic signing with the team from `project.yml`, upload symbols on. The export uses Xcode's signed-in account and an Apple Distribution certificate in the local keychain; an App Store Connect API key without access to cloud-managed distribution certificates cannot export. A new build needs a new build number (`CURRENT_PROJECT_VERSION` in `project.yml`, then `xcodegen generate`).

### What was checked in the archived binary

Build 4 has committed receipts: `check_ipa_release.py` and `check_ipa_words.py` read the IPA itself (`release-build-4.log`, `words-build-4-green.log`, with `words-build-3-red.log` as the red), and `signing-build-4.log` holds the codesign checks.


- The bundled demo drive is the recorded QNX run, SHA-256 `8c8c7ffd...` (the hash `DemoDrive.sha256` pins). No placeholder file.
- `PrivacyInfo.xcprivacy` is in the app: UserDefaults with reason CA92.1, no tracking, no collected data.
- No bundled crypto: no OpenSSL or BoringSSL strings, no CommonCrypto or SecKey imports in the app or the extension. The app speaks plain HTTP on the local network and keeps the pairing code in the Keychain (`SecItem*` only).
- No debug code: none of the `-po-` launch arguments, `DebugLaunch` or the in-app Live Activity gallery is in the binary.
- The only URLs in the binary are the privacy policy and the support page.
- `codesign --verify --deep --strict` passes on the build machine.
- `UIDeviceFamily` is [1] (iPhone) in the app and the extension. An earlier archive said [1, 2]; fixed in 2930734.
- `CFBundleVersion` is 4 in the app and the extension.
- The notices read "AI check offline. The audio detector runs without it" and "Stereo reference lost. Using unfiltered input"; "warnings still work" and "raw mic" are not in the binary.
- The words "safety system" and "Prototype" are not in either binary; "Advisory only. Do not handle your phone while you drive." is. "Emergency vehicle near." is gone and "No siren warning." is in. (Swift keeps strings of 15 bytes or fewer inside the code, so "Siren detected." is checked in the source and the unit tests, not in the binary.)

## 2. Uploading

1. The privacy policy opens signed out: https://github.com/StephenSook/pull-over/blob/main/mobile/ios/PRIVACY.md
2. The App Store Connect app record: platform iOS, name **Pull Over**, primary language English (U.S.), bundle ID `com.stephensookra.pullover`, SKU `pullover-ios`. The App Store Connect API cannot create an app record, so it is made in the web console.
3. Upload the App Store IPA with an App Store Connect API key. The private key and the issuer id never enter the repository.

```
xcrun altool --validate-app -f PullOver.ipa --api-key <key id> --api-issuer <issuer id>
xcrun altool --upload-app -f PullOver.ipa --api-key <key id> --api-issuer <issuer id>
```

   Check the exit code and the "No errors uploading" line. An accepted upload is not a processed build: wait until the build shows in App Store Connect (TestFlight tab) as ready, then select it on the version page.

Build 4 was validated and uploaded on 11 Dec 2026 (`evidence/ios/app-store-build-4/upload.log`, delivery UUID `81cb6f0b-d525-4092-bb07-c342cf7261ab`). App Store Connect then reported it processed: build status VALID, audience App Store eligible, non-exempt encryption false, minimum iOS 18.0.

## 3. App Store Connect metadata

The listing describes the app and offers the demo drive. In a [bench test](../../evidence/ios/physical-iphone/README.md), we ran the development export of build 4 on an iPhone 17 Pro. The app read the live QNX bridge over Wi-Fi and showed SIREN for recorded sound. We have never tested it in a car.

| Field | Value |
|---|---|
| Name (30 max) | Pull Over: Siren Alerts (the name of the App Store record; the home screen shows "Pull Over") |
| Subtitle (30 max) | Siren warnings you can see |
| Category | Primary: Utilities. Secondary: Navigation (optional) |
| Price | Free |
| Availability | All countries and regions except France (see export compliance) |
| Age rating | Answer "None" to every content question: 4+ |
| Support URL | https://github.com/StephenSook/pull-over/issues |
| Privacy Policy URL | https://github.com/StephenSook/pull-over/blob/main/mobile/ios/PRIVACY.md |
| Marketing URL | Empty, or the project site when it is live |
| Copyright | 2026 Stephen Sookra |
| App Privacy | Data Not Collected |
| Content rights | Yes, it contains third-party content, with the rights: two fonts (Barlow Condensed, Inter Tight) under SIL OFL 1.1, with their licence files in the app. The demo drive is the project's own recording |
| Export compliance | Build 3 sets `ITSAppUsesNonExemptEncryption` to NO in the Info.plist. The app uses only encryption built into iOS (no HTTPS of its own at all) |
| Sign-in | Not required |
| App Review contact | Name, email and a phone number in international format, entered in App Store Connect |

Keywords (100 max, 88 used):

```
deaf,hard of hearing,siren,emergency vehicle,driver,alert,visual alert,haptic,accessible
```

Promotional text (170 max):

```
No car needed to see it work: tap Play demo drive to see warning states from a recorded bench run of the car computer, labelled REPLAY while it plays.
```

Description:

```
Pull Over is the phone companion to a prototype car computer for Deaf and hard-of-hearing drivers. When the car computer detects a siren pattern in its audio input, it raises a warning you can see. So far that input has been recorded sound in a test setup. This app shows that warning on your phone.

The car computer decides every warning. The app only shows its decision:
- The state as a word, a shape and a colour, never colour alone.
- SIREN fills the screen, with the side to pull over to as the biggest words.
- A strong haptic pattern on the siren screen.
- A Live Activity on the Lock Screen and in the Dynamic Island during a drive.
- A log of each siren, stored as app data on your phone (it can be in your device backup) and never sent to us.
- If the link to the car drops, the screen shows LINK LOST and tells you to watch the dash.

No car? Tap Play demo drive. It plays a recording of the car computer's own warnings from a test run (QNX 8.0 in QEMU on a Mac, with sound from files, not a microphone). The app labels it REPLAY while it plays.

Pair with the car computer by scanning the code on its dash, or by typing its address on your local network. No account and no cloud. Automatic requests go only to the car computer address you set, and the privacy and support links open when you tap them.

Prototype, not for real-world use. Pull Over has never been fitted to a vehicle. It is advisory: it does not replace your eyes, your mirrors or the rules of the road. Do not handle your phone while you drive.

Privacy: Pull Over collects no data.
```

"QNX" is not in the name, subtitle or keywords (it is another company's trademark); naming the platform in the description is a plain statement of fact.

### Review notes

```
Pull Over shows the warning state of a prototype car computer (for Deaf and hard-of-hearing drivers) on the phone. No account and no car are needed to review it.

To review the main flow without a car:
1. Open the app. On the Live tab, tap Play demo drive.
2. Allow or decline notifications (either works).
3. The demo plays a recording of the car computer's own warnings from a bench test. The warning screen identifies the replay and its source ("REPLAY" and "Recorded QNX run"), and the Lock Screen Live Activity shows REPLAY. SIREN fills the screen with PULL OVER RIGHT. The test stops the stereo and plays the same siren clip again. The two clips produce three logged warning episodes because SIREN returns after CLEARING in the second clip. The demo ends by itself and says "Demo drive finished".
4. During the demo, tap Details to see where the recording came from. End demo stops it between full-screen warnings.
5. The Log tab lists each siren from the demo, labelled REPLAY and "Replayed". Swipe to delete, or Delete all.
6. Settings shows the alert permissions, the privacy policy and "Feel the siren pattern" (haptics).

Pairing requires access to the prototype QNX bridge, which is not available for review. Without it, Pair with a car shows "Pairing refused" for an address outside the local network, or "No answer" for a local address. Pairing can trigger the local network question. The camera question appears when the pairing screen opens on a device with a camera.

The app needs no taps during a drive. The car computer it pairs with is a prototype built for a hackathon; the app itself is complete. The app says "Advisory only. Do not handle your phone while you drive."

The review path has committed simulator UI tests (ReviewerPathUITests).
```

## 4. Screenshots

Taken by `PullOverUITests/AppStoreScreenshots.swift`, which waits for each state of the real demo drive and then takes the screenshot. All seven are from build 4 (a Debug build of the same app code, because the test opens screens with debug launch arguments; iPhone 18 Pro Max on iOS 27.2 and iPhone 14 Plus on iOS 26.5, taken 11 Dec 2026), because build 4 changes words they show (the advisory line and the SIREN and LISTENING lines). The image files are kept outside the repository.

| File | 6.9-inch (1320 x 2868, iPhone 18 Pro Max) | 6.5-inch (1284 x 2778, iPhone 14 Plus) |
|---|---|---|
| `01-home.png`: Pair with your car, then pair or play the demo (the advisory line is below the fold) | yes | yes |
| `02-demo-listening.png`: LISTENING, "No siren warning.", with REPLAY and "Recorded QNX run" | yes | yes |
| `03-siren.png`: SIREN, PULL OVER RIGHT | yes | yes |
| `04-siren-stereo-gone.png`: SIREN again after the stereo reference was lost, with the notice "Stereo reference lost. Using unfiltered input". The input was a recorded clip, not a microphone | yes | yes |
| `05-details.png`: Details with the replay source | yes | yes |
| `06-settings.png`: Settings | yes | yes |
| `07-drive-log.png`: the drive log after the demo, each siren labelled REPLAY and "Replayed" | yes | yes |

Suggested order for the listing: 03, 04, 01, 02, 07, 05. The app is iPhone only (`UIDeviceFamily` [1]), so no iPad screenshots are needed.

No screenshot shows a time reading from the recording. In a demo drive the app says "Sound: fresh" or "Sound: late", Details says "In this state: shown live only" and the log says "Replayed", matching the web dash in replay. Every warning screen says "Advisory only." No screen says "Prototype".

To take them again:

```
xcrun simctl status_bar <udid> override --time 9:41 --batteryState charged --batteryLevel 100 --wifiBars 3 --cellularMode active --cellularBars 4
TEST_RUNNER_PO_SCREENSHOTS=1 xcodebuild test -project PullOver.xcodeproj -scheme PullOver \
  -destination 'platform=iOS Simulator,id=<udid>' -only-testing:PullOverUITests/AppStoreScreenshots
xcrun xcresulttool export attachments --path <result>.xcresult --output-path <folder>
```

## 5. Pre-submission audit

Checked against the pre-submission checklist on 11 Dec 2026, then again after a Codex claims audit of this file and PRIVACY.md, and again for builds 2, 3 and 4. The test cases are committed, and `PullOverCore` runs in CI. For build 4 the simulator test runs, the signing checks, the physical-device launch and the upload have committed receipts in `evidence/ios/app-store-build-4/`; for earlier builds they have none. 57 items: PASS 29, FAIL then FIXED 10 (items 2, 3, 7, 9, 20, 21, 54, 55, 56, 57; item 21 is fixed by item 2's change), N/A 11, ACCEPTED 1, OPEN 6 (answers due in App Store Connect or before submitting).

| # | Item | Result | Evidence |
|---|---|---|---|
| 1 | Clean install, signed out, first minute | PASS | `ReviewerPathUITests.testColdLaunchOffersTheDemoDriveAndSaysAdvisoryOnly`; build 4 receipts in `evidence/ios/app-store-build-4/tests-*.log` |
| 2 | Main feature works with no account and no car | FIXED | was a PLACEHOLDER replay; now the recorded QNX run (aeef39a); `DemoDriveTests`, demo UI tests |
| 3 | Demo shows its source and never LIVE | FIXED | `ReplayFile.parse` sets REPLAY on every object (`Replay.swift`); the warning screen shows "REPLAY" and "Recorded QNX run"; the drive log marks replayed warnings; the Lock Screen Live Activity shows REPLAY; the minimal Dynamic Island draws only the shape (REPLAY is in its VoiceOver label). Demo drive-log rows showed "Link live"; they now show no link status (4359b98) |
| 4 | Backend live for the review window | N/A | no backend; the demo is bundled; pairing is local network only |
| 5 | Review notes with the tap path | PASS | section 3 |
| 6 | App Review contact phone (+1 ...) | OPEN | entered in App Store Connect |
| 7 | Privacy manifest, required-reason APIs | FIXED | was missing; `PullOver/PrivacyInfo.xcprivacy` (4fd071f); `ReleaseConfigTests` scans the shipped sources |
| 8 | Privacy label matches runtime, every SDK | PASS | no third-party SDKs; nothing is sent to the developer; "Data Not Collected" |
| 9 | Privacy policy reachable inside the app | FIXED | Settings, Privacy card (081b793); the UI test finds the link. The page opened signed out on 11 Dec 2026 (HTTP 200, policy text, no committed receipt) |
| 10 | Privacy policy URL in App Store Connect | PASS | the URL opens signed out (HTTP 200); it goes into App Store Connect |
| 11 | Support URL with a real contact | OPEN | the GitHub issues page; an email address is the alternative |
| 12 | Export compliance | PASS | `ITSAppUsesNonExemptEncryption` false (`Info.plist`); binary has no bundled crypto (section 1) |
| 13 | France availability | OPEN | excluding France is recommended, because the app declares NO |
| 14 | Camera permission string names the feature | PASS | "only to scan the pairing code shown on the car's dash" (`Info.plist`); asked when the pairing screen opens (`QRScanPanel.swift`) |
| 15 | Local network permission string | PASS | "reads the warning state from the car computer on your local network" (`Info.plist`) |
| 16 | Notifications | PASS | asked at the first drive (`DriveSession.swift`, `begin`); time-sensitive entitlement in the store profile |
| 17 | Pre-permission screens use Continue, never Allow | N/A | the app has none |
| 18 | ATS | PASS | `NSAllowsLocalNetworking` only; no arbitrary loads (`ReleaseConfigTests`) |
| 19 | Bonjour services | N/A | no Bonjour; the address is scanned or typed |
| 20 | Screenshots from this build, every device family | FIXED | the earlier IPA declared iPhone and iPad (`UIDeviceFamily` [1, 2]), which needs iPad screenshots; every target is iPhone only now (2930734, `ReleaseConfigTests.everyTargetIsIPhoneOnly`); iPhone screenshots in section 4 |
| 21 | No placeholder text or files | FIXED with item 2 | no placeholder replay and no placeholder words on the shipped demo path (`DemoDriveTests.noPlaceholderReplayIsBundled`). The code still holds the labels it would show for a placeholder replay; none is bundled |
| 22 | App name 30 characters or fewer | PASS | "Pull Over", 9; no app of that name found in the US store search |
| 23 | No mention of another platform | PASS | no "Android" in the app or the listing text |
| 24 | No hidden or remote-enabled features | PASS | `DebugLaunch` is `#if DEBUG`; no debug strings in the release binary |
| 25 | Account deletion, Sign in with Apple | N/A | no accounts |
| 26 | Personal data to a third-party AI | N/A | the app sends nothing to any AI service |
| 27 | In-app purchases | N/A | free, none |
| 28 | User-generated content | N/A | none |
| 29 | Distribution build settings | PASS | 0.1.0 (4), Release, Xcode 27.2, iOS 27.2 SDK, `get-task-allow` false, distribution-signed, `codesign --verify --deep --strict` passes (`evidence/ios/app-store-build-4/signing-build-4.log`) |
| 30 | The exact archived build on a physical iPhone | PASS (with a stated limit) | the development export of the build 4 archive (executable byte-identical without the signature) was installed with no saved data, launched with `devicectl`, and kept the same process for 20 s with no crash log (`evidence/ios/app-store-build-4/device-cold-launch.log`). The app's screen was not observed: the phone was in use by another app (section 6) |
| 31 | VoiceOver labels | PASS | the warning is one VoiceOver element with the state word, action, line and notices (`WarningBoard.swift`, `main`); chip rows and buttons are labelled; the UI tests reach the controls they use (Play demo drive, Details, Close, End demo drive, Pair with a car, Car address, Check and pair, Cancel, Settings, Privacy policy, Get help) by their labels |
| 32 | Dynamic Type | PASS | brand screens use the type scale; the warning screen scales its small text up to a cap (`BoardMetrics.textScale`) |
| 33 | Never colour alone | PASS | every state has a word, a shape and a tone (`WarningBoard.swift` header, `StateShapes.swift`) |
| 34 | Reduce Motion | PASS | the alert frame is solid and the launch curtain is skipped |
| 35 | No medical or safety certification claim | PASS | none in the app or the listing |
| 36 | Advisory wording, and no "Prototype" (guideline 2.2) | PASS | Stephen asked on 11 Dec 2026 to remove "Prototype, not for real-world use" from the app. Live tab and Settings: "Advisory only. Do not handle your phone while you drive."; every warning screen: "Advisory only."; `theAdvisoryLineIsAdvisoryOnly` and the UI tests assert no "Prototype"; not in the build 4 binary |
| 37 | Icon has no alpha | PASS | the default and dark 1024 px icons are RGB with no alpha channel; the tinted variant has alpha, as tinted icons do |
| 38 | Content rights | PASS | answer Yes (third-party content, with rights): two SIL OFL 1.1 fonts with their licence files; the recording is the project's own |
| 39 | Age rating | PASS | 4+ (no restricted content) |
| 40 | Empty, loading and error states | PASS | "No sirens yet"; pairing "No answer" and "Pairing refused"; LINK LOST and LINK ERROR screens |
| 41 | Denied permissions | PASS | camera off: type the address; notifications and Live Activity off: shown in Settings |
| 42 | Lock, app switch, lost connection | PASS (with a stated limit) | LINK LOST after the configured silence limit (`LinkMonitor.silenceLimitMs`), with "Watch the dash"; iOS suspends the app soon after it leaves the screen (README, Limits) |
| 43 | Oldest supported OS | OPEN | minimum iOS 18.0; the lowest tested is iOS 26.5 (iPhone 16e simulator). Run `ReviewerPathUITests` on an iOS 18 runtime, or raise the deployment target |
| 44 | Third-party SDK privacy manifests and signatures | N/A | no third-party SDKs |
| 45 | Social media capability question | N/A | answer No |
| 46 | iPad | N/A | iPhone only (`UIDeviceFamily` [1]); on an iPad it runs as an iPhone app |
| 47 | EU trader status (DSA) | OPEN | answered in App Store Connect |
| 48 | Background modes | N/A | none declared; a short background task only |
| 49 | Unused permission requests | ACCEPTED | the notification request also asks for badge, which the app never sets (`AlertNotifier.swift`). It adds no prompt of its own; left as is for this build |
| 50 | Live Activity | PASS | `NSSupportsLiveActivities`; ends at drive end and on launch |
| 51 | Guideline 2.2 and 1.4 risk | OPEN | see section 7 |
| 52 | Plain words, no em dashes, no curly quotes on screen | PASS | `PresenterTests.noDashesOrCurlyQuotesAnywhere`, `DemoDriveTests` |
| 53 | Source NONE ("No input") from the car | PASS | contract vector `source_none` (aef87af) |
| 54 | Privacy policy matches the code | FIXED | five statements corrected after a Codex claims audit: backups, the code sent to the car, Keychain after deletion, what works without each permission, what the log stores (e07d8dc) |
| 55 | No millisecond figures from the recording | FIXED | a demo drive shows no time reading: "Sound: fresh/late" (late uses the PREREG late-block rule, as `web/shared/blocks.ts`), Details "shown live only", log rows "Replayed", Live Activity "Sound: fresh/late" (d49f057, 4792976; `ReplayWordsTests` checks every frame of the shipped run). A live drive keeps the readings |
| 56 | No "safety system" wording | FIXED | the app says "Advisory only." (b69e2d6; `PresenterTests.theAdvisoryLineIsAdvisoryOnly`); not in the binary |
| 57 | Notices promise only what is true | FIXED | a filmed run showed that with the AI helper stopped, a siren mixed under music raised no warning. The notices are now the web dash's words: "AI check offline. The audio detector runs without it" and "Stereo reference lost. Using unfiltered input" (931255a, b6f995c; `aiOfflineAndRefLostAreNoticesNotStates` fails on "warnings still work" or "raw mic"); neither old phrase is in the build 3 binary |

## 6. Physical iPhone

- Build 4 (`evidence/ios/app-store-build-4/device-cold-launch.log`): the development export of the archive was installed on an iPhone 17 Pro with no saved data and launched with `devicectl`. The process stayed up (same pid at 4, 10, 15 and 20 s) and the device holds no Pull Over crash log. A screenshot right after showed another app in the foreground (the phone was in use), so the app's own screen and the demo drive were not observed on the phone.
- The live QNX bridge was read by the app on an iPhone 17 Pro over Wi-Fi (`evidence/ios/physical-iphone/`). With the app open, the phone showed the SIREN screen each time a recorded siren played in the guest. Before that, only the iOS Simulator had read it (`evidence/ios/live-bridge/`).
- Not yet checked on a physical iPhone: the demo drive on screen, haptics feel, camera scanning, the Dynamic Island, and the local network prompt. The Lock Screen showed SIREN in one take and not in the other (cause not known).

## 7. Review risks

- **Guideline 2.2 (demos and betas belong in TestFlight).** From build 4 the app does not say "Prototype" anywhere; it says "Advisory only." The listing description and review notes still name the car computer as a prototype. The app itself is complete; the prototype is the car computer it pairs with. If App Review rejects on 2.2, the reply is one Resolution Center message with that explanation and a screen recording of the demo drive.
- **Guideline 1.4 (physical harm) and driving.** The app needs no taps during a drive, and the description says not to handle the phone while driving.
- **Name.** The App Store record is named "Pull Over: Siren Alerts".

## 8. Submitting

1. Select the processed build on the 0.1.0 version page.
2. Choose the release option. **Manually release this version** is recommended, so the app goes live only when the developer chooses.
3. Press Add for Review, then Submit for Review. Confirm the status reads "Waiting for Review".
