# PREREG amendment, 2026-12-12 (siren trend)

Prototype, not for real-world use.

Committed before any run of the trend estimator on the held-out pass-by recordings, and before any counted run on QNX; `git log` shows the order. Earlier PREREG texts and their evidence stay as they are.

## What is tested

While the warning is up, the dash can add one word under the arrow: "Getting closer", "Passing" or "Steady". The word comes from `core::TrendEstimator` (`src/core/trend.cpp`). This amendment fixes, before the test, how each word is judged and when it may be shown.

**The trend never changes a warning decision.** It reads the features and the state that `step()` has already chosen, after `step()` returns. Nothing `step()` reads comes from it. The SIREN raise, hold and clear stay exactly as they were. The safety test below checks this on QNX.

**If this fails, trend stays `unknown` in the product and the fail is published.** Each word is decided on its own: a word that fails is never shown (it is sent as `unknown`, and the dash shows nothing for it). The result, pass or fail, goes in `docs/lanes/po-trend.md` and in the evidence folder.

## Ground truth (it never reads loudness)

Where the vehicle passes is taken from the stereo recording, not from the level the estimator reads: `ml/trend/bearing_truth.py`, committed in `9693cb3`.

- The time difference between the two channels is found with GCC-PHAT in each window. Its sign says which side the sound comes from.
- A recording is accepted only if that sign makes one clean move from one side to the other (the glide rule), with enough confident windows on both sides. The crossing is the interval `[t_lo, t_hi]` where it moves. Mono recordings, recordings with no clean move, and recordings with two moves are rejected.
- Before the crossing the vehicle comes closer; after it, the vehicle goes away. Only the 10 s either side of the crossing count, with a 1 s guard next to it (the crossing is an estimate; further away the recording does not say where the vehicle went).

The rule was built on the dev recordings only and was not changed after the held-out acceptances were seen. Three ways of finding the crossing from the siren's pitch (Doppler) failed first; they are described in `ml/trend/README.md` and not used.

## Recordings

All recordings and their licences: `ml/trend/selection.csv` and `ml/DATA-CARD.md` section 5. Clips and the crossing per clip: `ml/trend/truth.csv` (built by `ml/trend/build_clips.py`); SHA-256 pins: `tests/target/trend_clips.sha256`.

- **Held-out pass-bys (counted):** `pass-607782.wav` (BennettFilmTeacher, crossing 13.698 s to 14.148 s, right to left) and `pass-71712.wav` (Mr_Lausch, 5.848 s to 5.998 s, left to right). Two recordings from two recordists: 2 of 23 held-out recordings were accepted by the ground-truth rule.
- **Controls (counted):** 6 stationary sirens (`ctl-s01` to `ctl-s05`, `ctl-s12`), the stationary `siren-long.wav`, and 3 music clips (`ctl-m01`, `ctl-m16`, `song40.wav`). Nothing in them moves past the microphone, so "closer" or "passing" in them is a wrong word.
- **Dev pass-bys (reported, not counted):** the 5 accepted dev clips (`pass-616590`, `pass-717558`, `pass-159742`, `pass-350949`, `pass-350950`). Their recordists were used to choose the settings.

## Estimator inputs and settings

Per block of 1024 samples at 16 kHz, from the listener's own features: the siren band level (`band_dbfs`) and the peak pitch (`peak_hz`) of blocks marked as siren candidates. Levels are compared only between blocks at the same pitch (within 3%) and at least 4 blocks apart, in a window of the last 64 candidate blocks; the change is a least-squares slope of those level differences, scaled to the window. Settings (`src/core/tuning.hpp`): window 64 blocks, at least 16 samples and 24 pairs, closer at a change of +3.0 dB or more, passing at -3.0 dB or less, steady inside 1.5 dB, a new word must hold 8 blocks, and outside SIREN and CLEARING the trend is `unknown` and starts again.

## Scoring (`ml/trend/score.py`, `tests/host/test_trend_score.py`)

Block `k` of a clip spans `[k × 0.064 s, (k + 1) × 0.064 s)`. Only blocks whose state is SIREN are scored. Approach blocks lie inside `[t_lo - 10 s, t_lo - 1 s]`; recede blocks inside `[t_hi + 1 s, t_hi + 10 s]`. A side of a clip is scorable with at least 8 such blocks.

- **closer passes** when there are at least 2 scorable approach sides and every one reads "closer" in more than half its blocks, AND recede blocks reading "closer" are at most 15% of all scored recede blocks, AND control SIREN blocks reading "closer" are at most 10% of all control SIREN blocks, and at most 25% in any control with at least 8 SIREN blocks.
- **passing passes** the same way, with recede sides, approach blocks reading "passing", and controls reading "passing".
- **steady passes** only if closer and passing both pass, and control SIREN blocks reading "steady" are at least half of all control SIREN blocks.
- Fewer than 2 scorable sides is INCONCLUSIVE for that word, which counts as a fail.

## The counted run (QNX)

`python3 -I tests/target/trend.py run <new folder> --sock <guest>` on our own guest `po-b` (QNX 8.0 in QEMU, recorded audio by `pullctl replay`). It builds the QNX binaries from `git archive` of the commit it runs at, refuses if that commit's code or this file has uncommitted changes, and checks every clip against its pin. It plays the same clips in the same order three times (`tests/target/trend_run.sh`): **on** (`PO_TREND=1`, every word published), **off** (`PO_TREND=0`), and **leak** (`listener_trendleak`, a planted mutant in which a "passing" word stops a block counting as a siren candidate). Every pass runs with the classifier hint ignored (`PO_AI=0`) and no stereo reference, so the listener's input is the clip alone; the product's default has the hint on, which can change the state on some blocks.

- **Counted words:** the on pass, read from the listener's own log lines (the state and trend changes at each block), scored as above on the held-out pass-bys and the controls.
- **Safety (must pass for any word to ship):** on every clip (the 17 trend clips plus the 4 other pinned clips of the 2026-12-11 set), the listener's state-change lines (from, to, score, pattern, reference, hint, source, at the same block of the clip) and the pull-over side are byte-identical with the trend on and off. The leak pass must differ from off on at least one clip, or the comparison proved nothing. If the safety test fails, nothing ships.
- **Frames:** the bridge's state frames are read during the on pass; no frame may show a trend word outside SIREN and CLEARING.
- **Validity:** a clip run with no replay header, a replay that reached no listener, or a state change the log cannot account for is invalid. A pass with any invalid clip run, or a run the guest could not finish, is replaced by a whole new run in a new folder, at most twice, and every attempt is published. The first valid run counts; no result is chosen among valid runs.
- Host replay of the same clips (`ml/trend/host_eval.py`) is a cross-check only and never counts.

Counts only, no timings (QNX licence 4.6(i)).

## After the run

For each word that passes, its switch in `src/core/tuning.hpp` (`kTrendShowCloser`, `kTrendShowPassing`, `kTrendShowSteady`) is turned on in a separate commit that cites the run. A word that fails stays off. No setting, threshold, window or clip is changed after the held-out recordings are seen; a new attempt would need a new amendment and new held-out recordings.

## Before this amendment

Written here so nothing is hidden:

- The estimator was designed and its settings chosen on the dev pass-bys and on the controls (`ml/trend/host_eval.py` on Apple clang). The controls were therefore seen during tuning.
- On dev, with these settings, the estimator read "closer" in 55 of 202 approach blocks and "passing" in 80 of them, and "passing" in 163 of 213 recede blocks and "closer" in 33; on the controls, "closer" in 149 of 2,069 SIREN blocks and "passing" in 101. No setting tried on dev was clearly better. The plain level slope tried first failed the controls and was replaced by the pitch-matched slope.
- Spectrograms and level plots of dev clips were looked at. They show approach levels that are often flat or uneven before the crossing.
- The held-out recordings' ground-truth acceptances (which clips passed the glide rule, and their crossings) were seen, because the clips are cut from them. The estimator has not been run on any held-out clip. A second search for recordings (round 2, 10 more) added none to the accepted set.
- A left-right level difference (ILD) was looked at on dev only as another ground truth and showed no usable crossing; it is not used.
- A smoke run on guest `po-b` checked the QNX scripts (`tests/target/trend_run.sh` in on and leak modes) on one dev pass-by (`pass-616590.wav`) and one car alarm (`car-alarm-a.wav`). Nothing from it counts and no setting changed after it.
- Host safety check (not counted): with the trend on and off, every one of 117 pinned clips gave the same state sequence (`evidence/po-trend/host-property.log`).
