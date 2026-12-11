# Android release APK signed with the project's release key, 2026-12-11

The first Android build signed with a release key instead of the local Android debug key. Earlier APKs (`evidence/android/release-install.md`) were debug-key builds for sideload tests.

## The APK

- File: `pullover-0.1-release.apk`, 32,287,626 bytes, SHA-256 `dce1c7be020c6cbde482f17c7dae7bdebf8aa97b266d28f5942d4bb0e9475f4a`. The APK is not in the repository.
- Built from commit `18a22bb` on `lane/po-phone` (the `mobile/android` tree was clean): `./gradlew :app:assembleRelease` with JDK 25 (the Android Studio runtime), then `apksigner sign` (build-tools 36.0.0) with the release key.
- Version: `versionCode` 1, `versionName` 0.1, `minSdk` 26, `targetSdk` 36.
- Signature (`signature.log`): APK Signature Scheme v2 and v3, one signer, `CN=Pull Over, O=Stephen Sookra`, RSA 4096, certificate SHA-256 `8bd2f1ab978db2497a062c55b169031ec364a7fae123d55d189728946c06d945`. A phone that has an earlier debug-key build must uninstall it first: Android refuses an update signed by a different key.
- The release key is a PKCS12 keystore kept outside the repository, with its password in the macOS Keychain of the build Mac. Neither is in any file here.

## Checks on the file

`check_apk.py` reads the APK only. `words-green.log`: the bundled recorded run is the same file as the iPhone demo drive (SHA-256 `8c8c7ffd...`), the dex code holds "Siren detected." and "No siren warning.", and it holds neither "Emergency vehicle near." nor "No siren heard.". `words-red.log` is the same check on an earlier local APK, which still had the old lines (4 failures).
