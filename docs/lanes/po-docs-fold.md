# Lane PO-DOCS-FOLD: the merged lanes folded into the shared docs (Dec 11)

Prototype, not for real-world use. A docs and site-copy lane, host only. It ran nothing on QNX and measured nothing new: every fact it adds comes from a committed log named next to it.

Branch `lane/po-docs-fold`, from `main` at `14559ad` (after PRs #38, #39, #40, #42, #43, #44 and #45).

## What changed

| File | What |
|---|---|
| `docs/QNX-MAP.md` | Media disk, security policy (pushed at run time only) and tracelogger move from PLANNED to WIRED, each with its code commit and its green and red logs in `evidence/po-q2/`. The duck row gains the output-level check, the boot image row gains the stack that loads only from the boot image, and the SLM row gains the stereo repair. io-snd stays CUT. Totals: 20 WIRED, 0 PLANNED, 1 CUT |
| `web/site/src/content/qnx.json`, `web/site/how/index.html`, `web/site/src/content/arch.json` | The site's QNX pieces match the map, row for row, and `map.commit` and `priorityCommit` point at a commit that holds the new map and every log listed |
| `README.md` | QNX depth bullets, the detector's one held-out run on the host (in the words `evidence/ml/fresh-2026-12-11/README.md` allows), a Phones section, the media disk build step, Python 3.12 named, "Work in progress" gone |
| `JUDGES.md` | A QNX depth step, the held-out run, the phones, Python 3.12 |
| `docs/ARCHITECTURE.md` | The boot section said the stack loads its C++ runtime from the system disk and SLM leaves the stereo down; both stopped being true with PR #44 |
| `web/site/index.html`, `web/site/app/index.html`, `web/site/how/index.html` | "iPhone not yet tested with QNX" replaced: the iPhone app read the QNX stream in the iOS Simulator only. The locked-Pixel full-screen alert added. Each sentence links its record |
| `web/site/src/content/arch.json`, `web/site/src/pages/how.ts` | The iPhone box says Simulator only, a bridge-to-iPhone wire is drawn, and the SLM box no longer says the stereo stays down |
| `web/tests/text.test.ts` | The phone tests assert the new sentences and links, and that "iPhone not yet tested with QNX" is gone. Red `evidence/docs-fold/site-phone-words-red.log`, green `evidence/docs-fold/site-phone-words-green.log` |
| `.github/workflows/ci.yml` | The gate job's pytest step also runs `tests/host/test_contract_vectors.py` and `tests/host/test_mock_bridge.py` |

## Review

One Codex round (GPT, read-only, pinned base `14559ad`, diff to `318195d`): 6 medium, 3 low, each checked against the source and all fixed in `de5d2f5`. The policy is pushed after boot by the test only (now said on every surface); the filter slows or stops its adaptation rather than freezing; the 32 against 12 early false alarms are the fixed air stand-in; the no-root run left the AI check unconnected (`ai=OFFLINE`), now stated; the duck levels are medians of 260 blocks; the README's rerun example wrote over a committed log and now uses a new folder; the media row names all five commits its code came in; the iPhone wire says it was a separate test with no SIREN; the site has no App Store link (not "there is no listing"). The map link moved to `de5d2f5` in `4d59762`. These were wording fixes, so there was no second round.

One defect of this lane, caught before review: `e77ff20` moved `map.commit` without `arch.json` `priorityCommit`, and `arch.test.ts` failed until `8eec155`. The suite is now run in full before each site commit.

## Left out on purpose

- PO-Q1 (live sound, PR #41), the counted re-runs of the new detector, a boot-time security policy and io-snd are not described as done anywhere. The README says the new detector has not had counted QNX runs yet, and the map keeps the policy's limit and io-snd CUT.
- The two LIVE SIREN episodes that also raised the locked-Pixel alert (`evidence/android/pixel-release/README.md`) came from PO-Q1's unmerged work, so the docs name only the two REPLAY episodes.
- The film link in `JUDGES.md` was left open here. It was filled on 2026-12-13.

## For the next fold

- When PO-Q1 merges: the README's "has not had counted QNX runs in this repo yet" line, the how page's "recorded clips played inside QNX, not a live mic", and the map's io-snd row (if it lands) change with it.
- `tools/build_media_po.py` reads the songs from a fixed path, `~/dev/pull-over/ml/data/clean/own-music/`. The README says so. A judge without that folder gets no media disk, so a silent stereo.
- A map edit and a `qnx.json` edit go in one commit, and `map.commit` and `arch.json` `priorityCommit` must stay equal (`arch.test.ts`).
