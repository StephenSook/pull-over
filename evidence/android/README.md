# Android evidence

Prototype, not for real-world use. Advisory, not a safety system.

Two records are here: the live bridge test below, and the release build that is on the Pixel now (`release-install.md`, with `release-checks.json` and the `release-*.png` screenshots).

## Live bridge test, 2026-12-11

This is the first time the Android app read the real QNX bridge. Before this run it had read only a mock bridge and bundled files.

Every number below comes from the files in this folder. `python3 -I evidence/android/summarize_live.py` prints the stream facts again from `live-bridge-relay.jsonl`.

### Setup

- Phone: Pixel 10, Android 17, connected to the Mac by USB.
- App: the release build of the `mobile/android` tree of `main` at `e4c933d`, built while the worktree was at `2e0e5c9` (the same tree) (APK SHA-256 `01b44b935360a5ec40e0a7f12a85545506ba1e72ed93ed97efa0fd86f50f49c6`, signed with the local debug key).
- Car side: the Pull Over QNX guest in QEMU on the Mac. The QNX lane owns it and kept it running for this window. Its bridge is at `127.0.0.1:8090` on the Mac. The stream names itself `QNX qnxqemu 8.0.0 x86pc`, `boot_id` `df8174a8`.
- Path of the main run: app, `http://localhost:8090` on the phone, `adb reverse`, a byte relay on the Mac (`relay.py`), the bridge. The relay passes bytes unchanged in both directions and writes each chunk to `live-bridge-relay.jsonl`. That file is the record of what the phone was sent.
- The address was typed into the app. No QR and no pairing code were used.
- The phone only read. It sent one `GET /state` with no `Authorization` header, and no `POST /settings`.

### What the phone was sent

- One connection, from 05:14:35.643 to 05:25:58.015 UTC. The app ended it.
- 658 state frames and 1,218 heartbeats, 272,538 bytes. `seq` went from 741561 to 742218 and always went up. Protocol version 1 in every frame.
- States: LISTENING 641, SIREN 6, INCONCLUSIVE 5, NO_SOUND 3, CLEARING 2, HELD 1.
- Sources: MIXED 641, REPLAY 17. No frame said LIVE.

None of the 31 words records shows LINK LOST, LINK ERROR or CONNECTING. They run from 05:13:27 to 05:21:14 UTC; the first 3 are from before the stream opened. After 05:21:14 the screen was recorded by screenshots and a screen recording only.

### The two sirens

The QNX lane played a recorded clip into the guest twice (`pullctl replay`). The QNX lane describes the clip as a held-out siren 6 dB under music. The stream labelled those frames REPLAY, and the phone showed the REPLAY chip.

| | Siren 1 | Siren 2 |
|---|---|---|
| SIREN frames (`seq`) | 741887 to 741889 | 742162 to 742164 |
| First SIREN frame relayed (UTC) | 05:20:18.444 | 05:25:02.173 |
| CLEARING frame relayed (UTC) | 05:20:19.756 | 05:25:03.977 |
| Time between those two | 1.312 s | 1.804 s |
| Vibration of this app (phone clock, EST) | 00:20:20.360 to 00:20:21.670, 1,318 ms | 00:25:04.083 to 00:25:05.881, 1,807 ms |
| Drive log row | WAIL, REPLAY, 1.3 s observed | WAIL, REPLAY, 1.8 s observed |
| Screen record | words on screen at 05:20:19.674 UTC: REPLAY, SIREN, Emergency vehicle near. | `live-siren-2.png`, `live-siren-2-frames.png` |

- The vibration lines are from Android's vibrator service (`dumpsys vibrator_manager`), filtered to this app. Each is usage ALARM with the app's pattern (650 ms on, 220 ms off, 650 ms on, 450 ms off, repeating). Its status is `cancelled_by_user`: the app stops the pattern when SIREN ends.
- The phone clock was about 1.9 s ahead of the Mac clock (`phone_clock_check` in `live-bridge-phone.json`). That check is rough (it includes the adb call). With it, each vibration starts at about the time its first SIREN frame was relayed.
- After each siren the phone went to CLEARING, then LISTENING, as the stream did. `live-siren-2-frames.png` shows that order on the phone's screen.

### One run with no relay

After the second siren the app ended the relayed drive. `adb reverse` was then pointed straight at the bridge port, and the app started a new drive. The relay log did not grow during that run (1,881 lines before and after). The phone showed LISTENING, MIXED. `live-direct-details.png` is the app's details sheet on that direct stream: Boot `df8174a8`, System `QNX qnxqemu 8.0.0 x86pc`. The words are in `direct_run_no_relay` in `live-bridge-phone.json`.

### Limits of this test

- All sound in the guest was recorded: our own songs (MIXED) and a recorded siren clip (REPLAY). No live microphone and no car.
- The phone reached the bridge over USB with `adb reverse`, not over a car network.
- Siren 1 has no screenshot. The first recorder was too slow for a 1.3 s state. Its proof on the phone side is the words record, the vibration line and the drive log row.
- The words records come from the screen's accessibility tree. The action words (PULL OVER RIGHT) are not in that tree as text, so they show in the screenshots only.
- `live-siren-2-frames.png` is cut from a screen recording that was streamed to the Mac. The frame order is real. The time between frames was not kept.
- Vibration is proven by the vibrator service record. Nobody held the phone.
- The phone was in Do Not Disturb with the ringer off during the test. This test did not check the sound of the alert or the full-screen alert on a locked phone.
- Settings requests and the pairing code were not tested.

### Files

- `live-bridge-relay.jsonl`: every chunk the relay passed, with the Mac's UTC time. `to_phone` rows are what the phone was sent.
- `live-bridge-phone.json`: records read from the phone with adb: words on screen, this app's vibration lines and notification, the drive log words, and the direct run.
- `live-listening.png`: the phone on the live stream, LISTENING, MIXED.
- `live-siren-2.png`: the phone during the second siren.
- `live-siren-2-frames.png`: the screen from before the second siren to after it.
- `live-drive-log.png`: the drive log with the two new rows on top. The older rows are from earlier mock-bridge checks.
- `live-direct-details.png`: the details sheet on the direct stream.
- `relay.py`: the relay. `summarize_live.py`: prints the facts above.
