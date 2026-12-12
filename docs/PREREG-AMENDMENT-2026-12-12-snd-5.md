# PREREG amendment, 2026-12-12 (io-snd, fifth)

Prototype, not for real-world use.

Committed after every run of the second counted set and before any run of the third set; `git log` shows the order. The earlier texts, and the first and second sets' logs and tables, stay as they are.

## Why

A third review of the io-snd work (Codex, round 3, on commit `1ff8158`, the code the second set ran) found faults on the live path:

- **H1.** The repeat check missed a loop that skips samples. Reads of 64 samples that each skip one sample were never found stale after fresh audio, and reads of 16 samples that each skip one were judged fresh again after a stale stretch, so samples of QEMU's looped buffer could reach the listener.
- **M1.** Samples held by the repeat check were stamped with the time they were released, not the time they arrived, so after a capture stall old samples could pass mic's 256 ms age limit as new.
- **M2.** mic's network thread marked the sound source open outside `g_net.mu` and then wrote the label it had read earlier, with no check that its request was still the newest. The dispatch thread could see the device open with the old label, and a stale request could write shared state.

The mic binary changes, so the live set is run again on a boot image built from the fixed code. The first and second sets are kept and published as they are, as history. The three sets are reported side by side and never pooled.

## Changes to the code under test

- **A capture overrun is a gap** (`src/common/repeat.h`, `src/mic/main.cpp`, commit `6a4d45e`). When the stream reports an overrun, mic drops the samples the repeat check holds and the check starts again after the gap (its rolling window and its count of fresh samples restart), so samples on either side of the gap are never joined into one window. Samples with no full window yet after a gap do not count toward "fresh again". A loop that skips samples without an overrun is still not detected: that is a stated limit (host test cases 11 and 12), and a capture through the guest's path with the Mac side killed showed no skip (below).
- **Held samples keep their arrival time** (same commit). Each sample carries the time it arrived through the hold; the 256 ms age limit is applied to that time.
- **The open state and the label are published together** (`src/mic/snd_shared.h`, `src/mic/main.cpp`, commit `4c904f5`). Whether the sound source is open now lives in `g_net` under `g_net.mu`, set in the same locked step as the label read under the lock, and only if the request is still the newest; a stale request publishes nothing.
- The stale table's duplicate counter saturates, and the comment no longer says the table remembers every repeated window (it stops taking new ones at 6,144 keys) (commit `6a4d45e`). Comment changes only in commit `a0361db`.

The default path (the Rust gate) is not changed.

## Changes to the test tools

- `po_snd capture` takes `mixed` (reads of 256, 17, 64, 1, 200, 16, 100 and 255 frames in turn) and prints how many reads returned audio and in how many sizes (commits `a2b9e13`, `4ce1a14`).
- `tests/target/snd_loss.py replay-capture`: the guest captures QEMU's replay of a generated noise clip with the Mac side killed and the capture is checked for a skip (commits `a2b9e13`, `4ce1a14`).

`tests/target/live_snd.py` is not changed since commit `1a5d1a4`: the same override, validity checks and outcomes as the fourth amendment.

## The third set

The same kinds, order, windows, siren clip, song, counts, pass rules and replacement limit as the first amendment, under new names: `set3-siren-1` to `set3-siren-5`, `set3-quiet-1` to `set3-quiet-3`, `set3-music-1` to `set3-music-3`, with replacements `set3-<kind>-r1` and `set3-<kind>-r2`. Every run uses the override of the fourth amendment: `--allow-audio-pid 694 --allow-audio-app "Google Chrome" --allow-reason "Chrome tab muted by the operator, Stephen, 2026-12-11"`. The boot image is built from a clean `git archive` of commit `4ce1a14`, SHA-256 `5f7021ea3fbdb5bdaf41dd23d8e877b9d007e76cfa34160fa6c65ec2199f809a`; its build record is `evidence/io-snd/round4-build.md`, and each log records the image it booted. A run on any other image is not a run of this set. The Mac audio lock is taken the normal way for each run and held at most 20 minutes; another lane's guest is never touched. Counts only, no timings (QNX licence 4.6(i)).

## Before this amendment

Written here so nothing is hidden. Before this file was committed, none of it counted:

- Host tests: `tests/host/test_repeat.cpp` and `tests/host/test_snd_shared.cpp`, red against commit `1ff8158` and green now (`evidence/io-snd/host-r4.log`).
- Replay captures on guest `po-snd`: `evidence/io-snd/loss-replay-capture-r4.log` (image `c1413e8e...`, commit `a2b9e13`) failed its bit-exact checks: the guest's path changes a few samples per cycle by 1, and the capture before the loss is a filtered copy of the clip, not the clip. The check was changed to look for a skip instead, and `evidence/io-snd/loss-replay-capture-r4b.log` (image `5f7021ea...`, commit `4ce1a14`) passed: no overrun, reads in 8 sizes, the 480-sample period held in all 475 blocks to the end.
- Planted guest tests (`tests/target/snd_loss.py`, `tests/target/snd_check.py`) on the third set's image and its no-sound twin, logs in `evidence/io-snd/` ending `-r4green`, `-r4green-2`, `-r4green-hw07`, `-r4green-nosound` or `-r4`, listed with their results in `docs/lanes/po-snd.md`: all pass, except the first handoff run (one read error right after the handover, then a second open), whose rerun on a fresh boot passed. None used the speaker or the microphone.

No run kind, count, window or pass rule was chosen because of any of these outcomes.
