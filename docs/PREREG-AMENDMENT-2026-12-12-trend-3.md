# PREREG amendment, 2026-12-12 (siren trend, third)

Prototype, not for real-world use.

Committed before the counted QNX run starts. The first QNX run (`evidence/po-trend/qnx-run-1`) was still running; under the second amendment it does not count, whatever it shows. The first and second amendments stay as they are; this file changes the tools and corrects two sentences of the second.

## Why

Two more adversarial review rounds (Codex, round 2 on `9c5fb52..c66bc8e`, round 3 on `c66bc8e..6593ca5`) again found no path by which the trend changes a warning in a normal build. They found more ways the run checker could reject a healthy run or accept a bad one, and one fault on the product path:

- **Product.** `pullover` kept a reader's JSON generation after the reader closed, so a new reader that reused the slot could be refused a fresh view (round 2, L1).
- **Checker, false rejects.** A replay whose last block is `NO_SOUND` gets `pullctl` verdict code 3 even when every block was judged (round 3; recorded for `car-alarm-b.wav` in `evidence/prereg-2026-12-11-ml2/software/raw.log`). Under the second amendment ("its verdict with rc 0") every pass would have been invalid. A `pullctl` trend line is printed under the published state, which a timer can move on from the block's state after the last block.
- **Checker, false passes.** The checker did not compare the saved frame count with the reader's count, did not bind the scoring files to the recorded commit, gave mutant credit for any earlier `passing` word even when the difference came from a late block, and did not bind frames to the tested boot. The status JSON kept two timing fields in the raw logs.

## Corrections to the second amendment

- **Verdict codes.** A clip run's replay must reach its last block (a "replay final" line, no "replay timeout"), and its verdict code must be the one `pullctl` gives for the final state: 3 after `NO_SOUND`, 2 after `INCONCLUSIVE`, `HELD` or `RESTARTING`, 0 otherwise. The second amendment's "with rc 0" is replaced by this.
- **Mutant credit.** The second amendment said a leak difference counts if the leak listener logged `passing` "at or before" the first differing line. The mutant reads the word of the block before, so "at or before" was wrong. The rule is now stronger than "strictly before" too: the mutant listener (`listener_trendleak`, never shipped) logs each siren candidate it suppresses, and a leak difference counts only if one of those lines is at the differing block or up to 32 blocks before it (the state machine's window), and neither run's change at that block is to `NO_SOUND` or `HELD` (the states a late or missing block produces).

## Changes before the counted run

Product (code under test; the trend still never feeds `step()`):

- Each listener log line for a state change or a trend change carries a running line number, so the checker can prove no line is missing between clips.
- `pullover` clears a reader's JSON generation when the reader closes.
- `pullctl replay` prints each trend line with the published state beside the word.

Tools (`tests/target/trend.py`, `tests/target/trend_run.sh`):

- Each block's listener lines must be numbered one after another from the previous clip's last line, with sequence numbers that never go back, and a state line before a trend line in the same block.
- The side is read from the published state JSON after each replay (`pullctl status --json`), together with the boot id and the listener's process id, which must be the tested listener's. In the on pass the side and the boot id must be the same in every read and in every counted frame.
- The on pass leaves the stack running at its end, so the frame reader stops before the bridge does; the next pass stops the stack first.
- Frames count from the first frame that names the tested listener. Each must carry that listener's and that `pullover`'s process ids, the boot id from the status reads, consecutive frame numbers on one connection, and the number of saved frames must equal the reader's count.
- `ml/trend/score.py`, `ml/trend/truth.csv` and `tests/target/trend.py` must match both the hashes in the run header and the same files at the recorded commit.
- A trend word printed by `pullctl` is checked against the published state on its line: the block's word under `SIREN` or `CLEARING`, `unknown` otherwise. State events are checked against the reconstructed block state.
- Mutant lines in the on or off pass make the run invalid.
- Timing fields in the status JSON are replaced with `<redacted>` before the raw logs are saved.

Nothing else changes: the ground truth, the held-out clips, the controls, the primer, the estimator and its settings, the per-word pass rules and the replacement limit are those of the first two amendments. The counted run is the first valid run made under this amendment.

## Before this amendment

- The round-3 fix for verdict codes came from the review's citation of the older ml2 evidence. After making it, while checking the first run's raw logs for timing fields before publishing them, I saw two of its lines: its primer (`car-alarm-a.wav`) also ended in `NO_SOUND`, both of its finished passes returned guest code 0, and its on pass read 1,851 frames with 8 read errors. No rule, setting or clip was changed after that.
