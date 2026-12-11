# Release build on the Pixel, 2026-12-11

Prototype, not for real-world use. Advisory, not a safety system.

- Commit: `6bf546d56d0aa8d86c0dca17b76cd98e134b2dca` on `lane/android-live` (worktree clean at build time).
- Build: `./gradlew --offline --no-daemon cleanTestDebugUnitTest testDebugUnitTest lint assembleRelease assembleDebug -PlocalRelease=true`, exit code 0. 109 unit tests, none failed or skipped. Lint: 0 errors, 8 warnings.
- APK: `app/build/outputs/apk/release/app-release.apk`, SHA-256 `5a3211bbdaf7cd02c765999aeb8fb870df0ab0ca4fff5196ff47f65cc18a38f8`. It is signed with the local Android debug key (`-PlocalRelease=true`), for sideload testing only. The APK is not in the repository.
- The recording inside the APK (`assets/replays/wow-siren-under-music.jsonl`) has SHA-256 `8c8c7ffda928bb7a9c09ae65ac9ba8464dbc540cc78727f6b9f266b928807649`, the same as the file from `lane/qnx-core` commit `7395026`.
- Installed with `adb install -r` on the Pixel 10 (Android 17). The phone reports `lastUpdateTime=2026-12-11 00:35:31`.

## What was checked on the phone

`release-checks.json` holds each check with its time and the words on screen.

1. A `pullover://pair` link goes to the link screen only.
2. The demo picker shows **Recorded QNX run: wow-siren-under-music**, the line "QNX 8.0 guest in QEMU on a Mac. A recorded clip was played into the guest, not a live microphone." and **Play wow-siren-under-music** (`release-picker.png`). No placeholder is offered. The label and the button are also on the page at font scale 2.0.
3. The demo plays the recorded run. The first frames (the file says LIVE there) show **REPLAY**. Frames recorded as MIXED show **REPLAY, song mixed in software**. Every demo screen read shows the recorded-run label.
4. The recorded siren shows SIREN, PULL OVER RIGHT with **REPLAY** and the recorded-run label (`release-demo-siren.png`).
5. After the point where the stereo was stopped in the recording, the demo still says Stereo ref OK, as the recording does.
6. The demo ends by itself. The drive log's new rows carry **REPLAY** and the recorded-run label. The vibrator service shows 3 new vibration lines of this app for the demo's three siren episodes.
7. A frame with `source` `NONE`, sent by a mock bridge on the Mac (not QNX), is accepted and shows **No input** on the screen (`release-source-none.png`) and in the notification. The phone sent only `GET /state` to the mock.

## Notes

- Check 08 in `release-checks.json` says FAIL. That check read the screen too early: the demo starts a few seconds after the tap, and the read caught NOT SURE and then CLEARING. A second run took screenshots every half second and caught the siren screen; that is `release-demo-siren.png`. Item 4 above rests on that screenshot and on the drive log rows, not on check 08.
- At font scale 2.0 the recorded-run label breaks inside the last word of the file name. It stays readable.
- The live bridge test in `README.md` ran on an earlier build (`e4c933d`). This build was not run against the QNX bridge.
- The phone's settings were the same before and after (font scale 1.0, dark mode, no port mapping). The saved car address is unchanged. The drive log gained rows from the demo runs.
