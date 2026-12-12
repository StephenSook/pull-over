# A physical iPhone reads the live QNX bridge, 2026-12-12

This is the first run of the iPhone app on a real iPhone against the real QNX bridge. Before this run, only the iOS Simulator had read the bridge (`evidence/ios/live-bridge/`), and that run saw no SIREN frame.

In this run the bridge sent SIREN to the phone four times, in two takes. With the app open, the phone showed the SIREN screen each time.

Every number below comes from `frames.jsonl`. `python3 -I evidence/ios/physical-iphone/summarize.py` prints the facts again. It fails on a file with no SIREN frame, fewer than two drives, a request from anything but the app, a seq that goes down, a timing field, or a time finer than whole seconds. `summarize.log` holds its run on `frames.jsonl` and on five planted bad files, which it refuses.

## Setup

- Phone: iPhone 17 Pro, iOS 27.2.1, connected to the Mac's Wi-Fi network.
- App: build 4 (`0.1.0 (4)`), the development-signed export of the build 4 archive (see `docs/lanes/po-phone.md`, section 4). Every app request carries the User-Agent `PullOver/4 CFNetwork/3896.200.61 Darwin/27.2.0`.
- Car side: the Pull Over guest in QEMU on the Mac. The stream names itself `QNX localhost 8.0.0 x86pc`, `boot_id` `fa8f67a8`. The guest booted from an image built at `8eb8864`. The files that build the image and its programs (`src`, `gate`, `config`, `tools/build_ifs_po.py`, `tools/build_media_po.py`) are the same at `8eb8864` and at `6619e4c` (`git diff` is empty).
- Sound: no microphone. The pinned clip `siren-long.wav` (SHA-256 `b6321c7f...` in `tests/target/prereg2_clips.sha256`) was played inside the guest with `pullctl replay`. Every frame of a playback says source `REPLAY`.
- Path: the app, then the Mac's Wi-Fi address on port 8090, then `relay_lan.py`, then the QEMU port forward at `127.0.0.1:8090`, then the bridge in the guest. The relay passes bytes unchanged and logs each chunk. `relay_lan.py` is `evidence/android/relay.py` with one more argument: the address to listen on.
- Pairing: the address was typed into the app. The camera pointed at a desk, so the QR was not scanned. The first "Check and pair" got no answer; the second one paired (`GET /health`, 200, protocol 1).

## Files

- `frames.jsonl`: one row per request, answer and frame on the app's own connections. `extract.py` made it from the private relay log (SHA-256 `d522d4122cc25c3d49ebbdd52aa61fd409047f992393e0be1840d9e18816b294`). That log stays private: it also holds the Mac's own test requests and timing fields. `frames.jsonl` drops `age_ms`, `since_ms` and `uptime_ms`, and cuts each time to whole seconds.
- `summarize.py` and `summarize.log`: the facts below, and the planted failures.
- `siren-on-iphone.png`: one frame of the phone's own screen recording (take 2), during the first SIREN. The "Sound age" number is blacked out.
- `extract.py`, `relay_lan.py`: the tools used.

## What the phone was sent

| Drive | Connection | Times (UTC) | State frames | Heartbeats | SIREN frames |
|---|---|---|---|---|---|
| Pairing | 6 | 18:17:26 | n/a | n/a | n/a |
| Take 1 | 7 | 18:17:40 to 18:18:58 | 135 | 108 | 67 |
| Take 2 | 8 | 18:25:56 to 18:28:23 | 211 | 230 | 75 |
| After unlock | 9 | 18:41:00 to 18:41:31 | 30 | 56 | 0 |

- `seq` never went down. State frames always took a new `seq`. Protocol 1 in every frame. One `boot_id` for the whole run.
- Each playback reached SIREN from INCONCLUSIVE and LISTENING. SIREN frames started at seq 1767 and 1850 (take 1), and at 2381 and 2442 (take 2). Three playbacks ended in NO_SOUND (two of them through HELD) before the stream closed. In the fourth (take 1, seq 1850) the stream closed during SIREN, because the phone was locked.

## What the phone showed

- Take 1, app open: the SIREN screen, "PULL OVER RIGHT", "Siren detected.", then the siren type ("Wail.").
- Take 1, phone locked during the second playback: the Lock Screen Live Activity showed SIREN, and a Pull Over notification arrived.
- Take 2, app open: the phone's own screen recording shows NO SOUND, then the SIREN screen with the REPLAY label (`siren-on-iphone.png`), then NO SOUND again.
- Take 2, phone locked: two Lock Screen screenshots near the second playback showed NO SOUND. No SIREN and no notification were seen on the Lock Screen in this take. The cause is not known. iOS may hold back Live Activity updates, or the screenshots may have missed the SIREN window.
- After the relay was stopped, the open app showed "LINK LOST. No data for 3 min 31 s. This screen can not warn you now. Watch the dash." The drive was then ended in the app.

The Lock Screen screenshots and the screen recording are not in this folder. The Lock Screen shows a personal wallpaper photo, and the app screens show "Sound age" times.

## Limits of this run

- The sound came from a file played inside the guest, not from a microphone or the air.
- A locked phone does not keep the stream. iOS closed it about 40 s after the lock in take 1 (18:18:58 UTC), and 10 s after the last frame in take 2 (18:28:23 UTC).
- A locked phone can show an old warning. The app asks iOS to mark the Live Activity stale after 4 s (`LiveActivityController.staleAfterSeconds`). In take 1 the Lock Screen still showed SIREN at 18:19 and 18:20 UTC and showed "NOT UPDATING" only by 18:24 UTC. This is why the phone is never the safety surface: the dash is.
- One phone, one network, two takes. Haptics and the Dynamic Island were not measured.
