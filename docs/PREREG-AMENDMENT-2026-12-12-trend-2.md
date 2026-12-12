# PREREG amendment, 2026-12-12 (siren trend, second)

Prototype, not for real-world use.

Committed while the first QNX run under `docs/PREREG-AMENDMENT-2026-12-12-trend.md` (folder `evidence/po-trend/qnx-run-1`, started at commit `9c5fb52`) was still running, and before any of its results were read; `git log` shows the order. The first amendment's text stays as it is; this file corrects it where it was wrong.

## Why

An adversarial review (Codex, round 1, on `96373b4..9c5fb52`) found no path by which the trend changes a warning in a normal build. It found that the measurement tools could report a safety pass without proving it, and two faults on the product path:

- The tools derived the clip list from the on pass's own log, so a missing clip could drop out of the comparison; did not check that the leak pass ran the mutant; accepted a replay that failed after its header; filled blocks with no listener record by carrying the last state forward; counted the bridge's heartbeat lines as state frames; returned success when the frame check failed; let an empty denominator pass a percentage rule; accepted an empty side as equal; could lose the first block after a listener start; and scored with files that are not bound to the run's commit.
- **M5.** `/dev/pullover` shares one JSON text among readers: a reader that reads in pieces could get the start of one view and the end of another, for example `NO_SOUND` with a trend word.
- **M6.** The listener wrote its trend log line before it published the block's warning state.

## Decision on the first run (made before its result was read)

`evidence/po-trend/qnx-run-1` does not count, whatever it shows, because its tools could not prove its validity. It is kept and published as it ends, with its own summary. The counted run is the first valid run made under this amendment with the fixed tools (below).

## Corrections to the first amendment

- **The estimator had run on both held-out clips.** The host safety check (`ml/trend/property_host.py`, `evidence/po-trend/host-property.log`, commit `76cdec1`) ran `po_trend` with the trend on and off on every pinned clip, including `pass-607782.wav` and `pass-71712.wav`. It compared only the states and printed no trend word, but its log shows each clip's block count, state changes and siren raises: `pass-607782.wav` 367 blocks, 8 state changes, 1 raise; `pass-71712.wav` 407 blocks, 4 state changes, 0 raises. That said, before the first amendment was written, that `pass-71712.wav` might give no scored side on the host. The first amendment's sentence "The estimator has not been run on any held-out clip" was wrong.
- **The window.** The estimator keeps the candidate blocks whose block number lies within the last 64 blocks (not the last 64 candidate blocks). Outside SIREN and CLEARING it shows `unknown` and drops any word it was building, but it keeps those samples; the samples are dropped when the mic stream starts again (a new epoch).
- **The crossing rule.** A clip is rejected when another gliding crossing has at least 0.6 of the largest crossing's size (two vehicles or a reflection); a smaller second crossing is allowed. The direction label in `ml/trend/truth.csv` (left to right, right to left) may be mirrored, because the microphones' left and right in each recording are not known; it is not used in any score.

## Changes before the counted run

Product (code under test; the trend still never feeds `step()`):

- The listener writes its trend log line after it publishes the block (M6).
- `pullover` remembers which JSON text each reader started on; a reader that goes on reading after the text was rebuilt for another reader gets end of file, never a mix of two views (M5).

Tools (`tests/target/trend.py`, `tests/target/trend_run.sh`, `ml/trend/score.py`):

- The expected clips are the pinned list, in order: each pass must hold exactly those clips, once each; any missing, extra or repeated clip makes the run invalid.
- Each pass first plays a primer clip that is not scored, so every counted clip starts with a listener that has already judged a block.
- Each pass records the listener binary's SHA-256 and its start line; on and off must run the built `listener`, leak must run the built `listener_trendleak`, with the right trend and AI settings, or the run is invalid. The mutant copy is checked. A leak difference counts as a detection only if the leak listener logged `passing` in that clip at or before the first differing line.
- A clip run is valid only if the replay printed its header and its verdict with rc 0, the listener judged exactly the clip's blocks (the judged-block count rises by the clip's block count with no dropped block), every listener line is complete and in order with at most one change per block, every state change starts from the state already held, the last reconstructed state matches the replay's final state, every state and trend that `pullctl` printed during the clip matches the reconstruction at that block, and the side is `left` or `right`. The pass must reach its end marker and the guest must return 0.
- Frames: only `event: state` frames count; every frame must carry a known state, a known trend word and the configured side; a trend word may appear only under SIREN or CLEARING; the frame reader must stay connected for the whole on pass after its first frame; and at least one frame must show SIREN with a trend word other than `unknown`.
- A word whose wrong-side or control denominator is zero is INCONCLUSIVE (a fail), not a pass.
- The run header records the SHA-256 of every file the scoring reads (`ml/trend/score.py`, `ml/trend/truth.csv`, `tests/target/trend.py`) and of the pushed scripts; `score` refuses if any of them differs. The scripts and the policy file are pushed from the same `git archive` the binaries are built from.
- The exit code is 0 only if the run is valid and the safety and frame checks pass.

Nothing else changes: the ground truth, the held-out clips, the controls, the estimator and its settings, the per-word pass rules and the replacement limit (a whole new run in a new folder, at most twice, every attempt published, the first valid run counts) are those of the first amendment.

## Before this amendment

- After the first amendment was committed, the host replay of the two held-out clips was run as a cross-check (`evidence/po-trend/host-heldout-crosscheck.log`, not counted) and read: on `pass-607782.wav` the estimator read "closer" in 87 and "passing" in 53 of 140 approach blocks, and "passing" in 20 and "closer" in 10 of 30 recede blocks; `pass-71712.wav` had no SIREN block in its scored windows, so each word had one scorable side, which is INCONCLUSIVE under the rules. No rule, setting or clip was changed after it.
- The first QNX run (`qnx-run-1`) had started; its output was not read before this commit.
