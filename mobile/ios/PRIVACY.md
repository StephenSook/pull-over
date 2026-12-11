# Pull Over for iPhone: privacy policy

Effective 11 December 2026. Applies to the Pull Over app for iPhone (bundle id `com.stephensookra.pullover`).

Pull Over collects no data. It has no account, no analytics, no advertising, no tracking and no third-party code that sends data anywhere. We (the Pull Over team) do not receive anything from the app.

## What stays on your phone

- **The car address** you pair with (for example `192.168.1.20:8090`), in the app's own settings.
- **The pairing code**, if the dash shows one, in the iOS Keychain on this phone only.
- **The drive log**: for each siren during a drive, its start time, how long it lasted, the siren pattern, whether the data was live or a replay, and whether the link to the car stayed up. No location, no audio and no other data is logged.

None of this leaves the phone. It is not included in any upload to us, because the app sends nothing to us.

## What the app sends

The app talks only to the car computer at the address you pair with, over your local network:

- `GET /health` to check the car computer when you pair.
- `GET /state` to read the warning state during a drive.
- `POST /settings` with the pull-over side you ask for, and your pairing code, when you send a request from Settings.

The app refuses an address that is not on this phone or on a private or link-local network. The demo drive uses no network at all: it plays a recording that is inside the app.

## Permissions

- **Camera**: only to scan the pairing code on the car's dash. Images are not saved or sent.
- **Local network**: to reach the car computer.
- **Notifications**: a siren alert from the app itself while it is in the background. These are local notifications; no server is involved.
- **Live Activities**: the warning state on the Lock Screen and in the Dynamic Island during a drive.

You can turn each of these off in iOS Settings. The app still works without them, and its Settings tab shows whether notifications and Live Activities are on.

## Deleting your data

- Delete one siren from the drive log by swiping it, or all of them with **Delete all** on the Log tab.
- Remove the car address and pairing code with **Forget this car** in Settings.
- Deleting the app removes everything it stored.

## Children

The app is not directed at children and collects no data from anyone.

## Changes

If this policy changes, the new version is published at this address with a new effective date.

## Contact

Questions or problems: https://github.com/StephenSook/pull-over/issues
