# Pull Over for Android

The phone shows warnings from the QNX car computer. QNX decides the warning independently of the phone, and the dash displays it while the bridge is reachable. Pull Over is a prototype for QNX in QEMU. Use it for bench testing only. A Pixel 10 bench test read the bridge over USB (`evidence/android/README.md`). Later, the release APK on a locked Pixel 10 opened its full-screen SIREN alert during a live QNX drive, when QNX raised SIREN on a recorded siren (`evidence/android/pixel-release/README.md`). A camera scan of a real dash QR and settings writes with the car's pairing code are still untested.

After the `android-v0.1` APK, we fixed reconnection when the bridge has no state, recalled source labels, silence age, logging across source changes and TalkBack updates.

## Run a drive

1. Bench setup only. Use a bridge address the phone can reach. The default QEMU forward listens only on the Mac (127.0.0.1:8090), so the bench test used USB with `adb reverse`. In Pull Over, scan the dash QR or enter that address. Include the port if it differs from 8090.
2. Tap **Start drive**. Allow notifications to get alerts when the app is in the background. On Android 14 or later, use **Settings > Full-screen alert access** if you want Android to open the alert on a locked screen. Android may use a heads-up notification while the phone is in use or if full-screen access is off.
3. Tap **End drive** in the app or the ongoing notification when finished. Check **Drive log** for the start, observed duration, pattern and source of each siren episode.

The QR reader accepts three forms and nothing else:

- `http://<host>:<port>`: the address alone. This is enough to read the state.
- `http://<host>:<port>/?pair=<code>`: the address with the pairing code.
- `pullover://pair?url=<percent-encoded address>&code=<code>`: the same two facts as a link.

A code has 1 to 32 letters, digits or hyphens. A scan never changes the car address by itself. The scanned address and code wait under **Scanned address** until you tap **Use this address** or **Ignore the scan**. You can also type the address, and the code from the car screen, in the two fields. During a live drive, the address in use is in **Details** and in **Settings**.

A `pullover://pair` link tapped or scanned outside the app opens the app too. The link goes to a small screen with no window. That screen is in no Recents entry and is never saved. It hands what the link asks to the pairing screen in memory and closes, so the link and its code are not the intent of the app's Recents entry, which Android keeps on disk. The app treats the link as a scan: the address and code wait under **Address from a link** until you tap **Use this address** or **Ignore the link**. If a second link comes in while a question is on screen, a tap on the old button accepts nothing: the new question shows, and it needs its own tap. The same holds for a press that is still held when the question changes: its release accepts nothing. A link never puts an address in use and never starts a drive by itself. A link the app can not read changes nothing and shows the reason. Any app or web page on the phone can open such a link, so check the address on the dash before you accept it.

Reading the state needs no code: anyone who can reach the bridge can read it, so use a trusted local network. Changing a setting needs the code. The app sends it as `Authorization: Bearer <code>` on every `POST /settings` and never on `GET /state`. It keeps the code in memory and does not save it: not in preferences, not in the drive log and not in saved screen state. A code typed or scanned on the pairing screen survives a screen turn and is gone when the app's process ends. A new address drops the code, so a code never rides to another car.

To request a different side, open **Settings** during a drive and tap **Request left** or **Request right**. The screen shows the bridge's answer, including its reason. With no code the two buttons are off and the screen says **Pair with the code on the car screen to change settings.** If the car answers 401 (wrong or missing code) or 403 (no code set on the car), the screen says so in plain words under **Not changed**. The alert arrow follows the side in the state stream.

## How it connects

- The app uses the version 1 [state protocol](../../docs/STATE-PROTOCOL.md). It shows **LINK LOST** after 1,500 ms with no state frame and no heartbeat. Any valid state frame clears **LINK LOST**, including a resend of the last one. A heartbeat clears it too: back to the state when the stream has already given one, and to **CONNECTING** when it has not, because a heartbeat on a new connection can not prove what the state is. A stream that ends shows **CONNECTING**, never a stale state. When the last state was **SIREN** or **CLEARING**, the screen adds what it last heard and how long ago. The alert and the vibration stop while the phone does not know. When **SIREN** comes back within 10 s on the same `boot_id`, with the same source (LIVE, REPLAY or MIXED) and with no other state in between, the drive log keeps it as the same siren, not a second one. A siren with a different source is a new entry: its label says where the sound came from, so one entry never mixes two sources. Its length then runs from its first frame to its last, the break included. A siren that does not come back keeps the length of its last frame. A connection that fails before the car answers counts as silence. It shows **LINK ERROR** for bad data: malformed JSON, an unsupported version, a missing or invalid field, a `seq` that goes backwards with the same `boot_id`, the same `seq` with different content, an HTTP status other than 200, a wrong content type or a redirect. On **LINK ERROR** the app stops reading that stream and closes it. After a stream ends, the app waits 250 ms before it connects again, and twice as long after each failure in a row, up to 2,000 ms. The wait starts over only after a stream that kept a state current for 5 s in one piece, with no **LINK LOST** in between, and did not end in **LINK ERROR**. **LINK ERROR** holds through silence, heartbeats and later frames, and clears only on the first valid state frame of a new connection. The unit tests read the shared cases in [docs/contract/vectors.json](../../docs/contract/vectors.json), the same file the dash and the iPhone app pass. The app also follows the rule the protocol marks SHOULD: a frame with a `boot_id` that the app saw replaced by another one is **LINK ERROR**. The `should_links` cases in that file cover it. A frame with `source` `NONE` means no input is selected on the car. The app accepts it and shows the label **No input** on the screen, in the notification and in the drive log. Any other unknown `source` value is **LINK ERROR**. It displays **RESTARTING** and **STATE SERVICE DOWN** with the state before and its age. On **LINK LOST** and **LINK ERROR** the screen says it can not warn and shows **Watch the dash**.
- Android uses a `connectedDevice` foreground service because the app monitors the car computer over a local network during a user-started drive. The service keeps the link and silence timer running when the screen is off. It holds a partial wake lock for that drive and releases it at the end.
- Cleartext is denied by default. Android's network security config permits one reserved transport name. The client maps it to the entered private or local IP address, or resolves the entered `.local` name and rejects any nonlocal result. It connects directly, disables redirects and proxies, and sends only `GET /state` and `POST /settings`. An answer that asks for a retry (HTTP 503 with `Retry-After`) is a fault like any other: the app does not send the request again by itself. One answer is different: the car can answer a settings request with 429 for up to a second after wrong pairing codes, from this phone or any other device. The app then sends that settings request once more after 1 second. If the car answers 429 again, the app shows "The car is busy. Try again in a second." The app never sends a settings request again after 401 or 403. It reads stream lines that end with CR, LF or CRLF. It reads at most 16 KiB per stream line, 64 KiB per stream event (bytes on the wire, line ends included; comment lines are not counted) and 4 KiB of a settings reply. A longer stream line or event shows **LINK ERROR**. A longer settings reply shows a settings error. The app never calls `/health`.
- The car address must be plain `http://` to `localhost`, a `.local` name, or an IP in one of these ranges: 127/8, 10/8, 172.16/12, 192.168/16, 169.254/16, `::1`, `fd00::/8` or `fe80::/10`. Anything else is refused with a message that says why, including an IPv4 address in a short or zero-padded form and an IPv4 address written inside an IPv6 one. The bridge has no TLS, so `https://` is refused too, with its own message. The rule is the same for a typed address and a scanned one, in every QR form.
- CameraX and the bundled ML Kit scanner process QR codes on the phone. The manifest removes the scanner's diagnostic upload backend and job entry points. The app includes no analytics or ads. The Room log stays on the phone.

## Limits

- Use the car's IPv4 address or .local name; link-local IPv6 needs an interface and is not supported on Android.
- A pairing link is kept out of the app's Recents entry only when it comes the normal way, by a tap or a scan, through the link screen. The main screen is open to other apps, because the launcher must start it. Another app that names the main screen directly can attach a pairing link to that start. The app does not read such a link. A source review found that Android 12 can still keep it, code included, with the Recents entry on disk. This is accepted for the prototype. It was found in review and not tested on a phone.

## Design

The app follows the shared design reference, `web/DESIGN.md` (first pushed at `b4648a8` on `lane/site`), so the site, the dash and both phones read as one product.

- Two colour systems. Brand colours (Signal, Ink, Paper) are for pairing, the drive log and settings. The warning screen uses the state colours only. State colours are fixed: the app does not use Android dynamic colour.
- Every state is a word plus a shape plus a tone, never colour alone. The twelve state shapes are the dash's shapes, drawn natively (`StateShapes.kt`). The words are the dash's fixed strings (`Presenter.kt`).
- The SIREN arrow shows the side to pull over to. It follows the side setting. It is not a direction and nothing labels or animates it as one.
- State changes are cuts. One thing moves on the warning screen: the white alert frame, which steps once per second. With **Remove animations** on, the frame stays solid and the pairing entrance does not play.
- Type: Barlow Condensed 800 for display and Inter Tight for text, both bundled in `res/font` under the SIL Open Font License 1.1 (licence texts in `assets/licenses`). Caveat is not bundled: the reference keeps hand notes for the website.
- The state word and the action are sized from the screen, so they stay the largest things at any font scale. Other warning-screen text follows the font scale up to 2.0 where space allows. Brand screens follow the font scale fully and scroll.
- The ongoing notification names the current state in words. The siren notification says **SIREN** and the configured side (**PULL OVER RIGHT** or **PULL OVER LEFT**), then **Watch the dash.** The phone is not on the warning path.
- The app icon is our own mark (a turn-right arrow on Signal) with a one-colour layer for themed icons. The splash shows the same mark.

## Demo drive

Use **Play wow-siren-under-music** to try the same display and haptics from a bundled recording file. Demo playback stays in the app and ends when you leave it.

The bundled file is a recorded state stream of a real QNX run. It is a byte-for-byte copy of `evidence/replays/wow-siren-under-music.jsonl` from commit `7395026` on `lane/qnx-core`, kept in `mobile/shared/replays/`. A unit test checks its SHA-256 (`ReplayAssetTest`). The run was made on a QNX 8.0 guest in QEMU on a Mac. A recorded clip was played into the guest, not a live microphone. The demo picker says so before the file plays.

- The replay warning screen labels the recording **REPLAY**, with **Recorded QNX run: wow-siren-under-music** beside it.
- A frame recorded with the song mixed in software says **REPLAY, song mixed in software**.
- The drive log keeps the same labels: a siren episode saved from this demo is listed with **REPLAY** and **Recorded QNX run: wow-siren-under-music**.
- The app shows every replayed frame as **REPLAY**, whatever source word the file holds. The first four objects in this file say `"source": "LIVE"` although no live microphone was connected. That is a label defect of the QNX build that made the recording. The file is not changed; the app does not show that word.
- In this recording the test kills the stereo part way through. The recording reports `"ref": "OK"` until the second clip begins, then reports `"ref": "LOST"`, so the demo shows **Stereo ref OK** until then. That is what the QNX build sent.

A file whose name starts with `PLACEHOLDER` is a hand-made example, not a recorded run. It says **PLACEHOLDER, not a QNX run** on screen and in the drive log, and it never gets the recorded-run label. No placeholder file is bundled now. Entries saved by an earlier build hold only the source word.

## Build and sign

Use JDK 25 and Android SDK Platform 36. Set `ANDROID_HOME` to your SDK directory, or let Android Studio write the ignored `local.properties`. Run these commands from `mobile/android`.

```sh
./gradlew :app:assembleDebug :app:testDebugUnitTest
./gradlew :app:assembleRelease -PlocalRelease=true
```

The unit tests include screen tests that draw and touch the pairing screen on the computer, with no phone (Robolectric). The first run downloads the Android runtime that Robolectric needs.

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

Done so far: a Pixel 10 bench test read the QNX bridge over USB and logged a vibration for each of two warnings (`evidence/android/README.md`). On a locked Pixel 10, the release APK woke the phone, showed the full-screen SIREN alert over the lock screen and vibrated once per siren during a live QNX drive (`evidence/android/pixel-release/README.md`, lane notes in `docs/lanes/po-pixel.md`). Before a release, still test a camera scan of a real dash QR, settings writes with the car's pairing code, a live QNX stream over a network instead of USB, TalkBack with large text, and a locked phone with full-screen access turned off.
