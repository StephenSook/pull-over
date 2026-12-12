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
| `final-r3.txt` | The final build (`src/` at 5615531 and later) against main's build 8bf2913. |
| `alone-detail.txt` | The dev `alone` group in detail: when each build's first warning came, with the stereo writing a song the microphone does not hear and with the stereo off (`ml/alarms-ml2/eval/alone_detail.py`). |
| `loud-before-siren-red.log`, `-green.log` | `tests/host/test_gate.cpp` `loud_sound_before_siren()`: fails on the round-2 detector, passes on the final one. |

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

## The final build against main (final-r3.txt; final.txt is the round-2 build)

| Set | main 8bf2913 | this branch |
|---|---|---|
| Train alarms, B car (song mixed in), AI on | 4 warnings in 3 of 5 | 2 in 2 of 5 |
| Dev alarms, A and B car, AI on | 3 and 3 warnings | 0 and 0 |
| Dev tune mixes (600 positives): hits / early | 300 / 30 | 282 / 10 |
| Dev check mixes (500 positives): hits / early | 209 / 31 | 191 / 11 |
| Dev check songs alone (23): warnings | 2 | 1 |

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

## How to run it again

From the repo root, with the data in `ml/data/` (gitignored) and po_sim built for each commit
(`cmake --build <build dir> --target po_sim`):

    ml/.venv/bin/python -I ml/alarms-ml2/eval/make_items.py ml/data <items dir>
    python3 -I ml/alarms-ml2/eval/run_alarms.py <items dir> train base=<po_sim>,new=<po_sim> ai
    python3 -I ml/alarms-ml2/eval/run_dev.py <dev dir> <base po_sim> <new po_sim> tune ai

The alarm items made by the committed script were byte-identical to the ones used here (131
files), and the committed scripts printed `final.txt` exactly.
