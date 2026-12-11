# Pull Over for iPhone: privacy policy

Effective 11 December 2026. Applies to the Pull Over app for iPhone (bundle id `com.stephensookra.pullover`).

Pull Over collects no data. It has no account, no analytics, no advertising, no tracking and no third-party code that sends data anywhere. We (the Pull Over team) do not receive anything from the app.

## What the app stores on your phone

- **The car address** you pair with (for example `192.168.1.20:8090`), in the app's own settings.
- **The pairing code**, if the dash shows one, in the iOS Keychain, kept for this device only.
- **The drive log**: for each siren during a drive, its start time, how long it lasted, the siren pattern, the source label from the warning stream (for example LIVE, REPLAY, MIXED or No input), whether the link to the car stayed up (not shown for a replay) and how the siren ended (for example the next state, or the end of the drive). No location, no audio and no other data is logged.

We never receive any of this. The car address and the drive log are app data, so they are included in your iPhone's own backup (to iCloud or to a computer) if you back up your phone, like other app data. The pairing code is kept for this device only and is not moved to another phone.

## What the app sends

Automatic requests go only to the car computer address you set, over plain HTTP on your local network:

- `GET /health` to check the address when you pair, before the car is saved.
- `GET /state` to read the warning state during a drive.
- `POST /settings` with the pull-over side you ask for, and your pairing code, when you send a request from Settings.

The app accepts loopback, private and link-local literal addresses, and `.local` names, and refuses other addresses. The privacy policy and support links open in your browser only when you tap them. The demo drive uses no network at all: it plays a recording that is inside the app.

## Permissions

- **Camera**: only to scan the pairing code on the car's dash. Images are not saved or sent.
- **Local network**: to reach the car computer.
- **Notifications**: a siren alert from the app itself while it is in the background. These are local notifications; no server is involved.
- **Live Activities**: the warning state on the Lock Screen and in the Dynamic Island during a drive.

You can turn each of these off in iOS Settings. Without the camera, type the car address instead. Without local network access, the app cannot reach the car computer; the demo drive still works. Without notifications or Live Activities, the app still shows warnings on its own screen, and its Settings tab shows which of these two are on.

## Deleting your data

- Delete one siren from the drive log by swiping it, or all of them with **Delete all** on the Log tab.
- Remove the car address and the pairing code with **Forget this car** in Settings.
- Deleting the app removes the car address and the drive log. iOS may keep Keychain items after an app is deleted, so use **Forget this car** first to be sure the pairing code is removed.

## Children

The app is not directed at children and collects no data from anyone.

## Changes

If this policy changes, the new version is published at this address with a new effective date.

## Contact

Questions or problems: https://github.com/StephenSook/pull-over/issues
