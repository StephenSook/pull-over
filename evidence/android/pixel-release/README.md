# The published Android release on the Pixel 10, 2026-12-11

The APK from GitHub Release `android-v0.1`, installed on a Pixel 10 (Android 17) over USB, then checked against the live QNX bridge and the bundled demo drive. Times are UTC unless they say EST (the phone's clock).

`adb-steps.jsonl` holds every adb command with its time, exit code and output, every tap (with the app or system dialog it was in), and the words on screen at each read. Its millisecond "Sound age" readings from the demo were replaced with `[redacted, ms]` before the first commit (licence 4.6(i): no timing figures of QNX components in public files).

## Install

- Downloaded `pullover-0.1-release.apk` from the release into an empty folder: 32,287,626 bytes, SHA-256 `dce1c7be020c6cbde482f17c7dae7bdebf8aa97b266d28f5942d4bb0e9475f4a`, checked before installing.
- The phone had our earlier debug-key build (installed APK SHA-256 `5a3211bb...`, the build in `../release-install.md`). Only `com.stephensookra.pullover` was uninstalled, by package name. No other app was touched.
- `adb install` succeeded. The installed `base.apk` on the phone has the same SHA-256 `dce1c7be...` as the release asset, `versionName` 0.1, `versionCode` 1.

## Pairing by link (the QR payload path)

- A `pullover://pair?url=http%3A%2F%2Flocalhost%3A8090` link with no code was refused, and the app showed why: "A pairing code has 1 to 32 letters, digits or hyphens." (a link must carry a code).
- A link with a code (`NOTTHECAR1`, a test code, not the car's) showed "ADDRESS FROM A LINK. The link asks for http://localhost:8090, with the code NOTTHECAR1. It is not in use. Check it on the dash." (`01-link-question.png`). Nothing was in use until "Use this address" was tapped; then the address and code fields held them.
- The in-app scanner opened after the camera question ("Only this time"): "SCAN THE DASH QR. Point the camera at the QR on the dash." No QR was in front of the camera, so no camera scan was made. No picture from the camera was kept.

## Live drive against the QNX bridge

- Path: the app, `http://localhost:8090` on the phone, `adb reverse tcp:8090 tcp:8097`, the byte relay `relay.py` on the Mac, the bridge at `127.0.0.1:8090`. `live-bridge-relay.jsonl` is every chunk the relay passed.
- Start drive asked for notifications; "Allow" was tapped in the system dialog for this app.
- One connection, 18:55:50.426 to 18:56:39.874. The app sent one `GET /state` with no Authorization header and no settings request (`summarize.log`). 47 state frames and 90 heartbeats, `seq` always up, protocol 1, boot `ff10eac3`, `QNX qnxqemu 8.0.0 x86pc`. Every frame was NO_SOUND, source NONE (another lane owns the guest and its input).
- The phone showed NO SOUND, NO INPUT, "The mic hears nothing. No warnings now." (`02-live-no-sound.png`). Details showed the car's own facts and process ids (`03-live-details.png`). The ongoing drive notification said "NO SOUND. Watch the dash. The mic hears nothing. No warnings now." (`notification-live.txt`).
- No SIREN frame arrived, so the live bridge did not show a siren on the phone.

## SIREN from the bundled demo drive (labelled REPLAY), phone unlocked

- The bridge was in NO SOUND, so the SIREN screen and the vibration were shown with the demo drive: the recorded QNX run `wow-siren-under-music`, labelled REPLAY and "RECORDED QNX RUN: WOW-SIREN-UNDER-MUSIC" on every screen.
- The screen read "SIREN. PULL OVER RIGHT. Wail. REPLAY. Recorded QNX run: wow-siren-under-music." `04-demo-siren-unlocked.png` and `05-demo-siren-2-unlocked.png` are frames of a screen recording of the phone; they show "Siren detected." under PULL OVER RIGHT, the new line. Their millisecond sound-age value is blacked out.
- Vibration (`vibration-demo-unlocked.txt`, Android's vibrator service, this install only): three lines, one per siren episode of the recording, usage ALARM, at 13:57:52, 13:58:12 and 13:58:14 EST. The phone was in Do Not Disturb (priority only, alarms allowed) and the alarm-usage vibration still ran.
- The drive log listed the three episodes, each with REPLAY and the recorded-run label.

## Locked phone

- With the demo: PLAY was tapped and the screen was turned off at once (18:59:51.5). The phone stayed dozing on the lock screen to 19:00:34; no vibration and no notification from the app followed (`locked-demo-attempt.txt`). This is by design: the demo drive stays in the app and ends when you leave it (`mobile/android/README.md`). The lock-screen alert comes from a live drive (the drive service).
- With a live drive on the QNX bridge: DONE, after Stephen unlocked the phone at 14:12:47 EST. The drive was started (address `http://localhost:8090`, `adb reverse` to the relay, relay to the bridge), then the phone was locked with the power key (19:13:14 UTC; dozing, keyguard showing). The lane that owns the guest (PO-Q1) replayed a recorded siren clip into the guest's mic in software, labelled REPLAY and not counted, twice on request: one 3 s clip (19:13:21 to 19:13:25) and, after the phone was locked again at 19:14:09, a 9 s clip (19:14:20 to 19:14:32). The stream carried those frames with source REPLAY (`locked-live-relay.jsonl`, `summarize.log`).
- What the locked phone did (`locked-live-logcat.txt`, `locked-live-poll.txt`, `locked-live-vibration.txt`, `locked-live-notification.txt`):
  - Each time, Android woke the phone from dozing for this app's full-screen intent ("Waking up from Dozing ... details=com.android.systemui:full_screen_intent", 14:13:24.278 and 14:14:23.492 EST) and started `AlertActivity` over the lock screen. During the 9 s siren the window in focus was `AlertActivity` while `isKeyguardShowing=true`, from 19:14:24.562 to 19:14:31.389 UTC; then focus went back to the lock screen.
  - The siren notification was on channel "Siren alerts", category alarm, importance high, with a full-screen intent, titled "REPLAY | SIREN", text "PULL OVER RIGHT. Watch the dash.", and Do Not Disturb did not intercept it (`mIntercept=false`). The drive notification beside it was intercepted by Do Not Disturb.
  - Vibration: one ALARM-usage line per siren while locked, at 14:13:23.889 and 14:14:23.162 EST.
  - Screens: `06-locked-siren-arrives-screen-off.png` (19:14:23.866, screen still off), `07-locked-siren-full-screen-alert.png` (19:14:25.012) and `08-locked-siren-alert-later.png` (19:14:30.617): the alert on the locked phone, REPLAY, SIREN, PULL OVER RIGHT, "Siren detected.", with a Close alert button. Their millisecond sound-age value is blacked out.
- After PO-Q1 took the guest back for its own runs, the stream carried two more SIREN episodes labelled LIVE (19:15:01 and 19:15:13 UTC) before the drive was ended. The locked phone showed `AlertActivity` and vibrated for both too (`locked-live-logcat.txt`, `locked-live-vibration.txt`); the phone did not need waking, because it was still awake from the previous alert. This test did not request those episodes.
- The drive was ended with `am force-stop com.stephensookra.pullover` (the phone was locked, so End drive could not be tapped). Only this app was stopped.

## Files

- `adb-steps.jsonl`: every adb step, tap and screen read.
- `live-bridge-relay.jsonl`, `relay.py`, `summarize.py`, `summarize.log`: the live stream record.
- `01-link-question.png`, `02-live-no-sound.png`, `03-live-details.png`: screenshots (`adb exec-out screencap`).
- `04-demo-siren-unlocked.png`, `05-demo-siren-2-unlocked.png`: frames of a screen recording, sound-age value blacked out.
- `notification-live.txt`, `vibration-demo-unlocked.txt`: this app's records from `dumpsys`, other apps' lines left out.
- `locked-demo-attempt.txt`: the locked-phone polls with the demo.
- `locked-live-relay.jsonl`, `locked-live-poll.txt`, `locked-live-logcat.txt`, `locked-live-vibration.txt`, `locked-live-notification.txt`, `06-*.png` to `08-*.png`: the locked-phone test with a live drive.
