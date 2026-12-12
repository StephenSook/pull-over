# Recount the Pull Over tests

Run `python3 -B -I tools/verify_evidence.py --all` at the repository root. Python 3.9 or later is enough.
With no arguments it checks the original 25 runs. MATCH means the records agree. The alarm test failed on every pass.

| Argument | Input under `evidence/` | What gets counted |
|---|---|---|
| `prereg` | `prereg/`, `target/prereg.log` | Each case in the original 25 runs |
| `software` | `prereg-2026-12-11*/software/` | Three builds, 20 runs each. Invalid cases stay out of hit denominators. |
| `live` | `prereg-2026-12-11*/live/` | Room and music runs by build |
| `alarms` | `prereg-2026-12-11-ml2/heldout/` | Valid clip runs and false alarms per pass |
| `mixed` | `prereg-2026-12-11-ml/mixed/` | Hits, song-only raises and known answers |
| `io-snd` | `io-snd-live/` | Three separate sets. Two invalid music attempts stay out of set 1. |
| `mac` | `live/`, `live/ffmpeg-capture/` | Microphone tests by input reader |
| `host` | `ml/fresh-2026-12-11/results.csv` | Hits and false alarms from the recorded detector outputs |
| `bench` | `target/`, `po-q2/`, `po-secboot/`, `replay-long/`, `ios/live-bridge/` | Process, block, test and simulator counts |

[The verifier](../../tools/verify_evidence.py#L239) checks the source hashes in `tools/evidence-sha256.json`.
[recount](../../tools/recount.py#L302) rescores recorded logs with the test harness scoring functions.
[live_run](../../tools/recount.py#L163) counts transitions into SIREN in each labelled window.
A warning already on when playback starts earns no hit.

Run `python3 tools/numbers.py --check` to compare the results with the three pages.
[check](../../tools/claims.py#L53) checks specific result phrases and table rows. Update these checks when rewording a result.
[devpost](../../tools/claims.py#L191) checks build and set references, image dimensions and listed file sizes.
The gallery index has no numeric hit table. The check does not read text inside images.

[project](../../tools/site_recounts.py#L13) makes the small browser file from scored run rows.
Use `python3 -B -I tools/site_recounts.py --check` to compare both checked-in files with a fresh copy.
[showLater](../../web/site/src/pages/evidence.ts#L533) checks the file hash.
[recountLater](../../web/site/src/evidence/later.ts#L9) checks row identities, counts and totals before showing results.
The full logs, earlier ffmpeg trials, host scores and bench checks stay on the command line.

## Checks and limits

- [Red](../../evidence/cx-po-verify/red.log) shows a changed README count, a changed byte and a missing pass with a refreshed hash. Temporary paths are omitted.
- [Green](../../evidence/cx-po-verify/green.log) shows the clean recount, document check and browser file check.
- CANNOT RECOMPUTE the three stereo medians from individual blocks. The [log](../../evidence/po-q2/po_q2_duck.log) gives segment medians only. The verifier checks those values against the README.
- The [original run limits](po-door.md) still apply. The verifier checks saved counters where individual events or starting snapshots were omitted.
- The host ran the focused Python tests and web unit tests. The sandbox refused loopback binds and Swift's nested sandbox. Both Playwright browsers exited during launch. Run the socket, Swift and visual checks outside that sandbox.
