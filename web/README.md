# Pull Over: website and dash

Two static front ends in one package.

- `site/`: the public website (home, `/judge/`, `/evidence/`, `/how/`, `/app/`).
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
```

## What is real and what is not

- **The drive is one real QNX run, step by step, with no recorded times.** The recorded stream (`evidence/replays/wow-siren-under-music.jsonl`, the dash stream the Mac received from the bridge on the QNX 8.0 guest in QEMU; run log `evidence/target/wow-green-7395026.log`) is not shipped. Times in it were taken on QNX under QEMU and on a public page would read as QNX timing. The site ships `site/public/evidence/replays/wow-siren-under-music.steps.json` instead: one step per change on screen, in order, with the sound age reduced to "fresh" or "late" and no `t_ms`, `since_ms`, `age_ms` or `recv_utc`. The sound in that run is recorded (songs we generated, mixed into the mic in software, and a held-out siren clip played into the guest), never a live microphone, and every step says so. The captions are the site's own, written from the project fact sheet, and the evidence page lists the recording's known defects (`caveats`).
- **The evidence page shows no counted numbers.** `site/public/evidence/manifest.json` lists no logs, so the page shows an empty state.
- **The hero and phone pictures are real screens from bench tests, not a car.** `site/public/art/dash-siren-bench.webp` is frame 00125 of the dash capture of film take `po-t1-20261211T094057Z` (the record is `evidence/film/po-t1-20261211T094057Z`), during the first recorded siren, cropped below the arrow. The crop removes the sound-age row and the sub-line "Emergency vehicle near.", which the dash replaced with "Siren detected." at `fc23dcf`, minutes after this take, because nothing measures distance. `site/public/art/phone-siren-bench.webp` is `evidence/android/live-siren-2.png` (the Pixel 10 reading the QNX stream over USB), cropped to remove the status bar clock and the sound-age row. Both are only cropped and scaled, never edited.
- **The app store links are empty.** `site/src/content/app.json` has an empty `url` for each store, and the page says "not published yet".
- **The QNX pieces on `/how/` follow `docs/QNX-MAP.md` at `8fbab9b` (main).** Each WIRED piece links its commit and log, pinned to that commit; one PLANNED piece is listed too.
- `scripts/mock-bridge.mjs` is a stand-in for the bridge, for screenshots and manual checks. It is not QNX and it says so in every state object.

## Swap in a real replay

1. The recorded run must be in the repository under `evidence/replays/`, one state object per line with an added `t_ms`, as `docs/STATE-PROTOCOL.md` says.
2. Add an input file under `site/replay-src/` (it is not shipped): the source path, its SHA-256, the step file name to write, and the captions, each tied to the `seq` of the step it starts.
3. Run `UPDATE_STEPS=1 npx vitest run shared/steps.test.ts`. It writes the step file. Without the variable, the same test fails if the shipped step file is not exactly the steps of the source, or if the source's hash changed. A missing source fails the test; it never skips.
4. List the step file first in `site/public/evidence/replays/index.json`, with `origin` (shown on every step), its `sha256`, where the source lives (`recorded`) and any `caveats`. The index refuses timed notes and any file that is not a step file.
5. Write the captions from the fact sheet. A test refuses a caption that calls the sound live, says LOST before the stream does, or says a microphone heard a room, and needs a caveat and a "no input" caption when the source has frames recorded as LIVE.
6. Put the same origin text in the `drive-origin` chip in `site/index.html`, so the page says it before any script runs. A test checks this too.

The home page and the dash play the first entry, one step at a time (at least 1.4 s per step; longer when a caption starts). A step file with any bad step, or any time field, is refused whole and the screen says why.

## Publish a number (a file change, not a code change)

1. Commit the run log under `site/public/evidence/`.
2. List it in `site/public/evidence/manifest.json`:

   ```json
   { "v": 1, "logs": [
     { "file": "normal-run-1.jsonl", "kind": "blocks", "title": "Normal, run 1",
       "platform": "QNX 8.0.5 in QEMU 11.1.4 (TCG), 4 vCPU, 4 GB, MacBook Pro M5 Pro",
       "sha256": "<lower-case hex of the file>" }
   ] }
   ```

3. The evidence page loads the file, checks the hash and counts the numbers in the browser.

**The log formats are a proposal from the site side. The QNX side has not agreed them yet.** They are in `site/src/evidence/compute.ts`:

- `kind: "blocks"`, one line per block the listener handled: `{"seq": 12, "stamp_ms": 768, "handled_ms": 790}`. Gives blocks handled, late blocks and dropped blocks.
- `kind: "cases"`, one line per test clip: `{"clip": "a.wav", "label": "siren", "onset_block": 40, "warn_block": 44}`. Gives hits, misses, false alarms, a Wilson 95% interval and the median lead time.

The definitions (64 ms block, late after 2 block periods, K = 8 blocks) are the ones in `docs/PREREG.md`.

## The dash

- Live mode reads `http://<this host>:8090/state` by default. Change the car address in Setup.
- A `?bridge=` link is only a proposal. The person at the screen confirms it in Setup. Only local HTTP addresses from the state protocol are accepted, and an address from a link is never saved.
- `?replay=1` plays the first replay file. `?theme=day` or `?theme=night` sets the theme.
- The client rules (LINK LOST after 1,500 ms, LINK ERROR on bad data, never a stale clear state) are in `shared/client.ts` with tests.
- The guest listens on 8080. QEMU forwards Mac port 8090 to the guest.
- Add the car pairing code in Setup to enable settings and include the code in the phone QR. The code stays in memory until the page reloads. A QR with only an address allows reading.

## Screenshots

```sh
npm run build
npm run preview:site          # terminal 1, port 4173
npm run preview:dash          # terminal 2, port 4174
PORT=8091 npm run mock        # terminal 3, the stand-in bridge
OUT=/some/folder/outside/the/repo npm run shots
```

This makes a picture of every page and every dash state at 1440 by 900 and 390 by 844, in Chromium and WebKit, with a reduced-motion run, and runs axe on each page.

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
