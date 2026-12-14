# Pull Over: website and dash

Two static front ends in one package.

- `site/`: the public website (home, `/judge/`, `/evidence/`, `/how/`, `/app/`, and `/og/`, the page the share picture is captured from).
- `dash/`: the in-car dash screen. The site build also puts it at `/dash/`.
- `shared/`: the state protocol parser, the client rules, the replay player and the warning screen. The site and the dash draw the same screen from the same code.
- `DESIGN.md`: the design system the site, the dash and the phone apps share.

Prototype, not for real-world use. Advisory, not a safety system.

## Run it

Use Node 22.13 or later (24 also works).

```sh
cd web
npm ci
npm run dev:site      # the website, http://localhost:5173
npm run dev:dash      # the dash, http://localhost:5174
npm run build         # typecheck, then build both into site/dist (dash at site/dist/dash)
npm run test          # Vitest
npm run lint          # ESLint, then TypeScript strict
npm run e2e:install   # once: Chromium and WebKit for Playwright
npm run e2e           # browser checks on the build (run npm run build first)
```

`npm run e2e` (`playwright.config.ts`, `e2e/`) starts the site preview and the stand-in bridge itself. It runs axe on every page and every dash state, in Chromium and WebKit, at 1440 and 390 px wide, and checks the dash key, the input word and that only the alert frame moves during a warning. CI runs it on every push and keeps the stills as the `web-e2e-stills` artifact.

## What is real and what is not

- **The drive is one real QNX run, step by step, with no recorded times.** The drive and phone replay were recorded on build 1. The Mac received the drive stream from the QNX 8.0 guest in QEMU (`evidence/target/wow-final-stream.jsonl`, run log `evidence/target/wow-green.log`). The recorded stream is not shipped. Times in it were taken on QNX under QEMU and on a public page would read as QNX timing. The site ships `site/public/evidence/replays/wow-final.steps.json` instead: one step per change on screen, in order, with the sound age reduced to "fresh" or "late" and no `t_ms`, `since_ms`, `age_ms` or `recv_utc`. The sound in that run is recorded (songs we generated, mixed into the mic in software, and a held-out siren clip played into the guest), never a live microphone, and every step says so. The captions are the site's own, written from the project fact sheet. The earlier run (`wow-siren-under-music.steps.json`, the one the phone apps play) stays listed second, with its known defects.
- **The replay opens on a SIREN step and has three chapters.** `poster` and `chapters` in `site/public/evidence/replays/index.json` name steps by their `seq`. Nothing plays by itself. A test checks that the poster is a SIREN step and that each chapter lands on what its label says.
- **The hero, the frames beside the bench results and the share picture are the dash code, not pictures.** `site/src/frames.ts` mounts the real renderer on one step of the shipped replay. `site/public/art/og.png` is a capture of the `/og/` page (`npm run og`). `site/public/art/dash-siren-bench.webp` is kept for a browser without scripts: frame 00125 of the dash capture of film take `po-t1-20261211T094057Z`, only cropped and scaled. `site/public/art/phone-siren-bench.webp` is `evidence/android/live-siren-2.png` (the Pixel 10 reading the QNX stream over USB), cropped to remove the status bar clock and the sound-age row.
- **The evidence page recounts the 25 counted runs in the browser.** `site/public/evidence/counted/prereg.runs.csv` is `evidence/prereg/runs.csv` without its lead, block, late and dropped columns (times in blocks, taken on QNX under QEMU), and `prereg.summary.txt` is the harness's totals for the same columns. The page checks each file's SHA-256 against `manifest.json`, draws every run as a word and a shape per case, counts the totals, compares them with the harness's, and gives each headline number a Wilson 95% interval. Outcomes only.
- **The app downloads come from one data file.** `site/src/content/app.json` holds the Android APK (`pullover-0.1-release.apk` on the `android-v0.1` GitHub Release of this repository, with its SHA-256) and the App Store address, which is still empty. An empty APK value shows as "coming". With no App Store address, the page gives the date the app was in Apple's review, so the line stays true if nobody edits it. An APK link is never shown without its hash.
- **`/get/android/` and `/get/ios/` are short links for printed QR codes.** They are 307 redirects in `vercel.json`, so the target can change without reprinting: `/get/android/` goes to the APK's release page and `/get/ios/` goes to `/app/` until `store.url` in `app.json` is set, then to the App Store page. `tests/get-links.test.ts` fails if a target does not match `app.json`. With `trailingSlash`, Vercel first sends `/get/android` to `/get/android/` (308), then the 307.
- **The picture and the QNX pieces on `/how/` are data, checked against the code.** `site/src/content/arch.json` (boxes, wires, priorities) names a file and a pattern for every box and wire, and `arch.test.ts` fails if one is not in the code, or if a priority is not the constant in `src/common/priorities.h` and the `pidin` line in `evidence/target/doctor-green.log`. `site/src/content/qnx.json` has one entry per row of `docs/QNX-MAP.md`; `qnx.test.ts` fails if the counts per status differ from the map. To flip a row, edit its entry (status, sentence, evidence) and move `map.commit`.
- **Link previews come from each page's own title and description** (`site/og.ts`, added at build time).
- `scripts/mock-bridge.mjs` is a stand-in for the bridge, for screenshots and manual checks. It is not QNX and it says so in every state object.

## Swap in a real replay

1. The recorded run must be in the repository under `evidence/replays/`, one state object per line with an added `t_ms`, as `docs/STATE-PROTOCOL.md` says.
2. Add an input file under `site/replay-src/` (it is not shipped): the source path, its SHA-256, the step file name to write, and the captions, each tied to the `seq` of the step it starts.
3. Run `UPDATE_STEPS=1 npx vitest run shared/steps.test.ts -t "the shipped steps are exactly"`. This checks the sources and writes the step files. Get the new file's hash with `shasum -a 256 site/public/evidence/replays/<name>.steps.json`.
4. List the step file first in `site/public/evidence/replays/index.json`, with `origin` (shown on every step), its `sha256`, where the source lives (`recorded`, with the source's own `sha256`), a `poster` step, `chapters` (a label and a `seq` each) and any `caveats`. The index refuses timed notes and any file that is not a step file.
5. Write the captions from the fact sheet. A test refuses a caption that calls the sound live, says LOST before the stream does, or says a microphone heard a room, and needs a caveat and a "no input" caption when the source has frames recorded as LIVE.
6. Put the same origin text in the `drive-origin` chip in `site/index.html`, so the page says it before any script runs. A test checks this too.
7. Run `npm run test` without `UPDATE_STEPS`. This checks the index, both hashes and the shipped steps against the recording.

The home page opens on the poster step and plays the first entry only when asked. The dash plays it by itself in replay mode. Both go one step at a time (at least 1.4 s per step; longer when a caption starts). A step file with any bad step, or any time field, is refused whole and the screen says why.

## Publish a counted set (a file change, not a code change)

1. Commit the runs under `evidence/` in the repository: a table with one row per run, and the harness's totals.
2. Add one entry to `sets` in `site/evidence-src/counted.json`: the source paths and their SHA-256, the columns to leave out (`drop`), the cases (which column holds a hit, a false-alarm count, a reference-lost flag), the conditions and the headline numbers.
3. Run `npm run sync:evidence`. It writes the copies under `site/public/evidence/counted/` and the set into `site/public/evidence/manifest.json`, with hashes. It refuses a source whose hash changed, and a source column that is neither read by a case nor listed in `drop`.
4. Commit the copies and the manifest. `npm run build` runs the same script with `--check` and fails if they are out of date. `site/src/evidence/counted.test.ts` makes the same copies with the page's own code and fails if the two differ.

The page then draws the new set under the first one. No lead, block or time column may ship: a kept column whose name reads like a time is refused.

The manifest's `logs` list (per-block and per-clip logs, `site/src/evidence/compute.ts`) is a proposal the QNX side has not taken up. It is empty and nothing is drawn from it.

## The dash

- Live mode reads `http://<this host>:8090/state` by default. Change the car address in Setup.
- A `?bridge=` link is only a proposal. The person at the screen confirms it in Setup. Only local HTTP addresses from the state protocol are accepted, and an address from a link is never saved.
- `?replay=1` plays the first replay file. `?theme=day` or `?theme=night` sets the theme. The site's links to the dash ask for night.
- In replay mode Pair phone shows no QR and no address: there is no car behind a replay.
- The client rules (LINK LOST after 1,500 ms, LINK ERROR on bad data, never a stale clear state) are in `shared/client.ts` with tests.
- The guest listens on 8080. QEMU forwards Mac port 8090 to the guest.

### Allow side changes from the browser

The browser can read the state by default. To change settings on a private bench, the operator must configure the bridge before it starts.

1. From the repository root, `python3 -I tests/target/run.py push` installs the bench files on a configured guest. It creates `.private/pair-code` on the Mac if needed and copies the code to `/tmp/po-secret/pair-code` in the guest. The bridge reads eight characters from the first line of this root-only file. To copy an existing code alone, use `python3 -I tools/guest.py put-secret .private/pair-code /tmp/po-secret/pair-code`.
2. Set the guest bridge's environment to include the exact dash origin. For `npm run dev:dash` at localhost, use `PO_BRIDGE_ORIGINS=http://localhost:5174`. Match the scheme, host and port. Omit the path and trailing slash. The default SLM entry for `po-bridge` sets no origin.
3. Start or restart the bridge on its default guest port. It reads both values only at startup.
4. In Setup, select the bridge, enter its address and the operator's code, then press **Use these**. Reopen Setup to request a side. The bridge can refuse a change during SIREN or CLEARING.

The dash keeps the code in memory until reload. **Pair phone** includes it in the QR only after setup. An address alone allows reading. Keep the QR private.

## Screenshots

```sh
npm run build
npm run preview:site          # terminal 1, port 4173
npm run preview:dash          # terminal 2, port 4174
PORT=8091 npm run mock        # terminal 3, the stand-in bridge
OUT=/some/folder/outside/the/repo npm run shots
```

This makes a picture of every page and every dash state at 1440 by 900 and 390 by 844, in Chromium and WebKit, with a reduced-motion run, and runs axe on each page. It also captures each whole page before any scrolling and fails if a section is still unseen there. Narrow a run with `ONLY_BROWSER`, `ONLY_VP` and `ONLY_PAGE`.

`npm run og` (with the site preview running) captures `/og/` into `site/public/art/og.png`.

## Deploy

`vercel.json` builds `site/dist` with the project root set to `web/`. Nothing here deploys by itself.

- Vercel gets only `web/`, so it runs `npm run build:bundles`: the same two Vite builds and the dash copy, without the typecheck. The typecheck covers the tests, and two tests import `docs/contract/vectors.json` from outside `web/`. CI runs the full `npm run build`, typecheck included, on every push.

- Deploy from `web/` to the dedicated Vercel project `pull-over-web` only. Before every `vercel --prod`, check that `web/.vercel/project.json` names `pull-over-web`. The dash ships inside the site at `/dash/`, so there is one project.
- Until submission day the site is closed to search engines: `site/public/robots.txt` says `Disallow: /` and `vercel.json` sends `X-Robots-Tag: noindex, nofollow`. To open it, change `Disallow: /` to `Allow: /` and delete the `X-Robots-Tag` line, then deploy. `tests/robots.test.ts` fails if only one of the two changes.

## Licences of what ships

- Fonts: Barlow Condensed, Inter Tight and Caveat, all SIL Open Font License 1.1.
- Lenis (MIT), uqr (MIT).
- GSAP with ScrollTrigger: free to use under the GSAP Standard License, which is not an open-source licence. Read it before any commercial use.
- All pictures, shapes and words are ours.
