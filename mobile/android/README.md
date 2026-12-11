# Pull Over for Android

The phone shows warnings from the QNX car computer. QNX decides the warning and displays it on the dash even when the phone is off. Pull Over is a prototype for QNX in QEMU. Use it for bench testing only.

## Run a drive

1. Connect the phone to the car computer's local network. In Pull Over, scan the dash QR or enter its HTTP address. Include the port if it differs from 8080.
2. Tap **Start drive**. Allow notifications to get alerts when the app is in the background. On Android 14 or later, use **Settings > Full-screen alert access** if you want Android to open the alert on a locked screen. Android may use a heads-up notification while the phone is in use or if full-screen access is off.
3. Tap **End drive** in the app or the ongoing notification when finished. Check **Drive log** for the start, observed duration, pattern and source of each siren episode.

The QR reader accepts `http://<host>:<port>?code=<short-code>` or the same address and code separated by whitespace. The app shows the code for comparison with the dash. Version 1 defines no pairing endpoint or code field, so the code stays on the phone and provides no authentication. Use a trusted local network.

To request a different side, open **Settings** during a drive and tap **Request left** or **Request right**. The screen shows the bridge's answer, including its reason. The alert arrow follows the side in the state stream.

## How it connects

- The app uses the version 1 [state protocol](../../docs/STATE-PROTOCOL.md). It shows **LINK LOST** after 1,500 ms of silence and **LINK ERROR** for malformed or unsupported state. A fresh state frame is required after either condition. It displays **RESTARTING** and **STATE_DOWN** with the reported audio age.
- Android uses a `connectedDevice` foreground service because the app monitors the car computer over a local network during a user-started drive. The service keeps the link and silence timer running when the screen is off. It holds a partial wake lock for that drive and releases it at the end.
- Cleartext is denied by default. Android's network security config permits one reserved transport name. The client maps it to the entered private or local IP address, or resolves the entered `.local` name and rejects any nonlocal result. It connects directly, disables redirects and proxies, and sends only `GET /state` and `POST /settings`.
- CameraX and the bundled ML Kit scanner process QR codes on the phone. The manifest removes the scanner's diagnostic upload backend and job entry points. The app includes no analytics or ads. The Room log stays on the phone.

## Demo drive

Use **Play placeholder replay** to try the same live display and haptics from a bundled recording file. Demo playback stays in the app and ends when you leave it. The example is hand-authored and contains no measured output. Add real QNX JSONL recordings to `mobile/shared/replays/` and rebuild to include them in the demo picker. All demo frames say **REPLAY**, and frames from a file whose name starts with `PLACEHOLDER` say **PLACEHOLDER REPLAY**.

## Build and sign

Use JDK 25 and Android SDK Platform 36. Set `ANDROID_HOME` to your SDK directory, or let Android Studio write the ignored `local.properties`. Run these commands from `mobile/android`.

```sh
./gradlew :app:assembleDebug :app:testDebugUnitTest
./gradlew :app:assembleRelease -PlocalRelease=true
```

The second command produces `app/build/outputs/apk/release/app-release.apk`. It uses the local Android debug keystore, usually `~/.android/debug.keystore`, for sideload testing. APKs and keystores are ignored by Git.

For a real release, Stephen should build without `localRelease` and sign the unsigned APK with his own release key. For a Google Play release, use the project's registered upload key and Play App Signing. Use Android Studio's **Generate Signed Bundle / APK** flow to create a signed Play bundle.

```sh
./gradlew :app:assembleRelease
ANDROID_BUILD_TOOLS="$ANDROID_HOME/build-tools/36.0.0"
"$ANDROID_BUILD_TOOLS/apksigner" sign \
  --ks /path/to/private-release.jks --ks-key-alias release \
  --out app/build/outputs/apk/release/pullover-release.apk \
  app/build/outputs/apk/release/app-release-unsigned.apk
"$ANDROID_BUILD_TOOLS/apksigner" verify --verbose --print-certs \
  app/build/outputs/apk/release/pullover-release.apk
```

Enter passwords at the signing prompt. Keep the keystore in private storage.

Before a release, test a real dash QR, a live QNX stream, TalkBack with large text, and the vibration and notification behavior on a locked phone. Test with full-screen access both enabled and disabled.
