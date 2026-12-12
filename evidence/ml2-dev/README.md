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
| `final.txt` | The final build (this branch's `src/` at 30a2f1a and later) against main's build 8bf2913: train and dev alarms, dev tune and dev check. |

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

## The final build against main (final.txt)

| Set | main 8bf2913 | this branch |
|---|---|---|
| Train alarms, B car (song mixed in), AI on | 4 warnings in 3 of 5 | 2 in 2 of 5 |
| Dev alarms, A and B car, AI on | 3 and 3 warnings | 0 and 0 |
| Dev tune mixes (600 positives): hits / early | 300 / 30 | 280 / 10 |
| Dev check mixes (500 positives): hits / early | 209 / 31 | 190 / 11 |
| Dev check songs alone (23): warnings | 2 | 1 |

Fewer early raises and fewer alarm warnings, for fewer hits: the rule now waits for the song to
be removed before it lowers the bar. These are host numbers on dev data; the counted numbers
come from the guest runs named in `docs/PREREG-AMENDMENT-2026-12-11-ml2.md`.

## How to run it again

From the repo root, with the data in `ml/data/` (gitignored) and po_sim built for each commit
(`cmake --build <build dir> --target po_sim`):

    ml/.venv/bin/python -I ml/alarms-ml2/eval/make_items.py ml/data <items dir>
    python3 -I ml/alarms-ml2/eval/run_alarms.py <items dir> train base=<po_sim>,new=<po_sim> ai
    python3 -I ml/alarms-ml2/eval/run_dev.py <dev dir> <base po_sim> <new po_sim> tune ai

The alarm items made by the committed script were byte-identical to the ones used here (131
files), and the committed scripts printed `final.txt` exactly.
