# Lane PO-TREND: the siren trend

Prototype, not for real-world use.

## What is new

- Under the arrow, during a warning, the state can now carry one word for the siren: `closer`, `passing` or `steady`, or `unknown`. It comes from one microphone's siren-band level, matched by pitch, block to block. It is never a distance or a speed.
- The trend never raises, holds or clears a warning. It reads the warning state; nothing it computes goes back into `step()`.
- Each word is sent only if its own part of a pre-registered test on QNX passed. Until then the listener sends `unknown`, and with no word allowed it does not run the trend at all.
- The test plays real recordings of a siren passing a microphone that stays still (Freesound, CC0 and CC BY, listed in `ml/DATA-CARD.md` section 5). Two held-out pass-bys passed the ground-truth rule; the rest are dev or rejected. No synthetic Doppler is used as evidence.

## Where it is

| Part | File and function |
|---|---|
| Estimator (C++20, no allocation, dead band and dwell) | `src/core/trend.cpp` `TrendEstimator::update()`, `TrendEstimator::change_db()`, `reset()`; settings in `src/core/tuning.hpp` |
| Which words may be sent | `src/core/trend.hpp` `any_trend_shown()`, `src/core/trend.cpp` `publishable()`; the switches `tuning::kTrendShowCloser`, `kTrendShowPassing`, `kTrendShowSteady` |
| Listener | `src/listener/main.cpp`: runs the estimator after `step()`, publishes, then logs the trend; `PO_TREND=1` sends every word (test only), `PO_TREND=0` turns it off |
| State object | `src/common/proto.h` `TrendCode`, `shown_trend()`; `src/common/statejson.h` (field order unchanged, `trend` already in the contract) |
| `/dev/pullover` | `src/pullover/main.cpp` `io_read()` (one JSON text per reader), `io_close_ocb()` |
| `pullctl` | `src/pullctl/main.cpp` `cmd_replay()` prints trend lines with the published state |
| Host tool | `tools/po_trend.cpp` (replays a WAV through the same core) |
| Ground truth | `ml/trend/bearing_truth.py` `truth()` (stereo time difference, one gliding crossing) |
| Scorer | `ml/trend/score.py` `score()`, `_word()` (each word on its own) |
| Safety property, host | `ml/trend/property_host.py` (trend on and off give the same states) |
| QNX run and checker | `tests/target/trend.py`, `tests/target/trend_run.sh` |
| Dash | the dash already showed the word under the arrow (`web/shared/view.ts`); this lane added the `siren-passing` mock scenario and e2e cases |

## Pre-registration

- `docs/PREREG-AMENDMENT-2026-12-12-trend.md` (commit `9c5fb52`), before any held-out QNX run. It says: if a word fails, it stays `unknown` in the product and the fail is published.
- `-trend-2.md` (`e7776a5`) and `-trend-3.md` (`d68f59d`): tool fixes after review rounds, each committed before the run it governs. Rules, clips and settings never changed.

## Evidence

- Host red: `evidence/po-trend/host-trend-red.log`, `host-trend-red-2.log`. Host green: `host-trend-green.log`.
- Host safety property (117 clips, trend on and off identical): `evidence/po-trend/host-property.log`.
- Host cross-check of the held-out clips, not counted: `evidence/po-trend/host-heldout-crosscheck.log`.
- QNX run 1, not counted (first-version checker): `evidence/po-trend/qnx-run-1/` and its `NOT-COUNTED.md`.
- QNX counted run: `evidence/po-trend/qnx-run-2/` (`README.md`, `summary.txt`). Green: `raw-on.log`, `raw-off.log`. Red (planted mutant): `raw-leak.log`. Score again with `python3 -I tests/target/trend.py score evidence/po-trend/qnx-run-2`.

## Result

The counted run (`qnx-run-2`, QNX 8.0 in QEMU, commit `b051a6a`) was valid, and the trend failed its test. The product sends `unknown`.

- **closer: INCONCLUSIVE** (a fail). Only one held-out pass-by gave a scorable approach side; the rule needs two. On it, `closer` showed in 87 of 140 approach blocks. The other held-out pass-by (`pass-71712.wav`) had no SIREN block in its scored windows.
- **passing: INCONCLUSIVE** (a fail). One scorable recede side (`passing` in 20 of 30 blocks), and two controls read `passing` too often (`ctl-m01.wav` 19 of 41 SIREN blocks, `song40.wav` 23 of 83).
- **steady: FAIL.** It can pass only if the other two pass.
- **Safety held.** Trend on and off gave the same warning states and side in 21 of 21 clips. A planted mutant that lets the trend into the warning was seen in 8 of 21.
- On `pass-607782.wav` the QNX run gave the same counts as the host replay made before it (`host-heldout-crosscheck.log`, not counted).

## Reviews

Codex adversarial review, three rounds (the cap), each on a pinned range. No round found a path from the trend to a warning in a normal build.

- Round 1 (`96373b4..9c5fb52`): the held-out clips had already run inside the host safety check (disclosed in the second amendment); seven checker holes; empty denominators; empty side; the first block after a start; scoring files not bound; `pullover` could mix two JSON texts for one reader; the trend was logged before the block was published. All fixed.
- Round 2 (`9c5fb52..c66bc8e`): seven checker holes (missing log lines, frames from another listener, the side, the mutant run's identity and more) and one `pullover` fault (a closed reader's slot kept its old generation). All fixed.
- Round 3 (`c66bc8e..6593ca5`): a clip that ends in `NO_SOUND` gets verdict code 3 and would have made every run invalid; a truncated frame file could pass; scoring files were bound to the working tree, not the commit; mutant credit could come from a late block; a trend line could be checked against the wrong state; frames not bound to the boot; two timing fields in raw logs. All fixed in `ab32d72`.

## Not done, and why

- **Showing any trend word: NOT DONE, FORCED.** The pre-registered test did not pass, so `kTrendShowCloser`, `kTrendShowPassing` and `kTrendShowSteady` stay false. No threshold or rule was changed after a result.
- **More held-out pass-bys: NOT DONE, CHOSEN.** Only two held-out recordings passed the ground-truth rule, and one of them gave no scorable side. A fair retest needs new held-out recordings and a new amendment before that run; adding clips after seeing this result would not count.
- **iOS Simulator screenshot (optional): NOT DONE, CHOSEN.** The product sends `unknown`, so a screenshot of a trend word would show something the product does not send.
- **Host safety property on the final code: NOT RE-RUN, CHOSEN.** `host-property.log` is from `76cdec1`. The QNX run on the final code compared on and off on all 21 pinned clips, with the mutant as the red check.
