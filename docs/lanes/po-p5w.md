# Lane PO-P5W: stale text, dash key, browser checks, judging probe (Dec 12)

Prototype, not for real-world use. This note is for the docs lane and the orchestrator. It lists what is new, where it is in the code, the log for each claim, and what is not done.

Branch `lane/po-p5w` from `199d12a`. Nothing was deployed from this lane. No guest code, no existing evidence file and no PREREG text was edited. `tools/verify_evidence.py`, `tools/numbers.py`, `web/site/src/evidence/` and `web/site/evidence/` were not touched. New logs are in `evidence/web-p5w/`.

## What is new

| # | What | File and function | Evidence |
|---|---|---|---|
| 1 | `/how/` draws its status legend from the pieces it shows. Today every piece is WIRED, so the legend has one entry and no unused PLANNED line | `web/site/src/legend.ts` (`pieceStatus`, `legendFor`, `STATUS_MEANING`), `web/site/src/pages/how.ts` (`drawPieces`), `web/site/how/index.html` (`#qnx-legend` is empty in the HTML) | red `how-legend-red.log`, green `how-legend-green.log`; browser check in `e2e/site.e2e.ts` |
| 2 | Stale words fixed: the `/judge/` notice comment (the first replay is a recorded QNX run), `mobile/android/README.md` (the locked Pixel 10 alert test is done; camera QR scan, settings writes with the car's pairing code, a network stream, TalkBack with large text and a locked phone with full-screen access turned off are still untested), `web/README.md` (the APK is on the `android-v0.1` release; only the App Store address is empty) | `web/site/src/pages/judge.ts`, `mobile/android/README.md` lines 3 and 93, `web/README.md` | `web/tests/stale.test.ts`; red `stale-judge-red.log`, `stale-android-readme-red.log`, `stale-web-readme-red.log`; green logs of the same names |
| 3 | The dash page has a one-line key under the warning screen: "Sound: how new the last sound is. AI check: ON when the helper program runs. Stereo ref: the stereo's signal the filter uses." Plain HTML outside the warning screen, so the phone apps and the state-line parity test are unchanged. It never moves | `web/dash/index.html` (`#facts-key`), `web/dash/src/dash.css` (`.key`, fixed rows 3 to 5) | `web/dash/src/key.test.ts`: red `dash-key-red.log`, green `dash-key-green.log`, `dash-key-colon-green.log`; on-screen order red `e2e-key-order-red.log` (in a replay the key sat above the screen), green `e2e-key-order-green.log` |
| 4 | Input word: already on main (`26d4933`, `web/shared/view.ts` `labelsOf`). The bridge sends `source` (`src/common/statejson.h`, `proto::source_name`). The dash shows LIVE, REPLAY, "MIXED, song mixed in software" and "No input". This lane adds browser checks for all four, and a `no-input` scenario to the stand-in bridge | `web/scripts/mock-bridge.mjs`, `web/e2e/dash.e2e.ts` | `e2e-green-final.log` |
| 5 | Playwright browser checks, run by CI: axe on every page and on every dash state (night and day) and dialog, in Chromium and WebKit, at 1440 and 390 px; no sideways scroll; no script errors; during a warning only the alert frame animates, at one step per second; a still of each, kept as the `web-e2e-stills` artifact. 168 tests | `web/playwright.config.ts`, `web/e2e/` (`checks.ts`, `site.e2e.ts`, `dash.e2e.ts`), `.github/workflows/ci.yml` (web job) | green `e2e-green.log`, `e2e-green-final.log`; planted faults fail it: `e2e-plant-no-key-red.log`, `e2e-plant-contrast-red.log` (axe fails in WebKit and Chromium), `e2e-plant-contrast-motion-red.log`. The stand-in bridge runs on port 48091, because QNX guests on this Mac forward 8090 and 8091, and the suite stops if the server on that port is not the mock: red `e2e-port-clash-red.log` (a guest took 8091 mid-run), green `e2e-port-48091-green.log` (with a guest on 8091) |
| 6 | The judging probe checks each route for its own page title (found on no other page) and the share image for PNG bytes over 100000. A 200 with the wrong page now fails | `tools/judging_probe.py`, `tools/judging_probe.json`, `.github/workflows/judging-probe.yml`, `tests/host/test_judging_probe.py` (added to the CI pytest list), `web/tests/probe.test.ts` | saved pages: right `probe-saved-right-green.log`, wrong `probe-saved-wrong-red.log`; the old checks pass the same wrong pages `probe-old-checks-pass-wrong-pages.log` (`old_probe_checks.py`); live site `probe-live-green.log`; `probe-pytest-green.log`, `probe-vitest-green.log`, planted non-unique string `probe-vitest-plant-red.log` |

## Facts the shared docs can use

- The dash has a key for its bottom row (`web/dash/index.html`).
- CI runs axe in WebKit as well as Chromium, on every page and dash state, at 1440 and 390 px. The po-web CHOSEN cuts "axe in WebKit" and "dash shots in WebKit and 390" are closed by this.
- `docs/lanes/po-q1.md` line 68 ("The dash shows no word for LIVE input") is out of date since `26d4933`. That note was not edited here.

## Not done, and why

- `web/DESIGN.md` has no line saying downloads are empty. Its store-button row describes the App Store link, which is still empty. Unchanged, apart from the new key row.
- No Actions dispatch of the judging probe, as asked. The live run was a local read of the deployed site.
- Nothing deployed. The key and the legend reach the live site only after merge and deploy.
- The stills are checked by the suite and by eye in this lane; there is no pixel comparison, because Linux and Mac fonts differ.
- The `web-e2e-stills` artifact is about 99 MB per CI run, kept 30 days. Public repo, so no billed storage today. Change `if: always()` to `if: failure()` in `ci.yml` to keep stills only for red runs.
