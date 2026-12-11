# iOS app against the live QNX bridge, 2026-12-11

This is the first time the iPhone app read the real QNX bridge. Before this run it had read only a mock bridge and its bundled demo drive.

Every number below comes from the files in this folder. `python3 -I evidence/ios/live-bridge/summarize.py` prints the stream facts again from `live-bridge-relay.jsonl`. It fails on a log with a cut or unreadable state event, a seq that goes backwards, two captures in one file, or Authorization header text; `summarize.log` holds its run on this log and on two planted logs (the log appended to itself, and the log cut inside its last state event), which it refuses.

## Setup

- Phone: the iOS Simulator on the Mac, iPhone 17 Pro, iOS 27.2. Not a physical iPhone.
- App: a Debug build of `mobile/ios` at commit `449ea55` (the same app code as `0682b2f`, plus the test). The app was removed from the Simulator before the run; it showed "Pair with a car", so it had no saved pairing.
- Test: `PullOverUITests/LiveBridgeUITests` (opt-in), as of `449ea55`. It launches the app with no debug arguments and takes the path a driver takes. After this run, a review tightened the test (`b964b2c`: it checks a saved pairing's address, needs the bridge address in Details, and fails if any 30 s sample lacks a state word). That version has not yet run against a bridge: the bridge stopped answering (connection reset) from 13:26 EST while its guest was being worked on.
- Car side: the Pull Over QNX guest in QEMU on the same Mac. Another lane owns it and was working on it during this run. Its bridge is at `127.0.0.1:8090` on the Mac. The stream names itself `QNX qnxqemu 8.0.0 x86pc`, `boot_id` `c9104846`.
- Path: app, `127.0.0.1:8095`, a byte relay (`relay.py`), the bridge at `127.0.0.1:8090`. The relay passes bytes unchanged in both directions and writes each chunk to `live-bridge-relay.jsonl`. That file is the record of what the app was sent.
- The address was typed into the app. No QR and no pairing code were used. The app only read: it sent `GET /health` (the pairing check) and `GET /state`, with no `Authorization` header and no `POST /settings`.
- `relay.py` is `evidence/android/relay.py` with one more redaction in the log: the bridge's `uptime_ms` in the `/health` answer is written as `"[REDACTED]"`. The bytes passed to the app were not changed. Both redactions work on one TCP chunk at a time, so a header split across two chunks would not be redacted; this run sent no Authorization header, and `summarize.py` fails if any app chunk holds the word.

Command:

```
TEST_RUNNER_PO_LIVE_BRIDGE=1 TEST_RUNNER_PO_BRIDGE_ADDRESS=127.0.0.1:8095 \
  xcodebuild test -project PullOver.xcodeproj -scheme PullOver \
  -destination 'platform=iOS Simulator,id=<udid>' -only-testing:PullOverUITests/LiveBridgeUITests
```

The test passed.

## What the app was sent

- Two connections: the pairing check (`GET /health`, answer 200, protocol version 1) and the drive (`GET /state`), from 17:51:28.611 to 17:52:11.711 UTC. The app ended the drive.
- 45 state frames and 77 heartbeats. `seq` went from 253497 to 253541 and always went up. Protocol version 1 in every frame.
- States: NO_SOUND 42, LISTENING 2, HELD 1. Sources: NONE 42, LIVE 3. Stereo ref: LOST 42, OK 3.
- In the first 0.7 s of the stream the guest changed under the other lane's work: LISTENING (LIVE), NO_SOUND, LISTENING, then HELD with the stereo process at pid 0, then NO_SOUND with source NONE ("No input") for the rest of the drive.
- No SIREN frame arrived during this window, so the app showed no SIREN from the live bridge.

## What the app showed

`app-record.txt` is the test's own record, read from the app's accessibility tree:

- "Paired" after the `/health` check.
- From the first sample (17:51:32 UTC) to the end, the warning board said: "NO SOUND. The mic hears nothing. No warnings now. Stereo reference lost. Using unfiltered input." It did not change in 30 one-second samples. The brief LISTENING and HELD frames came before the first sample.
- The board did not say REPLAY, and nothing on screen said Prototype. The bottom line said "Advisory only."
- Details showed the car's own facts: State NO_SOUND, Source NONE, Boot `c9104846`, System `QNX qnxqemu 8.0.0 x86pc`, the pids of mic, listener, pullover and classifier, and `pid tunes 0` (the stereo process was down). The address was `127.0.0.1:8095`.

## Files

- `live-bridge-relay.jsonl`: every chunk the relay passed, with the Mac's UTC time. `to_phone` rows are what the app was sent.
- `app-record.txt`: the test's record of the screens (pairing, board samples, Details texts).
- `live-state-first.png`: the app on the live stream, NO SOUND, NO INPUT.
- `live-state-after-30s.png`: the same screen 30 s later.
- `details.png`: the Details sheet on the live stream.
- `relay.py`: the relay. `summarize.py`: prints the stream facts above. `summarize.log`: its runs.

## Limits of this test

- The iOS Simulator, not a physical iPhone. The Simulator reaches the Mac's loopback address; a phone needs the bridge on a network.
- No SIREN frame arrived during the window. The SIREN screen of a live drive is still shown only by the demo drive and by the Android live run.
- The sound inputs and process states in the guest were set by another lane's work, not by this test.
- Haptics, the Lock Screen alert and the Dynamic Island were not part of this test.
