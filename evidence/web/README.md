# Web lane logs (site and dash)

Prototype, not for real-world use.

These are logs of the web tests on the Mac, not of a QNX run. Each red log is a planted failure: one file was changed on purpose, the test or script was run, and the file was put back. They show that the checks behind the site's claims can fail. Test durations and local paths are removed. Nothing here is a timing of QNX.

| Claim on the site | Red | Green |
|---|---|---|
| `/evidence/` shows the counted runs as they are in `evidence/prereg/runs.csv`, and its recount agrees with the harness totals | `counted-copy-red.log` (one cell of the shipped copy changed) | `unit-tests-green.log` |
| The copies are made from the pinned source, and no column ships unless someone decided it | `sync-source-hash-red.log`, `sync-unknown-column-red.log` | `sync-check-green.log` |
| Every box, wire and priority in the picture on `/how/` is in the code and in the `pidin` log | `picture-not-in-code-red.log` | `unit-tests-green.log` |
| The replay opens on a SIREN step, and each chapter lands on what it names | `replay-poster-red.log` | `unit-tests-green.log` |
| `/how/` has one row per row of `docs/QNX-MAP.md`, with the same status counts, and a WIRED row has a log | `map-rows-red.log` | `unit-tests-green.log` |
| `/app/` never shows an APK link without its SHA-256 | `app-download-red.log` | `unit-tests-green.log` |
| The frames beside the bench results on the home page sit under their own chapter, even if a chapter is missing from the file | `chapter-slot-red.log` | `unit-tests-green.log` |
| A link to the dash changes the open page only; what Setup saved stays saved | `dash-saved-replay-red.log` | `unit-tests-green.log` |
| The bench numbers typed into the home page and `/how/` are the ones in `evidence/prereg/` | `copy-counts-red.log` (as it happened, not planted) | `unit-tests-green.log` |

Also here:

- `lint-green.log`: ESLint and TypeScript strict.
- `axe-chromium.json`: the axe report from `npm run shots` in Chromium: every site page at 1440 and 390 px wide, with and without reduced motion, and the open menu (24 runs). An empty list is a page with no violation found. The script runs axe in Chromium only.
- `shots-chromium.log`, `shots-webkit.log`, `shots-dash.log`: the last line of each screenshot run. The script also fails if a page throws an error, if a section is still unseen in a capture of the whole page, or if the dash shows a pairing code during a replay.
- `lighthouse-scores.json`: Lighthouse category scores for each page, from a headless test browser against the local preview. Scores only. The one failed audit, `is-crawlable`, is on purpose: the site is closed to search engines until submission day.

The red and green logs were made at commit `c2f8cfb`, after the review fixes. The full screenshot runs, axe and Lighthouse were made earlier, at `f661bea` plus the web docs commit; the pages changed by the review fixes (home, `/evidence/`, `/how/`) were captured again in Chromium with no problem found. The screenshots themselves are not committed.
