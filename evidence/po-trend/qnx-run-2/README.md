# qnx-run-2: the counted run of the siren trend

Prototype, not for real-world use.

The first valid run under `docs/PREREG-AMENDMENT-2026-12-12-trend.md`, `-trend-2.md` and `-trend-3.md`, so it is the counted run. QNX 8.0 in QEMU under TCG (guest po-b, 2 vCPU, 2 GB), recorded audio (REPLAY), commit `b051a6a`. Counts and states only.

## Result

- **closer: INCONCLUSIVE.** One scorable approach side, not the two the rule needs. On `pass-607782.wav` the word was `closer` in 87 of 140 approach blocks. `pass-71712.wav` had no SIREN block in its scored windows.
- **passing: INCONCLUSIVE.** One scorable recede side (`pass-607782.wav`, `passing` in 20 of 30 recede blocks). Two controls also read `passing` in more than a quarter of their SIREN blocks (`ctl-m01.wav` 19 of 41, `song40.wav` 23 of 83).
- **steady: FAIL.** The rule allows `steady` only if `closer` and `passing` both pass.
- Under the pre-registered rule, an INCONCLUSIVE word counts as a fail. **All three words stay off, and the product sends `unknown`.**

## Safety

- Trend on against trend off, same 21 clips in the same order: the warning states and the side were identical in 21 of 21.
- Red check: a planted mutant listener (`listener_trendleak`, never shipped) stops counting a siren block while the trend reads `passing`. Its warning states differed from the off pass after a logged suppression in 8 of 21 clips, so the comparison can see a trend that leaks into the warning.

## Files

| File | What it is |
|---|---|
| `header.txt` | commit, binary and script hashes, clip hashes, guest and boot image |
| `raw-on.log` | green: the trend on (every word sent, test setting), with the listener's numbered lines |
| `raw-off.log` | green: the trend off |
| `raw-leak.log` | red: the planted mutant, with each suppressed candidate logged |
| `frames.jsonl` | the bridge's state frames during the on pass, read on the Mac (951 frames, one connection, all from the tested listener) |
| `clips.csv` | per clip: on equals off, mutant difference, state changes, raises, side |
| `summary.txt` | the scored summary |

Score again with `python3 -I tests/target/trend.py score evidence/po-trend/qnx-run-2`. It checks that the scoring files match this run's commit and that the clips match their pins, then prints the same summary.

The first run (`../qnx-run-1/`) is published and not counted; see its `NOT-COUNTED.md`.
