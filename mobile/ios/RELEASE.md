# Pull Over for iPhone: App Store release

Status on 11 Dec 2026: **build 3 is the one to upload.** It is archived, exported and checked, and it is **not uploaded and not submitted**. Only Stephen uploads it, submits it for review and picks the release option. Builds 1 and 2 were never uploaded; they are set aside in `~/dev/_release/pull-over/superseded-build-1/` and `superseded-build-2/` and must not be used.

## 1. The build

| Item | Value |
|---|---|
| Version and build | **0.1.0 (3)** |
| Code | commit `b6f995c` on `lane/ios-release-3`. Later commits change only this file |
| Archive | `~/dev/_release/pull-over/PullOver-0.1.0-3.xcarchive` (this Mac only, not in the repo), created 11 Dec 2026 05:03 EST |
| App Store IPA | `~/dev/_release/pull-over/export-appstore-3/PullOver.ipa`, 1,820,759 bytes, SHA-256 `1c4c43763f60432c2fd2f7e386acc525fe64d31a1953d0e990a3cfb3760bf644` |
| Development IPA, same archive | `~/dev/_release/pull-over/export-development-3/PullOver.ipa` (for a physical iPhone; its executable without the signature is byte-identical to the App Store one) |
| Toolchain | Xcode 27.2 (27B52), iOS 27.2 SDK, minimum iOS 18.0, arm64, iPhone only (`UIDeviceFamily` [1] in the app and the extension) |
| Signing | Apple Distribution (team Y8XVCMLQCZ), "iOS Team Store Provisioning Profile" for the app and the Live Activity extension. Entitlements: time-sensitive notifications; `get-task-allow` false |
| Bundle ids | `com.stephensookra.pullover`, `com.stephensookra.pullover.LiveActivity` (both registered by Xcode on 11 Dec 2026) |

Rebuild the same way:

```
cd mobile/ios
xcodebuild archive -project PullOver.xcodeproj -scheme PullOver -configuration Release \
  -destination 'generic/platform=iOS' -archivePath ~/dev/_release/pull-over/PullOver-0.1.0-3.xcarchive \
  -allowProvisioningUpdates
cd ~/dev/_release/pull-over
xcodebuild -exportArchive -archivePath PullOver-0.1.0-3.xcarchive -exportPath export-appstore-3 \
  -exportOptionsPlist ExportOptions-appstore.plist -allowProvisioningUpdates
```

`ExportOptions-appstore.plist` is method `app-store-connect`, destination `export`, automatic signing, team Y8XVCMLQCZ, upload symbols on. The export uses Xcode's signed-in account and the local Apple Distribution certificate. The App Store Connect API key cannot do it: it has no access to cloud-managed distribution certificates. A new build needs a new build number (`CURRENT_PROJECT_VERSION` in `project.yml`, then `xcodegen generate`).

### What was checked in the archived binary

- The bundled demo drive is the recorded QNX run, SHA-256 `8c8c7ffd...` (the hash `DemoDrive.sha256` pins). No placeholder file.
- `PrivacyInfo.xcprivacy` is in the app: UserDefaults with reason CA92.1, no tracking, no collected data.
- No bundled crypto: no OpenSSL or BoringSSL strings, no CommonCrypto or SecKey imports in the app or the extension. The app speaks plain HTTP on the local network and keeps the pairing code in the Keychain (`SecItem*` only).
- No debug code: none of the `-po-` launch arguments, `DebugLaunch` or the in-app Live Activity gallery is in the binary.
- The only URLs in the binary are the privacy policy and the support page.
- `codesign --verify --deep --strict` passes on this Mac.
- `UIDeviceFamily` is [1] (iPhone) in the app and the extension. An earlier archive said [1, 2]; fixed in 2930734.
- `CFBundleVersion` is 3 in the app and the extension.
- The notices read "AI check offline. The audio detector runs without it" and "Stereo reference lost. Using unfiltered input"; "warnings still work" and "raw mic" are not in the binary.
- The words "safety system" are not in either binary; "Advisory only" is.

## 2. Before Stephen uploads

1. **The privacy policy URL** opens now (PR #19 is merged): https://github.com/StephenSook/pull-over/blob/main/mobile/ios/PRIVACY.md
2. **Create the app record** (none exists yet; the App Store Connect API cannot create one). App Store Connect, Apps, +, New App:
   - Platform iOS, Name **Pull Over**, Primary language English (U.S.)
   - Bundle ID `com.stephensookra.pullover`, SKU `pullover-ios`, User access Full
3. **Upload** the IPA. The API key's private key stays in `~/.appstoreconnect/private_keys`, where `altool` finds it by its id; it is never printed. The issuer id comes from the Keychain.

```
cd ~/dev/_release/pull-over
ASC_ISSUER_ID="$(security find-generic-password -s asc-issuer-id -w)"
xcrun altool --validate-app -f export-appstore-3/PullOver.ipa --api-key 2V4MZFQBMF --api-issuer "$ASC_ISSUER_ID"
xcrun altool --upload-app -f export-appstore-3/PullOver.ipa --api-key 2V4MZFQBMF --api-issuer "$ASC_ISSUER_ID"
```

   Check the exit code and the "No errors uploading" line. An accepted upload is not a processed build: wait until the build shows in App Store Connect (TestFlight tab) as ready, then select it on the version page.

## 3. App Store Connect metadata

Write nothing in the listing that the fact sheet does not support. In particular: the iPhone app has no committed run against the QNX bridge, so the listing describes what the app does and offers the demo drive. It never says the app was tested in a car or against the car computer.

| Field | Value |
|---|---|
| Name (30 max) | Pull Over |
| Subtitle (30 max) | Siren warnings you can see |
| Category | Primary: Utilities. Secondary: Navigation (optional) |
| Price | Free |
| Availability | All countries and regions except France (see export compliance) |
| Age rating | Answer "None" to every content question: 4+ |
| Support URL | https://github.com/StephenSook/pull-over/issues |
| Privacy Policy URL | https://github.com/StephenSook/pull-over/blob/main/mobile/ios/PRIVACY.md |
| Marketing URL | Leave empty, or the project site when it is live |
| Copyright | 2026 Stephen Sookra |
| App Privacy | Data Not Collected |
| Content rights | Yes, it contains third-party content, and you have the rights: two fonts (Barlow Condensed, Inter Tight) under SIL OFL 1.1, with their licence files in the app. The demo drive is our own recording |
| Export compliance | Build 3 sets `ITSAppUsesNonExemptEncryption` to NO in the Info.plist. App Store Connect's response is not recorded here. The app uses only encryption built into iOS (no HTTPS of its own at all) |
| Sign-in | Not required |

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

Do not put "QNX" in the name, subtitle or keywords (it is another company's trademark); naming the platform in the description is a plain statement of fact.

### Review notes

```
Pull Over shows the warning state of a prototype car computer (for Deaf and hard-of-hearing drivers) on the phone. No account and no car are needed to review it.

To review the main flow without a car:
1. Open the app. On the Live tab, tap Play demo drive.
2. Allow or decline notifications (either works).
3. The demo plays a recording of the car computer's own warnings from a bench test. The warning screen identifies the replay and its source ("REPLAY" and "Recorded QNX run"), and the Lock Screen Live Activity shows REPLAY. The replay shows two warning episodes in order: SIREN fills the screen with PULL OVER RIGHT, then the test kills the stereo process and the same siren clip is shown again. The demo ends by itself and says "Demo drive finished".
4. During the demo, tap Details to see where the recording came from. End demo stops it between full-screen warnings.
5. The Log tab lists each siren from the demo, labelled REPLAY and "Replayed". Swipe to delete, or Delete all.
6. Settings shows the alert permissions, the privacy policy and "Feel the siren pattern" (haptics).

Pairing requires access to the prototype QNX bridge, which is not available for review. Without it, Pair with a car shows "Pairing refused" for an address outside the local network, or "No answer" for a local address. Pairing can trigger the local network question. The camera question appears when the pairing screen opens on a device with a camera.

The app needs no taps during a drive. It is a prototype for a hackathon and is labelled "Prototype, not for real-world use" in the app.

The review path has committed simulator UI tests (ReviewerPathUITests).
```

Contact for App Review: Stephen's name, email and phone in international format (+1 ...).

## 4. Screenshots

Screenshot 04 was retaken from build 3 (Debug, same code as the archive, commit `b6f995c`), because it shows the stereo notice whose words changed. The other six were taken from build 2 (commit `3a4bcff`); build 3 changes nothing they show (the recording never has the AI check offline). All were taken by `PullOverUITests/AppStoreScreenshots.swift`, which waits for each state of the real demo drive and then takes the screenshot. Kept outside the repo in `~/dev/_release/pull-over/screenshots/`.

| File | 6.9-inch (1320 x 2868, iPhone 18 Pro Max) | 6.5-inch (1284 x 2778, iPhone 14 Plus) |
|---|---|---|
| `01-home.png`: pair or play the demo, "Prototype, not for real-world use" | yes | yes |
| `02-demo-listening.png`: LISTENING with REPLAY and "Recorded QNX run" | yes | yes |
| `03-siren.png`: SIREN, PULL OVER RIGHT | yes | yes |
| `04-siren-stereo-gone.png` (build 3): SIREN again after the stereo reference was lost, with the notice "Stereo reference lost. Using unfiltered input". The input was a recorded clip, not a microphone | yes | yes |
| `05-details.png`: Details with the replay source | yes | yes |
| `06-settings.png`: Settings | yes | yes |
| `07-drive-log.png`: the drive log after the demo, each siren labelled REPLAY and "Replayed" | yes | yes |

Suggested order for the listing: 03, 04, 01, 02, 07, 05. The app is iPhone only (`UIDeviceFamily` [1]), so no iPad screenshots are needed.

No screenshot shows a time reading from the recording. In a demo drive the app says "Sound: fresh" or "Sound: late", Details says "In this state: shown live only" and the log says "Replayed" (the coordinator's decision, matching the web dash). Every warning screen says "Prototype. Advisory only."

To take them again:

```
xcrun simctl status_bar <udid> override --time 9:41 --batteryState charged --batteryLevel 100 --wifiBars 3 --cellularMode active --cellularBars 4
xcodebuild test -project PullOver.xcodeproj -scheme PullOver -destination 'platform=iOS Simulator,id=<udid>' \
  -only-testing:PullOverUITests/AppStoreScreenshots TEST_RUNNER_PO_SCREENSHOTS=1
xcrun xcresulttool export attachments --path <result>.xcresult --output-path <folder>
```

## 5. Pre-submission audit

Checked against the pre-submission checklist on 11 Dec 2026, then again after a Codex claims audit of this file and PRIVACY.md, and again for builds 2 and 3. The test cases are committed. The simulator, physical-device and signing checks below were run on this Mac and have no committed run receipt, and App Store Connect's responses are not recorded. 57 items: PASS 28, FAIL then FIXED 10 (items 2, 3, 7, 9, 20, 21, 54, 55, 56, 57; item 21 is fixed by item 2's change), N/A 11, ACCEPTED 1, OPEN 7 (decisions or steps for Stephen, section 7).

| # | Item | Result | Evidence |
|---|---|---|---|
| 1 | Clean install, signed out, first minute | PASS | `ReviewerPathUITests.testColdLaunchOffersTheDemoDriveAndSaysPrototype` (committed test case. Run on this Mac on three simulators, no committed receipt) |
| 2 | Main feature works with no account and no car | FIXED | was a PLACEHOLDER replay; now the recorded QNX run (aeef39a); `DemoDriveTests`, demo UI tests |
| 3 | Demo shows its source and never LIVE | FIXED | `ReplayFile.parse` sets REPLAY on every object (`Replay.swift`); the warning screen shows "REPLAY" and "Recorded QNX run"; the drive log marks replayed warnings; the Lock Screen Live Activity shows REPLAY; the minimal Dynamic Island draws only the shape (REPLAY is in its VoiceOver label). Demo drive-log rows showed "Link live"; they now show no link status (4359b98) |
| 4 | Backend live for the review window | N/A | no backend; the demo is bundled; pairing is local network only |
| 5 | Review notes with the tap path | PASS | section 3 |
| 6 | App Review contact phone (+1 ...) | OPEN | Stephen fills it in |
| 7 | Privacy manifest, required-reason APIs | FIXED | was missing; `PullOver/PrivacyInfo.xcprivacy` (4fd071f); `ReleaseConfigTests` scans the shipped sources |
| 8 | Privacy label matches runtime, every SDK | PASS | no third-party SDKs; nothing is sent to the developer; "Data Not Collected" |
| 9 | Privacy policy reachable inside the app | FIXED | Settings, Privacy card (081b793); the UI test finds the link. The page opened signed out on 11 Dec 2026 (HTTP 200, policy text, checked on this Mac, no committed receipt) |
| 10 | Privacy policy URL in App Store Connect | PASS | the URL opens signed out (HTTP 200); Stephen pastes it into App Store Connect |
| 11 | Support URL with a real contact | OPEN | GitHub issues; Stephen may prefer an email address |
| 12 | Export compliance | PASS | `ITSAppUsesNonExemptEncryption` false (`Info.plist`); binary has no bundled crypto (section 1) |
| 13 | France availability | OPEN | exclude France, per the standing rule for apps that declare NO |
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
| 29 | Distribution build settings | PASS | 0.1.0 (3), Release, Xcode 27.2, iOS 27.2 SDK, `get-task-allow` false, distribution-signed, `codesign --verify` passes (checked on this Mac, no committed receipt) |
| 30 | The exact archived build on a physical iPhone (HR260) | OPEN | build 3 is installed on Stephen's iPhone; Stephen does the cold launch on build 3 (section 6) |
| 31 | VoiceOver labels | PASS | the warning is one VoiceOver element with the state word, action, line and notices (`WarningBoard.swift`, `main`); chip rows and buttons are labelled; the UI tests reach the controls they use (Play demo drive, Details, Close, End demo drive, Pair with a car, Car address, Check and pair, Cancel, Settings, Privacy policy, Get help) by their labels |
| 32 | Dynamic Type | PASS | brand screens use the type scale; the warning screen scales its small text up to a cap (`BoardMetrics.textScale`) |
| 33 | Never colour alone | PASS | every state has a word, a shape and a tone (`WarningBoard.swift` header, `StateShapes.swift`) |
| 34 | Reduce Motion | PASS | the alert frame is solid and the launch curtain is skipped |
| 35 | No medical or safety certification claim | PASS | none in the app or the listing |
| 36 | "Prototype, not for real-world use" visible | PASS | Live tab, Settings; short form on every warning screen; UI tests |
| 37 | Icon has no alpha | PASS | the default and dark 1024 px icons are RGB with no alpha channel; the tinted variant has alpha, as tinted icons do |
| 38 | Content rights | PASS | answer Yes (third-party content, with rights): two SIL OFL 1.1 fonts with their licence files; the recording is our own |
| 39 | Age rating | PASS | 4+ (no restricted content) |
| 40 | Empty, loading and error states | PASS | "No sirens yet"; pairing "No answer" and "Pairing refused"; LINK LOST and LINK ERROR screens |
| 41 | Denied permissions | PASS | camera off: type the address; notifications and Live Activity off: shown in Settings |
| 42 | Lock, app switch, lost connection | PASS (with a stated limit) | LINK LOST after the configured silence limit (`LinkMonitor.silenceLimitMs`), with "Watch the dash"; iOS suspends the app soon after it leaves the screen (README, Limits) |
| 43 | Oldest supported OS | OPEN | minimum iOS 18.0; no iOS 18 simulator on this Mac; the lowest tested is iOS 26.5 (iPhone 16e). Install an iOS 18 runtime and run `ReviewerPathUITests`, or raise the deployment target |
| 44 | Third-party SDK privacy manifests and signatures | N/A | no third-party SDKs |
| 45 | Social media capability question | N/A | answer No |
| 46 | iPad | N/A | iPhone only (`UIDeviceFamily` [1]); on an iPad it runs as an iPhone app |
| 47 | EU trader status (DSA) | OPEN | Stephen answers in App Store Connect |
| 48 | Background modes | N/A | none declared; a short background task only |
| 49 | Unused permission requests | ACCEPTED | the notification request also asks for badge, which the app never sets (`AlertNotifier.swift`). It adds no prompt of its own; left as is for this build |
| 50 | Live Activity | PASS | `NSSupportsLiveActivities`; ends at drive end and on launch |
| 51 | Guideline 2.2 and 1.4 risk | OPEN, see section 7 | |
| 52 | Plain words, no em dashes, no curly quotes on screen | PASS | `PresenterTests.noDashesOrCurlyQuotesAnywhere`, `DemoDriveTests` |
| 53 | Source NONE ("No input") from the car | PASS | contract vector `source_none` (aef87af) |
| 54 | Privacy policy matches the code | FIXED | five statements corrected after a Codex claims audit: backups, the code sent to the car, Keychain after deletion, what works without each permission, what the log stores (e07d8dc) |
| 55 | Fact sheet: millisecond figures from the recording | FIXED | a demo drive shows no time reading: "Sound: fresh/late" (late uses the PREREG late-block rule, as `web/shared/blocks.ts`), Details "shown live only", log rows "Replayed", Live Activity "Sound: fresh/late" (d49f057, 4792976; `ReplayWordsTests` checks every frame of the shipped run). A live drive keeps the readings |
| 56 | Fact sheet: "safety system" | FIXED | the app says "Advisory only." (b69e2d6; `PresenterTests.theAdvisoryLineIsAdvisoryOnly`); not in the binary |
| 57 | Notices promise only what is true | FIXED | a filmed run showed that with the AI helper stopped, a siren mixed under music raised no warning. The notices are now the web dash's words: "AI check offline. The audio detector runs without it" and "Stereo reference lost. Using unfiltered input" (931255a, b6f995c; `aiOfflineAndRefLostAreNoticesNotStates` fails on "warnings still work" or "raw mic"); neither old phrase is in the build 3 binary |

## 6. Physical iPhone

These are notes from the session on this Mac, not committed run records. The committed record does not establish a completed physical build-3 run, a live QNX connection, or App Store Connect's response.

- 11 Dec 2026 00:12 EST: a development copy of an earlier build of this app installed on Stephen's iPhone 17 Pro (iOS 27.2.1, over the local network), cold-launched, and was still running 8 s later.
- 01:28 EST: build 2's development copy was installed; it was never launched (phone locked). Build 2 is superseded.
- 05:09 EST: the development re-export of **build 3** (its executable without the signature is byte-identical to the App Store IPA's) replaced it on that iPhone, with no saved data. The phone reports Pull Over 0.1.0 (3). Its launch was refused because the phone was locked.
- **Stephen does the HR260 check on build 3, not on builds 1 or 2:** unlock the iPhone, open Pull Over, tap Play demo drive, watch it reach SIREN and "Demo drive finished", and feel the haptic pattern. Write the result here.
- Not yet checked on a physical iPhone: haptics feel, camera scanning, the Lock Screen alert, the Dynamic Island, the local network prompt, and any link to the car computer. The review notes and the listing say nothing about a physical iPhone until the app has run against the car computer.

## 7. What Stephen still has to decide or do

Decided for you by the coordinator: a demo drive shows no millisecond figures (it says "Sound: fresh" or "Sound: late"); the app says "Advisory only." instead of "Advisory, not a safety system."; and the two notices use the web dash's words ("AI check offline. The audio detector runs without it", "Stereo reference lost. Using unfiltered input"). Everything below is yours.

1. **Check build 3 on your iPhone.** It is already installed. Unlock the phone, open Pull Over and play the demo drive (section 6). Do this before you upload.
2. **Make the app record.** In App Store Connect, add a new iOS app: name Pull Over, language English (U.S.), bundle ID `com.stephensookra.pullover`, SKU `pullover-ios`.
3. **Upload build 3.** Run the two commands in section 2. Use `export-appstore-3`, never a superseded folder.
4. **Pick the release option.** We recommend "Manually release this version", so the app goes live only when you choose.
5. **Support link.** Is the GitHub issues page fine, or do you want an email address there?
6. **France.** Leave France out of the countries? We recommend yes, because the app declares no export encryption.
7. **EU trader question.** App Store Connect asks if you are a trader in the EU. Answer it yourself; it decides what contact details the EU listing shows.
8. **App Review contact.** Give your name, email and a phone number that starts with +1.
9. **Category.** Utilities, as we suggest, or another?
10. **Oldest iOS.** The app says it runs on iOS 18, but it was tested only down to iOS 26.5. Keep iOS 18 untested, test it on an iOS 18 simulator, or raise the minimum to iOS 26?
11. **"Prototype" and Apple's demo rule.** Apple can reject apps that look like demos (guideline 2.2). The app says "Prototype, not for real-world use." Keep it and accept that risk? If Apple rejects for it, answer once: the app is complete, and the prototype is the car computer.
12. **Driving.** Apple checks apps used while driving (guideline 1.4). The app needs no taps during a drive, and the description says not to handle the phone. Fine as it is?
13. **Name taken?** If App Store Connect says "Pull Over" is taken, use "Pull Over: Siren Alerts"?
14. **Submit.** Only you press Submit for Review (section 8).

## 8. Submitting (Stephen only)

1. Select the processed build on the 0.1.0 version page.
2. Choose the release option. **Manually release this version** is recommended, so the app goes live only when you choose.
3. Press Add for Review, then Submit for Review. Confirm the status reads "Waiting for Review".
