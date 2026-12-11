# Docs fold: the site's phone wording (host only)

Prototype, not for real-world use. Host only: these logs are web unit tests on the Mac. Nothing here ran on QNX.

The site said "iPhone not yet tested with QNX" on the home page, `/app/` and `/how/`. That stopped being true when the iPhone app read the QNX bridge in the iOS Simulator (`evidence/ios/live-bridge/README.md`). The pages now say the iPhone app has read the QNX stream only in the iOS Simulator, not on a physical iPhone yet, and they name the locked-phone alert from the published Android app (`evidence/android/pixel-release/README.md`). Each sentence links its record.

| File | What |
|---|---|
| `site-phone-words-red.log` | The new tests in `web/tests/text.test.ts` against the pages before the edit: the locked-phone test and the iPhone test fail (exit 1) |
| `site-phone-words-green.log` | The same tests against the edited pages: all pass (exit 0) |

Paths in the logs are shortened to `~`.
