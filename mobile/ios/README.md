# Pull Over for iPhone

A second sense for the driver. The car computer (QNX) decides every warning. The phone only reads that decision and shows it, buzzes it and logs it. It is never on the safety path. Prototype, not for real-world use.

## What it does

- **Pair** with the car by scanning the QR code on the dash, opening a `pullover://pair?...` link, or typing the address (`host:port`, default port 8080) and the pairing code. The app checks `GET /health` before it saves the car.
- **Live** reads `GET /state` (Server-Sent Events) and shows the state in big plain words with a symbol. The tone colour only adds to the shape and the words.
- **Siren** fills the screen: the word SIREN, a large arrow for the pull-over side, and a repeating strong Core Haptics pattern. The border pulses once a second at most and not at all with Reduce Motion on.
- **Link lost / link error** follow `docs/STATE-PROTOCOL.md` (see the rules below). The phone never shows an old CLEAR as current.
- **Live Activity and Dynamic Island** show the state and audio age during a drive. If the app stops updating, the activity says "Not updating. Open Pull Over. Watch the dash." instead of an old state.
- **Drive log** (SwiftData, on this phone only): each siren with start time, duration, pattern, source and whether the link stayed live. Swipe to delete, or Delete all.
- **Settings** sends the pull-over side as a request (`POST /settings`) and shows the car computer's answer, including a refusal.
- **Demo drive** plays the bundled replay through the same code path as a live drive. Every screen shows REPLAY while it runs.

## Placeholder replay

`PullOver/Resources/PLACEHOLDER-ios-replay-not-a-real-run.jsonl` is invented from the protocol document. It is **not** a recording of a QNX run, and every line says so (`boot_id` "PLACEHOLDER", a `note` field, `qnx` "PLACEHOLDER, not a QNX run"). The app labels it "Placeholder data, not a real QNX run" on every screen. It must be replaced by a recording of a real QNX run before any store submission; the team plans one shared real replay for iOS and Android.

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
python3 -I host/mock_bridge.py --port 8080
xcrun simctl openurl booted "pullover://pair?url=http%3A%2F%2F127.0.0.1%3A8080&code=K7Q2"
```

Then tap Check and pair, then Start drive. Fault switches: `--stall-at-ms N --stall-for-ms M` (silence on an open socket, which reads as LINK LOST after 1,500 ms) and `--bad-json-at-ms N` (one malformed event, which reads as LINK ERROR). Its tests: `python3 -m pytest -q tests/host/test_mock_bridge.py`.

## Protocol rules as built

- **LINK LOST** after 1,500 ms with no event or heartbeat, and at once when the connection closes. Heartbeats are any SSE comment line or any event type other than `state` or `message`; the protocol document does not fix the heartbeat format, so this needs confirming with the bridge.
- After a reconnect the screen stays LINK LOST until a fresh state object arrives. A repeat of the last `seq` counts as that confirmation.
- **LINK ERROR** on malformed JSON, a missing field, an unknown `v`, a non-200 status, a stream that is not `text/event-stream`, a line or a whole event larger than 64 KiB, or `seq` going backwards with the same `boot_id`. It holds until a valid state arrives on a new connection.
- A new `boot_id` is a restart: `seq` starts over and the app accepts it.
- STATE_DOWN and RESTARTING are shown in plain words with the last known state and its age only.
- `age_ms` is shown as the car computer reported it, not extrapolated. `trend` is shown only when it is not `unknown`. The arrow on the siren screen is the pull-over side, not a siren direction.
- HELD is shown as "Held by the car computer"; the protocol document does not define it further.
- The pairing code is stored and shown. Protocol v1 has no pairing check, so the code does not secure anything yet.

## Limits

- iOS suspends an app after a short grace period once it leaves the screen (in one simulator test it was suspended within about three minutes of pressing Home; iOS decides the length). During that grace period the stream stays open and a siren posts a time-sensitive notification. After it, the phone stops updating and the Live Activity shows "Not updating". Keep the app open on a mount during a drive.
- A siren notification delivered in the background can stay on the lock screen after the siren ends if iOS suspended the app first; it shows its own age.
- Simulator: no camera (type the address), no haptics, and simulator screenshots do not capture the Dynamic Island. The lock screen shows the same Live Activity.

## Signing and devices

- Development team `Y8XVCMLQCZ`, automatic signing. Simulator builds need no signing.
- On a real iPhone: the Time Sensitive Notifications capability must be on for the App ID, the local network prompt appears at the first drive, and the camera prompt at the first scan.
- Not tested on a physical iPhone yet: haptics feel, camera scanning, lock-screen alert timing, Dynamic Island, the local network prompt, and a live link to a bridge on another machine.

## Screenshots

`screenshots/` holds simulator captures (iPhone 18 Pro, iOS 27.2) taken against `host/mock_bridge.py` and the bundled placeholder replay. None of them show a real QNX run.
