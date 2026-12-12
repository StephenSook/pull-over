# How lane PO-ML2's detector change was chosen (host only, train and dev data)

Prototype, not for real-world use. Host only: `tools/po_sim.cpp` (the listener's gate,
classifier model and warning rule on WAV files). No QNX, no timing, no counted clip.

Every value below was chosen on these files before any counted run. No held-out clip
(`ml/alarms-ml2/manifest.csv`, split `heldout`) and no counted clip (`tests/target/prereg2_clips.sha256`,
car alarm B included) was run through any detector to choose them.

## The data

- **Alarm items** (`ml/alarms-ml2/eval/make_items.py`): the train and dev splits of the new CC0
  non-siren alarms (`ml/alarms-ml2/`, 13 train, 13 dev). Each clip three ways: A, the clip in the
  microphone with a song in the reference only (the stereo plays, the microphone does not hear
  it); B, the clip mixed under the song, the song in the reference; C, the clip with no stereo.
  Songs: `windows-down_take1` for train, `windows-down_take2` for dev. Counted per item: warnings.
- **Dev mixes** (`ml/sim_eval.py build dev`, the detection lane's dev set): sireNNet train sirens
  ("tune") and val sirens ("check") under our songs' train and val takes, plus songs alone.
  Counted: hits (first warning 0 to 8 blocks after the onset), near, early (before -8), and
  warnings on songs alone. `ml/alarms-ml2/eval/run_dev.py`, classifier hint on.

Rule used: train alarms and the dev "tune" mixes choose; dev alarms and the dev "check" mixes
only confirm.

## The files

| File | What it compares |
|---|---|
| `choice-bar-and-hint.txt` | The bar X (3, 6, 10 dB of song removed) and whether the AI hint also needs the song removed (variant a: yes; varB: no), each against main's build 8bf2913. Train alarms and dev tune. |
| `choice-not-heard-check.txt` | After review round 2: how the measure learns that the speaker went quiet. A level margin (0, 3, 6 dB), a fast-falling measure (`fd`, `fdm`), and a correlation check (0.1 to 0.7), each against the build before the check. The margin runs show only the last 3 rows of each alarm table. |
| `final.txt` | The round-2 build (this branch's `src/` at 30a2f1a) against main's build 8bf2913: train and dev alarms, dev tune and dev check. |
| `choice-drowned.txt` | Review round 3: the song-power check at 6, 10, 14 and 20 dB against the round-2 build, on synthetic sound, train alarms and dev tune; then the chosen 6 dB on dev alarms and dev check. |
| `final-r3.txt` | The round-3 build (`src/` at 5615531) against main's build 8bf2913. |
| `alone-detail.txt` | The dev `alone` group in detail: when each build's first warning came, with the stereo writing a song the microphone does not hear and with the stereo off (`ml/alarms-ml2/eval/alone_detail.py`). Round-3 build. `alone-detail-r5.txt` (94269d0) and `alone-detail-r6.txt` (the final build) repeat it. |
| `loud-before-siren-red.log`, `-green.log` | `tests/host/test_gate.cpp` `loud_sound_before_siren()`: fails on the round-2 detector, passes on the round-3 one. |
| `choice-missing.txt` | Review round 4: the missing-song check at 2, 3 and 4 standard deviations, each with the song level learned again after a reset, against the round-3 build: synthetic sweep, the reviewer's two cases, train alarms, dev tune. |
| `round4-red.log`, `-green.log` | `song_stops_under_a_louder_sound()` and `quieter_song_after_a_pause()`: fail on the detector at 1b82ae2, pass at cc61c20. |
| `final-r4.txt` | The round-4 build (cc61c20) against main's build 8bf2913. Full output of the same commands as `final-r3.txt`. |
| `choice-floor.txt` | The NLMS step floor (94269d0) against the round-4 build and main: synthetic sweep, the round-4 cases, train alarms, dev tune and dev check, AI on and off. |
| `floor-red.log`, `-green.log` | `song_starts_after_silence_unheard()`: fails at cc61c20, passes at 94269d0. |
| `snd-quiet-replay.txt` | Exploratory, not counted: lane PO-SND's three quiet-room microphone recordings replayed on the host through main, the round-4 build and the floor build, with and without the song in the reference. |
| `final-r5.txt` | The floor build (94269d0) against main's build 8bf2913. |
| `choice-round5.txt` | Review round 5: the build with the round-4 missing-song check taken out and the song level learned again at every restart (`r8`, the final detector) against the floor build, and a candidate that also divided the filter's step by 0.3 times the microphone's power (`cand`, not shipped). Train and dev alarms, dev tune and dev check. |
| `round5-gap.log`, `round5-noise.log` | `short_siren_after_loud_noise(true)` fails at 933fb6e and passes at 5152269; `short_siren_after_loud_noise(false)` fails at 5152269 and passes at 3b2be42. `round5-noise.log` also shows the round-4 case reopened on the final build, and the same case raising at the same block on main. |
| `round5-harness.log` | The harness fixes from review round 5: the new tests fail on the old scripts and pass on the new; the earlier software batches and the kept latency recordings rescore to their published results. |
| `final-r6.txt`, `alone-detail-r6.txt` | The final build (detector as of 3b2be42) against main's build 8bf2913: the same commands as `final-r5.txt` and `alone-detail.txt`. |
| `snd-quiet-replay-final.txt` | As `snd-quiet-replay.txt`, with main, the floor build and the final build. |
| `synthetic-final.txt` | The reviewers' synthetic cases (rounds 4 and 5), the 384-case sweep and this lane's five over-the-air trial recordings, on the final build. Two cases are still open (see "Review round 5"). |

## What was chosen, and why

- **X = 6 dB.** 3 dB left more car-alarm warnings on train (B car, AI on: 4 warnings in 3 of 5
  items, against 2 in 2 for 6 dB); 6 and 10 dB gave the same counts everywhere; 6 keeps the
  rule for quieter songs.
- **Variant a (the hint also needs the song removed).** Variant b found more dev hits (311
  against 282) but raised more train alarm warnings (AI on: A car 2 against 1, B car 3 against 2).
  The lane's task is false alarms, so a.
- **Correlation 0.1 for "the microphone hears the predicted song".** It closes the reviewer's
  case (the speaker goes quiet while the stereo writes, then a tone with breaks) at both tone
  levels tested, and costs 2 of 282 dev tune hits. 0.3, 0.5 and 0.7 cost 12, 19 and 29. A 3 dB
  level margin cost 3 but failed the case when the filter had already adapted its prediction
  down; a fast-falling measure cost 37.

## The final build against main (final-r6.txt)

`final-r6.txt` is the final build (detector as of 3b2be42: round 3's rules, the song level
learned again at every restart, the NLMS step floor) against main's build 8bf2913. Earlier
builds: `final.txt` (round 2), `final-r3.txt`, `final-r4.txt`, `final-r5.txt` (94269d0).

| Set | main 8bf2913 | round 3 | floor (94269d0) | final |
|---|---|---|---|---|
| Train alarms, B car (song mixed in), AI on | 4 warnings in 3 of 5 | 2 in 2 of 5 | 2 in 2 of 5 | 2 in 2 of 5 |
| Train alarms, A and B other, AI on | 4 and 4 warnings | 2 and 3 | 1 and 2 | 1 and 2 |
| Dev alarms, A and B car, AI on | 3 and 3 warnings | 0 and 0 | 0 and 0 | 0 and 0 |
| Dev tune mixes (600 positives): hits / early | 300 / 30 | 282 / 10 | 284 / 10 | 285 / 10 |
| Dev check mixes (500 positives): hits / early | 209 / 31 | 191 / 11 | 194 / 9 | 195 / 9 |
| Dev check songs alone (23): warnings | 2 | 1 | 1 | 1 |

`alone-detail-r6.txt` repeats `alone-detail.txt` on the final build: the same counts as
round 3 (unheard song: 32 of 90 and 23 of 75 hits within K, 14 and 29 with no warning).

Fewer early raises and fewer alarm warnings, for fewer hits: the rule now waits for the song to
be removed before it lowers the bar. These are host numbers on dev data; the counted numbers
come from the guest runs named in `docs/PREREG-AMENDMENT-2026-12-11-ml2.md`.

## Review round 3: a loud sound before a siren (choice-drowned.txt, final-r3.txt)

The third review found that the correlation check could start the measure over on the block
right after a loud sound that is not a siren (a horn, say), with the song still playing: the
filter adapts on the loud block and then predicts wrongly, so the microphone does not follow
its prediction. A siren right after that was then found 9 blocks after its onset, a miss. On
synthetic sound (`ml/alarms-ml2/eval/loud_before_siren.cpp`, 384 cases) the round-2 build
missed 5 and started the measure over before the raise in 82.

The fix: the gate tracks the song's power in the microphone on blocks that follow the
prediction, and a block far louder than that is no evidence that the song stopped (it still
counts in the average). Levels 6, 10, 14 and 20 dB were tried; all pass the speaker-quiet
test and miss none of the 384. 6 dB got the most dev tune hits back (280 to 282, the level
before the correlation check) with train alarms the same, so 6 dB. Dev alarms and dev check
only confirmed it (check hits 190 to 191, no new warnings).

`final-r3.txt` is this final build against main 8bf2913: the same as `final.txt` except dev
tune hits 282 (not 280) and dev check hits 191 (not 190).

Not changed, and stated plainly: the `alone` dev group (a siren in the microphone while the
stereo writes a song the microphone does not hear) drops from 61 to 32 hits of 90 on tune
(47 to 23 of 75 on check). With no song heard, the window and the hint no longer apply, so
such a siren is judged as with no stereo at all (6 siren blocks in a row), as main's build
already judged a siren with the stereo off. The counted case `c1` is this situation.
`alone-detail.txt` splits it: with the unheard song, this build has no warning at all on 14
of 90 (tune) and 29 of 75 (check) where main had 3 and 6. With the stereo off, both builds
give the same on these clips (no warning on 12 of 90 and 26 of 75). So this build with an
unheard song is close to both builds with the stereo off (a little worse: 32 against 36 hits
on tune, 14 against 12 with none); main did better here only because its window counted the
residual with nothing removed, the same path that raised the car-alarm warnings.

The reviewer's other product finding stays open, on both builds: with the speaker quiet and a
tone at one of the song's own pitches between siren-like blocks, the measure is not reset, and
the window raises. Main's build raises at the same block (it has no measure at all).

A note on `final-r3.txt`: it lacks some group lines that `run_dev.py` prints (for example
`air_siren_song` and the `air_song` negative in the check section), because they were cut when
the file was made. Its totals are right. `final-r4.txt` and the files after it are full output.

## Review round 4: a song that stops under a louder sound (choice-missing.txt, final-r4.txt)

The fourth review found two product defects in the round-3 build, both reproduced here before
any fix:

- The song stops while a louder sound (not a siren) plays, then a steady tone: the round-3
  check kept the measure because the block was far louder than the song, so the window counted
  the tone as a cabin siren and raised (block 46 in the reviewer's case). Main raised at the same
  block.
- The song level the check compares against was kept across a pause, so a quieter song after
  it was judged against the loud one, and a siren after a loud sound raised one block later
  than it should (49 against 48).

The fix (cc61c20): a louder block is still evidence that the song stopped when the
microphone's share of the predicted song falls 3 standard deviations short of the whole
prediction while the prediction is no louder than the song last shown; then the measure starts
over. The song level starts over with the measure. 2, 3 and 4 standard deviations gave the same
results everywhere tested (no miss in the 384-case sweep, both reviewer cases fixed, train
alarms unchanged, dev tune 282 to 281 for each), so 3, the middle one. Against main
(`final-r4.txt`): dev tune hits 281 of 600, dev check 190 of 500; train and dev alarms as in
round 3.

Review round 5 took the missing-song check out again (3b2be42) because it hid sirens after
loud noise; the song level starting over with the measure stays. See "Review round 5".

## The NLMS step floor (choice-floor.txt, snd-quiet-replay.txt)

Lane PO-SND's live room runs through io-snd raised SIREN 29 times in 3 quiet runs while the
stereo wrote its song into the reference ring and nothing played. Replaying their three room
recordings on the host with the song in the reference showed the residual 47.7 dB louder than
the microphone at the median block, on main and on the round-4 build alike: the filter was
putting the song back into what the detector judges. The cause is in the filter's step: it is
divided by the reference energy in its taps plus a floor of 1e-8. When a song starts after
silence (or after any restart of the history), the first samples are tiny, the division is
tiny, and the taps move by tens in one sample. A song the microphone does not hear then shows
up 20 to 70 dB louder than the microphone for many blocks, often siren-like.

The fix (94269d0): the floor is the taps times 1e-6, the per-sample power of a reference at
-60 dBFS, the level below which the gate already treats a song as not playing
(`kSongPlayingDbfs`). One value, taken from that constant, not tuned. Results against the
round-4 build:

| Set | round 4 (cc61c20) | floor (94269d0) |
|---|---|---|
| Synthetic sweep, misses of 384 | 0 | 0 |
| Train alarms, AI on, A / B other | 2 / 3 warnings | 1 / 2 |
| Train alarms, AI off, A / B other | 2 / 2 warnings | 1 / 1 |
| Dev tune (600 positives), hits / early, AI on | 281 / 10 | 284 / 10 |
| Dev check (500 positives), hits / early, AI on | 190 / 11 | 194 / 9 |
| Dev negatives, warnings (tune / check) | 0 / 1 | 0 / 1 |
| PO-SND quiet rooms, song in the reference, residual over the microphone (median) | 47.7 dB | 0.1 dB |
| PO-SND quiet rooms, song in the reference, raises (3 recordings) | 5 | 4 |

The last two rows are exploratory and not counted. They do not settle PO-SND's 29 guest
raises: without any reference the same three recordings raise once on every build, so 3 of the
host raises with the song in the reference remain unexplained, and the host replay cannot
reproduce the guest's ring timing. The floor change did not change any of this lane's own
trial replays (`tools/po_tapsim` on trials t1 to t5: the same warnings on both builds).

## Review round 5 (choice-round5.txt, synthetic-final.txt)

The fifth review (Codex, on 1b82ae2..94269d0) found three product defects, each reproduced
here before any change, and five harness defects.

- **The round-4 missing-song check hid a siren.** Two louder noise blocks under a song that
  kept playing: the filter adapts on them and then predicts wrongly, the check read that as
  the song gone, the measure started over, and a 10-block siren right after was never raised
  (a longer one came 11 blocks late). The check is taken out (3b2be42): a block much louder
  than the song last shown is again no evidence either way, as in round 3. It changed nothing
  on the train or dev sets (`choice-round5.txt`, `r8` against `floor`: alarms the same, dev
  tune 284 to 285, dev check 194 to 195). The cost: the round-4 case (the song stops in the
  microphone, then louder noise and a tone) raises again, at block 46, the same block as main
  8bf2913. A missed siren is worse than that false alarm. Open.
- **The song level was kept over five of the measure's restarts** (a reference gap, a missing
  block, LOST, a new delay, a hole in the ring). A louder song, a gap and a quieter song: the
  quieter song looked stopped and a short siren was never raised. Every restart now clears
  the level too (5152269).
- **The step floor does not cover a quiet reference that later gets loud.** A reference of
  -51 to -81 dBFS (the song quiet, not off) for 10 blocks, then loud, with only room noise
  (-35 dBFS) in the microphone. The floor stops the jump on the first samples, but the taps
  still grow over the quiet blocks: at the first loud block the residual is 10 to 41 dB over
  the microphone, and six blocks in a row look like a siren. The final build raises at block
  17 on all five of the reviewer's seeds; main 8bf2913 and the round-3 build 1b82ae2 raise on
  three of five (`synthetic-final.txt`). Open. One candidate was tried: the step also divided
  by 0.3 times the microphone's own power (near-end regularization). It fixed the five seeds
  and passed every host test, but on dev it found fewer sirens and raised more (tune hits 285
  to 280, early 10 to 12, one song-alone warning where there was none; check air_song hits 4
  to 1), so it was not shipped. A factor of 0.1 failed the fusion test. The floor stays: on
  the train and dev sets and on lane PO-SND's room recordings it raised fewer false alarms and
  found more sirens than the build without it (`choice-floor.txt`).

The harness fixes (16d1165, 0c8a4b9, 2642890) are in `round5-harness.log`.

## How to run it again

From the repo root, with the data in `ml/data/` (gitignored) and po_sim built for each commit
(`cmake --build <build dir> --target po_sim`):

    ml/.venv/bin/python -I ml/alarms-ml2/eval/make_items.py ml/data <items dir>
    python3 -I ml/alarms-ml2/eval/run_alarms.py <items dir> train base=<po_sim>,new=<po_sim> ai
    python3 -I ml/alarms-ml2/eval/run_dev.py <dev dir> <base po_sim> <new po_sim> tune ai

The alarm items made by the committed script were byte-identical to the ones used here (131
files), and the committed scripts printed `final.txt` exactly.
