# Lane PO-WEB: site and dash (Dec 11)

Prototype, not for real-world use. This note is for the docs lane and the orchestrator. It lists what is new on the web side, where it is in the code, the log for each claim, and what is not done.

Branch `lane/po-web`, PR #40. Nothing was deployed from this lane. The root `README.md`, `JUDGES.md` and `docs/QNX-MAP.md` were not edited. No existing evidence file was edited.

## What is new

| # | What | File and function | Evidence |
|---|---|---|---|
| 1 | `/evidence/` loads the result row of each of the 25 counted runs, checks each file's SHA-256, draws every run as a word and a shape per case (HIT, MISS, QUIET, FALSE ALARM, REF LOST, N/A) in a 5 by 5 grid, counts the totals per condition, compares them with the harness totals, and gives each headline number a Wilson 95% interval. Outcomes only | `web/site/src/evidence/counted.ts` (`projectRuns`, `parseCountedRuns`, `totalsFor`, `compareWithSummary`, `headlineOf`), `web/site/src/pages/evidence.ts` (`countedSection`, `runTile`, `marksOf`), `web/scripts/sync-evidence.mjs`, input `web/site/evidence-src/counted.json`, copies in `web/site/public/evidence/counted/` | red `evidence/web/counted-copy-red.log`, `sync-source-hash-red.log`, `sync-unknown-column-red.log`; green `unit-tests-green.log`, `sync-check-green.log` |
| 2 | The default replay is the final run on the current image (`evidence/target/wow-final-stream.jsonl`, log `wow-green.log`). It opens on a SIREN step and has three chapter buttons. Nothing plays by itself. The earlier run stays listed second, folded | `web/site/replay-src/wow-final.json`, `web/site/public/evidence/replays/wow-final.steps.json` and `index.json` (`poster`, `chapters`, `recorded.sha256`), `web/shared/replay.ts` (`parseReplayIndex`), `web/shared/steps.ts` (`indexOfSeq`), `web/site/src/pages/home.ts` (`startHome`), `web/site/src/chapters.ts` (`placeChapters`, `stepForSlot`) | red `evidence/web/replay-poster-red.log`, `chapter-slot-red.log`; green `unit-tests-green.log` |
| 3 | The hero, the frames beside the bench results and the share picture are the dash renderer drawing one step of the shipped replay, not pictures. The hero shows the car screen and the tall layout the phone apps follow | `web/site/src/frames.ts` (`stepView`, `frame`), `web/site/src/pages/home.ts`, `web/site/index.html` | screenshots (see Gates); `web/tests/text.test.ts` checks the markup and the caption |
| 4 | `/how/` draws the system as a picture (zones, boxes, wires), the priority bars, and one row per row of `docs/QNX-MAP.md` (17 WIRED, 3 PLANNED, 1 CUT at `c7c35fe`) | `web/site/src/content/arch.json`, `web/site/src/content/qnx.json`, `web/site/src/pages/how.ts` (`drawArch`, `drawPriorities`, `drawPieces`), `web/site/src/styles/how.css` | red `evidence/web/picture-not-in-code-red.log`, `map-rows-red.log`; green `unit-tests-green.log` |
| 5 | `/app/` reads one data file. An APK is offered only as a file of this repository's GitHub releases, together with its SHA-256. Until then it says "APK coming" and "App Store link coming" | `web/site/src/content/app.json`, `web/site/src/pages/app.ts` (`apkReady`, `storeReady`) | red `evidence/web/app-download-red.log`; green `unit-tests-green.log` |
| 6 | Open Graph and Twitter card tags on every page and on the dash, made at build time from the page's own title and description, with a 1200 by 630 picture captured from `/og/` | `web/site/og.ts` (`ogTags`, `withOg`), `web/site/vite.config.ts` (`linkPreviews`), `web/dash/vite.config.ts`, `web/site/og/index.html`, `web/site/src/pages/og.ts`, `web/scripts/og.mjs`, `web/site/public/art/og.png` | `web/site/og.test.ts` (in `unit-tests-green.log`) |
| 7 | The dash shows no pairing QR and no address in replay mode, and says why. A `?replay=1` link always plays the first file and does not change what Setup saved | `web/dash/src/main.ts` (`fillPair`), `web/dash/index.html` (`#pair-replay`), `web/dash/src/config.ts` (`resolveConfig`, `toStored`) | `web/scripts/shots.mjs` checks the dialog in the replay flow; red `evidence/web/dash-saved-replay-red.log`; green `unit-tests-green.log` |
| 8 | Header on its own ground; sections are never hidden ahead of a scroll; the site's dash links ask for the night theme; the bench numbers say "10 false alarms across 5 runs"; the disclaimers sit once in the footer, and the hero says where the tests were run | `web/site/partials/header.html`, `web/site/src/motion/chrome.ts` (`startEntrances`), `web/site/src/styles/site.css`, `web/site/index.html`, `web/site/how/index.html` | red `evidence/web/copy-counts-red.log`; green `unit-tests-green.log`; the shots script fails if a section is unseen in a whole-page capture |

## Facts the shared docs can use

- The site ships no lead, block, late or dropped column and no recorded time. The copy of `runs.csv` keeps 10 of its 16 columns: `cond`, `run`, the hit and early flags, the false-alarm count and the reference-lost flag.
- Headline numbers on `/evidence/`, counted in the browser: siren alone 25 of 25 runs with a hit; siren under a song (the 5 normal runs) 3 of 5; the song's own siren with the filter on, 1 of 20 runs with a false alarm (1 in all); with the filter off, 5 of 5 runs (10 in all); siren with the stereo killed, 5 of 5. Each has its Wilson 95% interval on the page. They are the numbers in `evidence/prereg/summary.txt`; this lane measured nothing new.
- The clip in the replay is `under-music.wav`, which the run log marks as a siren 6 dB under the music (`evidence/target/wow-green.log`, lines 55 to 57). The counted runs used another clip, and no committed measurement gives its level against the song (`evidence/prereg/README.md`). The home page now says which is which.
- The replay on the home page and the dash is 27 steps from the final run. Its chapters are at `seq` 230959 (SIREN, reference OK, stereo running), 230973 (reference LOST, the stream lists the stereo's pid as 0) and 230987 (SIREN, reference LOST).
- The home page has one outside fact: "37.5 million American adults report some trouble hearing", linked to the NIDCD quick statistics page, read on 2026-12-11 ("Approximately 15% of American adults (37.5 million) ages 18 and over report some trouble hearing").
- Site address used in the link preview tags: `https://pull-over-web.vercel.app` (`web/site/og.ts`, `SITE_ORIGIN`). Change it there if the address changes.

## One-edit switches for the orchestrator

- **A QNX map row changes** (for example the media disk): edit its entry in `web/site/src/content/qnx.json` (`status`, `sentence`, `evidence` with the full commit and the log path) and set `map.commit` to a commit that holds every log listed. `qnx.test.ts` fails while the counts per status differ from `docs/QNX-MAP.md`, so a map edit and this edit go in the same merge.
- **A new counted set** (the PREREG amendment): add one entry to `web/site/evidence-src/counted.json`, run `npm run sync:evidence` in `web/`, commit the copies and the manifest.
- **The APK or the App Store page exists**: fill `web/site/src/content/app.json`.
- **A box in the picture changes** (for example the iPhone app after it meets the live bridge): edit its entry in `web/site/src/content/arch.json`. It needs a `proof` (a file and a pattern in the code).
- **Phone wording**: the home page, `/app/` and `/how/` still say "iPhone not yet tested with QNX". That was true on `main` at `c7c35fe`. Change it only with a committed record.

## Gates

All on the Mac, against the local preview of the built site. Nothing was deployed.

| Gate | Result | Record |
|---|---|---|
| Unit tests (`npm run test`) | 20 files, 293 tests, all pass | `evidence/web/unit-tests-green.log` |
| Lint and TypeScript strict (`npm run lint`) | pass | `evidence/web/lint-green.log` |
| Full build (`npm run build`: typecheck, evidence check, both bundles) | pass | run locally; the Web job in CI runs the same three commands |
| Screenshots, Chromium, 1440 and 390 px, motion on and reduced | no problem found by the script | `evidence/web/shots-chromium.log` |
| Screenshots, WebKit, same sizes and motion | no problem found by the script | `evidence/web/shots-webkit.log` |
| axe on every page (Chromium, 24 runs) | 0 violations | `evidence/web/axe-chromium.json` |
| Dash: every state, the replay, the dialogs (Chromium, 1440 px) | no problem found by the script | `evidence/web/shots-dash.log` |
| Lighthouse, 5 pages desktop and home mobile | accessibility 100 and best practices 100 on every page; performance 97 to 100; SEO 63 to 66 because the site is closed to search engines on purpose | `evidence/web/lighthouse-scores.json` |
| Whole-page capture before any scroll | every section is there to see (the script checks it on every page) | the shots logs |
| Text rules (no em dash, en dash or curly quote; both honesty lines; never-say list) | pass | `web/tests/text.test.ts`, in the unit test log |

I looked at the captures of every page at both widths in Chromium, and at the home page, `/evidence/`, `/how/` and `/app/` in WebKit.

## Review

- Round 1, Codex (GPT), the whole lane diff against `c7c35fe`, read-only: 0 HIGH, 14 MEDIUM. All 14 were checked against the files. 13 were fixed (commits `f8933f6` to `bf5e9cf`): two test results named as one on the home page; case and condition labels on `/evidence/` (a run plays up to four cases; "no reference in use" with the filter off; FLAT also drops the fixed-priority flag); the priority log link pinned to a commit that did not hold the log; the priorities row citing a commit the map gives for another log; the slog2 sentence (six C++ programs, not the gate); two ring readers missing from the picture; a saved replay choice changing what a link plays; the pairing words; column order between the two copy makers and the reader; doubled totals; frames tied to a chapter's place in a filtered list; download addresses checked by pattern before parsing. One was a wording fix, not a defect: the arrow is the pull-over side from the `side` setting (`web/DESIGN.md`, section 5), and the caption now says so.
- Round 2, Gemini, the fix diff only: 0 HIGH, 1 MEDIUM (a totals line that could say "no reference in use" over a recorded loss). Fixed in `f391cfc`, with a test.
- Round 3, Codex, the fix diff only: 0 HIGH, 4 MEDIUM, all fixed (commits `eabc537` to `c2f8cfb`): a key line that said there was no stereo signal with the filter off (there was; the listener did not use it as a reference); a dash link that could erase the replay file saved in Setup when the theme button saved; a release-tag pattern that was too narrow; a test of the frames that could not fail (chapter placement is now one function, `web/site/src/chapters.ts`, with a missing chapter as a case; red log `evidence/web/chapter-slot-red.log`). Three rounds is the cap, so there was no fourth. The round 3 fixes were checked by tests and planted failures, not by another model.

## Not done, and why

| Item | Status | Why, and what it needs |
|---|---|---|
| 3D cabin backdrop in the hero (Blender) | NOT DONE. CHOSEN | It was optional in the brief. The Mac was saturated while this lane ran (the orchestrator asked every lane to keep graphics load down), and a headless render would have added to it. The hero already shows the live dash and the tall layout. It needs a Blender session on an idle Mac, then a reduced-motion and speed check. |
| Lighthouse through the chrome-devtools MCP | DONE another way. FORCED | The orchestrator asked lanes not to use the MCP attached to Stephen's own Chrome. Lighthouse 12.8.2 was run from npm against a headless test browser instead. |
| axe in WebKit | NOT DONE. CHOSEN | The shots script runs axe in Chromium only, as before this lane. WebKit got the screenshot run and the script's own checks. |
| Dash screenshots in WebKit and at 390 px | NOT DONE in this pass. CHOSEN | The only dash change is the pairing dialog in replay mode. To keep load down, the dash run was Chromium at 1440 px. `npm run shots -- dash` runs the rest. |
| A key for the bottom row on the dash itself | NOT DONE. CHOSEN | The home page now explains Sound, Stereo ref and AI check under the replay. The dash's own words were left alone, so the web and the phone apps keep the same fixed strings (`web/DESIGN.md`, section 7). |
| The story lead in "Who it is for" | NOT DONE. CHOSEN | It is a real person's death. That wording is Stephen's call. The section got one sourced number instead. |
| Deploy | NOT DONE. FORCED by the brief | The orchestrator deploys after the merge. After that, check the share picture at `https://pull-over-web.vercel.app/art/og.png` and the tags on the served pages. |

## Notes for whoever merges

- `docs/QNX-MAP.md` and `web/site/src/content/qnx.json` now move together: a map row that changes status turns `qnx.test.ts` red until the site's entry is edited.
- `web/site/src/content/arch.json` says the iPhone app is "Simulator only. Plays the recorded run." and the pages say "iPhone not yet tested with QNX". If the phone lane commits a record of the iOS app on the live bridge, these lines need an edit in the same merge.
- The phone apps still play the earlier run (`evidence/replays/wow-siren-under-music.jsonl`). The site now plays the final run. Both are labelled.
- `evidence/target/README.md` says the site ships `wow-siren-under-music.steps.json`. That is still true (it is listed second), and the site also ships `wow-final.steps.json`. This lane did not edit that README.
