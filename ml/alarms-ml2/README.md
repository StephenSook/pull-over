# Non-siren alarms (lane PO-ML2)

Recordings of alarms that are not emergency-vehicle sirens: car alarms, smoke alarms, alarm
clocks, reversing beepers, house and security alarms, fire alarm bells. They are negatives:
any SIREN raised on one is a false alarm. Audio is never committed; it lives in
`ml/data/raw/alarm-ml2/` (gitignored) and `fetch.py` rebuilds it.

## How they were chosen (before any detector ran on them)

1. Freesound searches with the licence filter "Creative Commons 0": car alarm, car alarm
   system, vehicle alarm, smoke alarm, smoke detector, alarm clock, reversing beeper, backup
   beeper, burglar alarm, house alarm, fire alarm bell, security alarm (2 result pages each).
2. From the result titles only, the ones that read as a real recording of one of these alarms
   (`selection.txt`). Left out by title: anything naming a siren, police, ambulance, fire
   truck or emergency; music, sci-fi and made-up sounds; slowed or stretched versions; the two
   car alarms already used in the counted runs (Freesound 733086 and 523685).
3. `fetch.py` read each sound's page and kept a clip only if its licence is CC0 1.0 and no tag
   names a siren (9 dropped on that rule, listed in `excluded.csv`).
4. The HQ preview was decoded to 16 kHz mono PCM16, first 60 s at most.

39 clips were kept: 15 car alarms, 24 other alarms (`manifest.csv`: Freesound id, title,
author, licence, page, SHA-256 of the downloaded preview and of the decoded WAV, length).

## Split (fixed by rule, before any detector ran on them)

Within each kind (car, other), clips are sorted by the SHA-256 of the text
`po-ml2 split <freesound id>` and dealt in turn to heldout, dev, train. Car: 5 / 5 / 5;
other: 8 / 8 / 8.

- **train**: used to choose parameters.
- **dev**: used to check a choice. Not used to choose.
- **heldout**: the fresh held-out negatives. Pinned by hash in
  `docs/PREREG-AMENDMENT-2026-12-11-ml2.md` and run once, in the counted runs only.

Credit: each clip's author is in `manifest.csv`. CC0 asks for no credit; we give it anyway.
