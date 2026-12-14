# Pull Over for iPhone

A second sense for the driver. The car computer (QNX) decides every warning. The phone only reads that decision and shows it, buzzes it and logs it. The phone is not on the warning path. Prototype, not for real-world use.

## What it does

- **Pair** with the car by scanning the QR code on the dash, opening a `pullover://pair?...` link, or typing the address (`host:port`, default port 8090) and the pairing code. A link only fills the pairing screen in; the driver confirms it. Only an address on this phone or on a private or link-local network is accepted (see the rules below). The app checks `GET /health` before it saves the car.
- **Live** reads `GET /state` (Server-Sent Events). During a drive the Live tab is the warning screen: the same state word, shape, line and state colours as the dash. Dark mode is the night theme and light mode is the day theme. The screen stays awake for the whole drive.
- **Siren** fills the screen: the block arrow on the side to pull over to, the word SIREN, and PULL OVER RIGHT or LEFT as the largest text, with a repeating strong Core Haptics pattern. It arrives as a cut. The white frame steps between full and 30% once a second and is solid with Reduce Motion on.
- **Link lost / link error** follow `docs/STATE-PROTOCOL.md` (see the rules below). Both say "This screen can not warn you now." and "Watch the dash". The phone never shows an old clear state as current.
- **Live Activity and Dynamic Island.** The Lock Screen Live Activity shows the state word, shape and sound during a drive. The minimal Dynamic Island shows the state shape and describes it in VoiceOver. If the app stops updating, the activity says "NOT UPDATING. Open Pull Over. Watch the dash." in the grey link tone instead of an old state.
- **Drive log** (SwiftData, stored as app data on this phone, so it can be in a device backup): each siren with start time, duration, pattern, source and whether the link stayed live. Swipe to delete, or Delete all.
- **Settings** sends the pull-over side as a request (`POST /settings`) and shows the car computer's answer, including a refusal.
- **Demo drive.** Play demo drive to see warning states from a recorded QNX bench run, through the same code path as a live drive. The warning screen identifies the replay and its source. The Lock Screen Live Activity includes REPLAY. The minimal Dynamic Island shows the state shape and describes it in VoiceOver. The drive log marks replayed warnings and shows no link status for them.

## Design

The app follows the shared design reference, `web/DESIGN.md` (matched at commit `b4648a8` on `lane/site`), so the site, the dash and the phone read as one product.

- **Two colour systems.** Brand colours (Signal, Ink, Paper and the accents) are for pairing, the drive log, settings and the screen before a drive. State colours are for the warning screen only. Both sets are in `Shared/Design/Tokens.swift` and `Shared/Design/StatePalette.swift` with the same hex values as the reference.
- **Type.** Barlow Condensed 800 for display and Inter Tight 400, 600, 700 and 800 for text, both SIL OFL 1.1 and bundled in `Shared/Fonts` with their licence files. Brand screens use the app type scale and grow with Dynamic Type. On the warning screen the word and the action are sized from the screen, as on the dash, and the small text grows with Dynamic Type up to a cap so nothing clips.
- **Shapes.** The twelve state shapes are the dash's own paths from `web/shared/render.ts`, drawn as vectors on the same 100 grid (`Shared/Design/StateShapes.swift`). Every state has a word, a shape and a tone, never colour alone.
- **Words.** State words and lines are the fixed strings of the reference, built in `PullOverCore/Presenter.swift` and pinned by tests.
- **Motion.** Brand screens use the reference motion tokens: a 160 ms press, cards that arrive from 48 pt lower, and the seven-layer curtain after launch. All of it is off with Reduce Motion. The warning screen has no decorative motion: states change as cuts and only the alert frame steps, once a second (the limit is three flashes a second).
- **Safety over brand** on every screen a driver may glance at: the warning screen, the siren alert, link lost, link error, the Live Activity and the Dynamic Island.
- **Icon and launch screen.** Our own art, drawn from the brand mark by `Art/make_art.swift`: a "turn right" arrow on Signal, with dark and tinted variants. Xcode makes every icon size from the 1024 px files.

## Demo drive

`PullOver/Resources/wow-siren-under-music.jsonl` is the dash stream of one real run of the car computer (QNX 8.0 in QEMU on a Mac, 11 Dec 2026 04:07 UTC), saved as the Mac received it from the bridge's `GET /state`. It is `evidence/replays/wow-siren-under-music.jsonl` from commit `7395026` (the run on the image with the SIREN and CLEARING hold), byte for byte; `DemoDrive.sha256` in `PullOverCore` pins it and a test checks the bundled file against it. No sound in that run came from a microphone: songs we generated for the test, played by the stereo process and mixed into the microphone input in software, and a recorded ambulance siren mixed 6 dB under one of those songs, replayed inside the guest. Partway through, the stereo process is killed and the same siren clip still raises SIREN.

The player sets `source` to REPLAY on every object as it reads them. This matters for this file: its first four objects say `"source": "LIVE"` although nothing live was connected (a label defect on the QNX side), and they are never shown as LIVE. Every other field is shown as the car computer sent it: after the stereo is killed, `ref` still reads OK and `procs` still lists the stereo's old pid until just after the second clip starts. While the demo plays, the warning screen shows the REPLAY and "Recorded QNX run" chips, the Lock Screen Live Activity shows REPLAY, the demo card says where the recording came from, and Details lists the source.

The two clips produce three logged warning episodes. In the second clip, SIREN changes to CLEARING, then returns to SIREN before NO SOUND. The drive ends on its own.

## Build and test

Requires Xcode 27 and XcodeGen (`brew install xcodegen`). The Xcode project is generated from `project.yml`:

```
cd mobile/ios
xcodegen generate --spec project.yml
xcodebuild -project PullOver.xcodeproj -scheme PullOver -destination 'platform=iOS Simulator,name=iPhone 18 Pro' build
xcodebuild -project PullOver.xcodeproj -scheme PullOver -destination 'platform=iOS Simulator,name=iPhone 18 Pro' test
```

The protocol logic lives in the `PullOverCore` Swift package and also tests on the Mac without a simulator:

```
cd mobile/ios/PullOverCore
swift test
```

Swift 6, strict concurrency, iOS 18 deployment target. Bundle ids `com.stephensookra.pullover` and `com.stephensookra.pullover.LiveActivity`.

## Try it against the mock bridge

`host/mock_bridge.py` serves the state protocol from a replay file at real speed. It is a stand-in for the QNX bridge and labels everything REPLAY.

```
python3 -I host/mock_bridge.py --port 8090
xcrun simctl openurl booted "pullover://pair?url=http%3A%2F%2F127.0.0.1%3A8090&code=K7Q2"
```

Then tap Check and pair, then Start drive. Fault switches: `--stall-at-ms N --stall-for-ms M` (silence on an open socket, which reads as LINK LOST after the configured silence limit) and `--bad-json-at-ms N` (one malformed event, which reads as LINK ERROR). Its tests: `python3 -m pytest -q tests/host/test_mock_bridge.py`.

## Protocol rules as built

- **LINK LOST** after the configured silence limit (`LinkMonitor.silenceLimitMs`) with no event or heartbeat. Heartbeats are any SSE comment line or any event type other than `state` or `message`. The bridge sends named `heartbeat` events.
- When a stream closes or a new one opens, the screen shows CONNECTING until the new stream delivers a state. A heartbeat can restore a state that the current stream already delivered. A repeat of the last `seq` counts as a fresh state.
- **LINK ERROR** on malformed JSON, a missing field, an unknown `v`, a non-200 status, a stream that is not `text/event-stream`, a line or a whole event larger than 64 KiB, or `seq` going backwards with the same `boot_id`. It holds until a valid state arrives on a new connection.
- A new `boot_id` is a restart: `seq` starts over and the app accepts it.
- STATE SERVICE DOWN and RESTARTING are shown with the last known state and its age only ("Last state: SIREN, <age> ago.").
- LINK LOST says how long there has been no data. It recalls the last state only when that was SIREN or CLEARING, and always with its age.
- `age_ms` is shown as the car computer reported it, not extrapolated. `trend` is shown only when it is not `unknown`, and the current bridge always sends `unknown`. The arrow on the siren screen is the pull-over side, not a siren direction.
- `source` NONE (no input selected) is shown as a "No input" chip, as on the dash. VoiceOver reads it without "Not live data", because the state itself is live.
- HELD is shown with the reference line "The listener is not answering. Last sound <age> ago." (the age is live).
- A demo drive is a replay and shows no time readings, as the web dash does in replay: the facts row says "Sound: fresh" or "Sound: late" (late uses the late-block rule in `docs/PREREG.md`, the same rule as `web/shared/blocks.ts`), Details says "In this state: shown live only", HELD says "Sound is late." and the Live Activity says "Sound: fresh" or "Sound: late". A live drive keeps the readings.
- Reading state needs no code. Settings require a pairing code sent in the Authorization header. The app stores the code in the Keychain.
- **`GET /health` and `POST /settings` replies** are read through a 4 KiB cap (`BridgeRequests.defaultMaxReplyBytes`); a real reply is about 60 bytes. A declared length over the cap is refused before the body is read, a longer body is cut off at the cap and never read further, and a whole request ends within 10 s. The pairing screen then says "No answer" with "The answer from (address) was too large, so it was not read.", and Settings says "No clear answer" with "The reply was too large, so it was not read." A wrong status is shown as the answer and its body is not read.
- **Redirects are refused** on `/state`, `/health` and `/settings` (`RedirectRefuser` in `PullOverCore/StateStreamClient.swift`), so the host at the car address can not send the phone on to another host. The 3xx status is shown as the answer: LINK ERROR on the warning screen, "No answer" on the pairing screen and "No clear answer" in Settings, each with "HTTP 302" (or the status given).
- **Car addresses** use HTTP and follow [the state protocol](../../docs/STATE-PROTOCOL.md#car-address). The app checks the address again each time it launches. The QEMU launcher forwards Mac loopback port 8090 (127.0.0.1 only) to guest port 8080.

## Limits

- iOS suspends an app after a short grace period once it leaves the screen (in one simulator test it was suspended within about three minutes of pressing Home; iOS decides the length). During that grace period the stream stays open and a siren posts a time-sensitive notification. After it, the phone stops updating and the Live Activity shows "Not updating". Keep the app open on a mount during a drive.
- A siren notification delivered in the background can stay on the lock screen after the siren ends if iOS suspended the app first; it shows its own age.
- Simulator: no camera (type the address), no haptics, and simulator screenshots do not capture the Dynamic Island. The lock screen shows the same Live Activity.

## Signing and devices

- Development team `Y8XVCMLQCZ`, automatic signing. Simulator builds need no signing.
- On a real iPhone: the Time Sensitive Notifications capability must be on for the App ID, pairing may trigger the local network prompt (its `GET /health` check), and the camera prompt appears at the first scan.
- Not tested on a physical iPhone yet: haptics feel, camera scanning, lock-screen alert timing, Dynamic Island, and the local network prompt. A real iPhone 17 Pro did read the QNX bridge over Wi-Fi and showed the SIREN screen with the app open (`evidence/ios/physical-iphone/README.md`).

## Release

`RELEASE.md` holds the App Store build, the upload command, the listing text, the review notes and the pre-submission audit. `PRIVACY.md` is the privacy policy the app and the listing link to. App Store screenshots come from the opt-in UI test `PullOverUITests/AppStoreScreenshots.swift` (run it with `TEST_RUNNER_PO_SCREENSHOTS=1`); `ReviewerPathUITests` runs on every test run.

## Screenshots

No screenshots are kept in the repository. Debug builds take launch arguments that open any screen or state for a capture (`PullOver/Debug/DebugLaunch.swift` lists them), for example:

```
xcrun simctl launch booted com.stephensookra.pullover -po-pair 127.0.0.1:8090 -po-drive live
xcrun simctl launch booted com.stephensookra.pullover -po-gallery lock
```

`-po-gallery` draws the Live Activity views inside the app. Live states come from `host/mock_bridge.py`, so those captures carry the REPLAY chip. None of this code is in a release build.
