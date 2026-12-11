# PO-PIXEL: the published Android release on the Pixel 10

Lane notes for the docs lane. Evidence: `evidence/android/pixel-release/` (README has every step).

## What is new

- The GitHub Release `android-v0.1` APK runs on a Pixel 10 (Android 17). It was downloaded, checked by SHA-256 (`dce1c7be...`) before install, and the installed `base.apk` on the phone has the same hash. Only our earlier debug-key build was uninstalled, by package name.
- Pairing by link (`PairLinkActivity`, `PairingQr.opened` in `CarClient.kt`): a link without a code is refused with its reason on screen; a link with a code becomes a proposal that is not in use until "Use this address" is tapped (`01-link-question.png`).
- Live drive on the QNX bridge through `adb reverse` and a byte relay: 47 state frames, 90 heartbeats, `seq` always up, boot `ff10eac3`. Read only: one `GET /state`, no Authorization header, no settings request. The guest was in NO_SOUND with source NONE, and the phone showed NO SOUND / NO INPUT and the drive notification "Watch the dash. The mic hears nothing. No warnings now."
- SIREN and vibration from the bundled demo drive (labelled REPLAY and "Recorded QNX run"), unlocked: the SIREN screen with "Siren detected." under PULL OVER RIGHT, and three ALARM-usage vibrations from Android's vibrator service, one per siren episode, while the phone was in Do Not Disturb (priority only).

## Not done, and why

- Lock-screen full-screen alert: NOT DONE (FORCED). The demo drive ends when the app leaves the screen, by design (`mobile/android/README.md`), so locking during a demo shows nothing (recorded in `locked-demo-attempt.txt`). The alert needs a live drive with a SIREN while the phone is locked. The phone has a secure lock and was left locked; only the owner can unlock it. And the bridge was in NO SOUND, so a SIREN would also need a siren on the car side.
  What it needs: Stephen unlocks the Pixel. Then either PO-Q1 plays a siren clip into the guest during a live drive, or (labelled as a mock, not QNX) `host/mock_bridge.py --replay mobile/shared/replays/wow-siren-under-music.jsonl` serves the recorded run on the phone's `localhost:8090` through `adb reverse`. In both cases: start the drive, lock the phone, and read `dumpsys window`, `dumpsys notification` and `dumpsys vibrator_manager` at the siren.
- Camera scan of a dash QR: NOT DONE (FORCED). The scanner opens ("Point the camera at the QR on the dash"), but a scan needs a person to hold the phone in front of the dash QR.
- Settings with the car's real pairing code: not tested (the test code was not the car's, and the guest belongs to PO-Q1, read only).

## Findings for other lanes

- The Android demo drive shows a millisecond "Sound age" from the recording on the warning screen (for example 49 ms). The iPhone app shows "Sound: fresh/late" in a replay for licence 4.6(i) (RELEASE.md item 55). The two SIREN frames in this folder have that value blacked out. Android's `Presenter.state` could use the iPhone's replay wording.
- Android still says "Prototype. Advisory, not a safety system." on the warning screen (`Presenter.kt`, `PROTOTYPE_LINE`); the iPhone app now says "Advisory only."

## State left on the phone

- Pull Over 0.1 (release key) installed, with notification permission granted and the camera allowed once. Its drive log has the three demo episodes. The saved car address is `http://localhost:8090` with the test code `NOTTHECAR1`.
- `adb reverse` removed. Screen off, locked. No other app or setting was changed.
