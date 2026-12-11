# Pull Over for iPhone: App Store release

Status on 11 Dec 2026: the build is archived, exported and checked. It is **not uploaded and not submitted**. Only Stephen submits it for review and picks the release option.

## 1. The build

| Item | Value |
|---|---|
| Version and build | 0.1.0 (1) |
| Code | commit `e07d8dc` on `lane/ios-release`. Later commits change only this file |
| Archive | `~/dev/_release/pull-over/PullOver-0.1.0-1.xcarchive` (this Mac only, not in the repo), created 11 Dec 2026 00:55 EST |
| App Store IPA | `~/dev/_release/pull-over/export-appstore/PullOver.ipa`, 1,820,751 bytes, SHA-256 `498da8865e6db4e1bc2cad55fc130d48ff2da46317e11a80d2ce6482a402e439` |
| Development IPA, same archive | `~/dev/_release/pull-over/export-development/PullOver.ipa` (for a physical iPhone; its executable without the signature is byte-identical to the App Store one) |
| Toolchain | Xcode 27.2 (27B52), iOS 27.2 SDK, minimum iOS 18.0, arm64, iPhone only (`UIDeviceFamily` [1] in the app and the extension) |
| Signing | Apple Distribution (team Y8XVCMLQCZ), "iOS Team Store Provisioning Profile" for the app and the Live Activity extension. Entitlements: time-sensitive notifications; `get-task-allow` false |
| Bundle ids | `com.stephensookra.pullover`, `com.stephensookra.pullover.LiveActivity` (both registered by Xcode on 11 Dec 2026) |

Rebuild the same way:

```
cd mobile/ios
xcodebuild archive -project PullOver.xcodeproj -scheme PullOver -configuration Release \
  -destination 'generic/platform=iOS' -archivePath ~/dev/_release/pull-over/PullOver-0.1.0-1.xcarchive \
  -allowProvisioningUpdates
cd ~/dev/_release/pull-over
xcodebuild -exportArchive -archivePath PullOver-0.1.0-1.xcarchive -exportPath export-appstore \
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

## 2. Before Stephen uploads

1. **Merge the PR**, so the privacy policy URL opens: https://github.com/StephenSook/pull-over/blob/main/mobile/ios/PRIVACY.md
2. **Create the app record** (none exists yet; the App Store Connect API cannot create one). App Store Connect, Apps, +, New App:
   - Platform iOS, Name **Pull Over**, Primary language English (U.S.)
   - Bundle ID `com.stephensookra.pullover`, SKU `pullover-ios`, User access Full
3. **Upload** the IPA. The API key's private key stays in `~/.appstoreconnect/private_keys`, where `altool` finds it by its id; it is never printed. The issuer id comes from the Keychain.

```
cd ~/dev/_release/pull-over
ASC_ISSUER_ID="$(security find-generic-password -s asc-issuer-id -w)"
xcrun altool --validate-app -f export-appstore/PullOver.ipa --api-key 2V4MZFQBMF --api-issuer "$ASC_ISSUER_ID"
xcrun altool --upload-app -f export-appstore/PullOver.ipa --api-key 2V4MZFQBMF --api-issuer "$ASC_ISSUER_ID"
```

   Check the exit code and the "No errors uploading" line. An accepted upload is not a processed build: wait until the build shows in App Store Connect (TestFlight tab) as ready, then select it on the version page.

## 3. App Store Connect metadata

Write nothing in the listing that the fact sheet does not support. In particular: the phone has never been connected to the QNX bridge, so the listing describes what the app does and offers the demo drive; it never says the app was tested in a car or against the car computer.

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
| Export compliance | Answered by `ITSAppUsesNonExemptEncryption` = NO in the Info.plist, so App Store Connect does not ask. The app uses only encryption built into iOS (no HTTPS of its own at all) |
| Sign-in | Not required |

Keywords (100 max, 88 used):

```
deaf,hard of hearing,siren,emergency vehicle,driver,alert,visual alert,haptic,accessible
```

Promotional text (170 max):

```
No car needed to see it work: tap Play demo drive to watch a recorded run of the car computer's warnings, labelled REPLAY on every screen.
```

Description:

```
Pull Over is the phone companion to a prototype car computer for Deaf and hard-of-hearing drivers. When the car computer detects an emergency siren in the cabin sound, it raises a warning you can see. This app shows that warning on your phone.

The car computer decides every warning. The app only shows its decision:
- The state as a word, a shape and a colour, never colour alone.
- SIREN fills the screen, with the side to pull over to as the biggest words.
- A strong haptic pattern on the siren screen.
- A Live Activity on the Lock Screen and in the Dynamic Island during a drive.
- A log of each siren, stored on your phone and never sent to us.
- If the link to the car drops, the screen shows LINK LOST and tells you to watch the dash.

No car? Tap Play demo drive. It plays a recording of the car computer's own warnings from a test run (QNX 8.0 in QEMU on a Mac, with sound from files, not a microphone). The app labels it REPLAY while it plays.

Pair with the car computer by scanning the code on its dash, or by typing its address on your local network. No account and no cloud: the app talks only to the car computer address you give it.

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
3. The demo plays a recording of the car computer's own warnings from a test run. Every app screen shows the REPLAY and "Recorded QNX run" labels; the Lock Screen Live Activity shows REPLAY. About 12 seconds in, SIREN fills the screen with PULL OVER RIGHT. Later the stereo process is stopped and the same siren is shown again. The demo ends by itself after about 40 seconds and says "Demo drive finished".
4. During the demo, tap Details to see where the recording came from. End demo stops it between full-screen warnings.
5. The Log tab lists each siren from the demo, labelled REPLAY. Swipe to delete, or Delete all.
6. Settings shows the alert permissions, the privacy policy and "Feel the siren pattern" (haptics).

Pairing with a real car needs the prototype car computer on the same local network. Without it, Pair with a car shows "Pairing refused" for an address outside the local network, or "No answer" for a local address. The local network question appears only when you pair. The camera question appears when the pairing screen opens on a device with a camera.

The app needs no taps during a drive. It is a prototype for a hackathon and is labelled "Prototype, not for real-world use" in the app.

Tested: iOS Simulator iPhone 18 Pro Max and iPhone 14 Plus (iOS 27.2) and iPhone 16e (iOS 26.5).
```

Contact for App Review: Stephen's name, email and phone in international format (+1 ...).

## 4. Screenshots

Taken from this build (Debug, same code as the archive, commit `e07d8dc`) by `PullOverUITests/AppStoreScreenshots.swift`, which waits for each state of the real demo drive and then takes the screenshot. Kept outside the repo in `~/dev/_release/pull-over/screenshots/`.

| File | 6.9-inch (1320 x 2868, iPhone 18 Pro Max) | 6.5-inch (1284 x 2778, iPhone 14 Plus) |
|---|---|---|
| `01-home.png`: pair or play the demo, "Prototype, not for real-world use" | yes | yes |
| `02-demo-listening.png`: LISTENING with REPLAY and "Recorded QNX run" | yes | yes |
| `03-siren.png`: SIREN, PULL OVER RIGHT | yes | yes |
| `04-siren-stereo-gone.png`: SIREN again, "Stereo reference lost, listening on the raw mic" | yes | yes |
| `05-details.png`: Details with the replay source | yes | yes |
| `06-settings.png`: Settings | yes | yes |
| `07-drive-log.png`: the drive log after the demo, each siren labelled REPLAY | yes | yes |

Suggested order for the listing: 03, 04, 01, 02, 07, 05. The app is iPhone only (`UIDeviceFamily` [1]), so no iPad screenshots are needed.

Screenshots 02, 03 and 04 show "Sound age" in milliseconds, and 05 shows "In this state", as the car computer reported them in the recording (the web dash shows the same fields). The fact sheet keeps millisecond figures from the QEMU runs out of public material, so decide before upload: use only 01, 06 and 07, or accept these figures on screenshots (the app shows them in the demo either way).

To take them again:

```
xcrun simctl status_bar <udid> override --time 9:41 --batteryState charged --batteryLevel 100 --wifiBars 3 --cellularMode active --cellularBars 4
xcodebuild test -project PullOver.xcodeproj -scheme PullOver -destination 'platform=iOS Simulator,id=<udid>' \
  -only-testing:PullOverUITests/AppStoreScreenshots TEST_RUNNER_PO_SCREENSHOTS=1
xcrun xcresulttool export attachments --path <result>.xcresult --output-path <folder>
```

## 5. Pre-submission audit

Checked against the pre-submission checklist on 11 Dec 2026, then checked again after a Codex claims audit of this file and PRIVACY.md. 56 items: PASS 27, FAIL then FIXED 7 (items 2, 3, 7, 9, 20, 21 and 54; item 21 is fixed by item 2's change), N/A 11, ACCEPTED 1, OPEN 10 (decisions or steps for Stephen).

| # | Item | Result | Evidence |
|---|---|---|---|
| 1 | Clean install, signed out, first minute | PASS | `ReviewerPathUITests.testColdLaunchOffersTheDemoDriveAndSaysPrototype` on three simulators |
| 2 | Main feature works with no account and no car | FIXED | was a PLACEHOLDER replay; now the recorded QNX run (aeef39a); `DemoDriveTests`, demo UI tests |
| 3 | Demo shows its source and never LIVE | FIXED | `ReplayFile.parse` sets REPLAY on every object (`Replay.swift`); every app screen shows "REPLAY" and "Recorded QNX run"; the Lock Screen Live Activity shows REPLAY; the minimal Dynamic Island draws only the shape (REPLAY is in its VoiceOver label). Demo drive-log rows showed "Link live"; they now show no link status (4359b98) |
| 4 | Backend live for the review window | N/A | no backend; the demo is bundled; pairing is local network only |
| 5 | Review notes with the tap path | PASS | section 3 |
| 6 | App Review contact phone (+1 ...) | OPEN | Stephen fills it in |
| 7 | Privacy manifest, required-reason APIs | FIXED | was missing; `PullOver/PrivacyInfo.xcprivacy` (4fd071f); `ReleaseConfigTests` scans the shipped sources |
| 8 | Privacy label matches runtime, every SDK | PASS | no third-party SDKs; nothing is sent to the developer; "Data Not Collected" |
| 9 | Privacy policy reachable inside the app | FIXED | Settings, Privacy card (081b793); the UI test finds the link. The page opens only after the PR merges (item 10) |
| 10 | Privacy policy URL in App Store Connect | OPEN | opens after the PR merges to main |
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
| 29 | Distribution build settings | PASS | Release, Xcode 27.2, iOS 27.2 SDK, `get-task-allow` false, distribution-signed, `codesign --verify` passes |
| 30 | The exact archived build on a physical iPhone (HR260) | OPEN | see section 6 |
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
| 42 | Lock, app switch, lost connection | PASS (with a stated limit) | LINK LOST after 1.5 s of silence (`LinkMonitor.silenceLimitMs`), with "Watch the dash"; iOS suspends the app soon after it leaves the screen (README, Limits) |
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
| 55 | Fact sheet: millisecond figures from the recording | OPEN | the demo shows "Sound age" and Details "In this state" as recorded, as the dash does; screenshots 02 to 05 show them (section 4) |
| 56 | Fact sheet: "safety system" | OPEN | every warning screen says "Prototype. Advisory, not a safety system." (the shared dash string, `Presenter.prototypeLine`); the never-say list names "safety system". The listing avoids it. Stephen decides whether the negated form stays in the app |

## 6. Physical iPhone

- 11 Dec 2026 00:12 EST: the development re-export of an earlier archive of this branch installed on Stephen's iPhone 17 Pro (iOS 27.2.1, over the local network) with no earlier copy of the app, cold-launched, and was still running 8 s later (app and Live Activity extension processes both up).
- 01:00 EST: the development re-export of **this** archive (its executable without the signature is byte-identical to the App Store IPA's) installed cleanly after the earlier copy was removed, so there is no saved data. Its launch was refused because the phone was locked ("Locked", "RequestDenied"; tried four times between 00:45 and 01:00).
- To finish: unlock the iPhone, open Pull Over, tap Play demo drive, watch it reach SIREN and "Demo drive finished", and feel the haptic pattern. Record the result here. Not yet checked on a physical iPhone: haptics feel, camera scanning, the Lock Screen alert, the Dynamic Island, the local network prompt, and any link to the car computer. The review notes and the listing say nothing about a physical iPhone until the app has run against the car computer.

## 7. Review risks

- **Guideline 2.2 (demos and betas belong in TestFlight).** The app says "Prototype, not for real-world use". The review notes say the app itself is complete and the prototype is the car computer it pairs with. If App Review rejects on 2.2, reply once in the Resolution Center with that explanation and a screen recording of the demo drive.
- **Guideline 1.4 (physical harm) and driving.** The app needs no taps during a drive, and the description says not to handle the phone while driving.
- **Name.** If "Pull Over" is taken in App Store Connect, use "Pull Over: Siren Alerts".

## 8. Submitting (Stephen only)

1. Select the processed build on the 0.1.0 version page.
2. Choose the release option. **Manually release this version** is recommended, so the app goes live only when you choose.
3. Press Add for Review, then Submit for Review. Confirm the status reads "Waiting for Review".
