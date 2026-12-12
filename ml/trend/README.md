# Pass-by recordings for the siren trend (lane PO-TREND)

Prototype, not for real-world use.

The trend (`closer`, `passing`, `steady`, `unknown`) says whether the siren is getting louder
or quieter while a warning is up. One microphone cannot measure distance, so the trend never
claims one. These are the real recordings it is tested on, and the ground truth for them.

## Recordings

`selection.csv`: 39 Freesound recordings of an emergency vehicle passing a microphone that
stays still, from 27 recordists, kept only when the sound's page shows CC0 1.0, CC BY 3.0 or
CC BY 4.0 (read on 2026-12-12; `fetch.py` reads each page again).

- Round 1 (29 recordings, 20 recordists): Freesound's own search ("siren passing", "ambulance
  passing", "police car passing siren", "fire truck passing siren", "siren doppler", "siren
  pass by", "emergency vehicle passing", "ambulance drive by", pages 1 and 2).
- Round 2 (10 recordings, 8 new recordists), added because round 1 gave too few held-out
  ground truths: 15 more searches ("fire engine drive by", "ambulance siren passing street",
  "police siren drive by stereo" and similar), the same licence rule, and the same exclusions.
  The new recordings were given to the split by recordist (TRP is dev; the rest held-out).

Not kept: noncommercial licences (7 sounds), and 7 sounds whose own description says they were
synthesised or processed to imitate a Doppler shift (Freesound 882918, 883023, 216542, 31920,
675699, 757238, 487122). None of the 39 was used in any earlier counted set of this repo. Credits
are in `ml/DATA-CARD.md`, section 5.

Audio is never committed. `fetch.py` downloads each HQ preview into its own folder under
`ml/data/raw/trend/<id>/` (gitignored), checks it is an mp3 with the pinned SHA-256, and decodes
it to 16 kHz keeping both channels.

## Split (fixed before any trend code existed)

`dev`: every recording of the five recordists whose spectrograms and loudness were looked at
while the ground-truth method was being worked out (TRP, conleec, theblockofsound235,
Halbwachs, YleArkisto): 16 recordings. Only these are used to choose the trend's settings.
`held-out`: the other 23 recordings, from 22 recordists. The trend is never run on them before
the PREREG amendment that counts them is committed.

## Ground truth: when the vehicle passes (`bearing_truth.py`)

From the time difference between the two channels only (GCC-PHAT, 450 to 3000 Hz), never from
loudness: a moving vehicle glides from one side of the microphone pair to the other. The method
is in the script's docstring. A mono recording has no second channel and is not used.

Tried first and dropped, on dev recordings only: three automatic Doppler methods (percentiles
of the pitch before and after, a moving average of the pitch over one siren cycle, and a
cross-correlation of log-frequency profiles). In these recordings the siren's own sweep (a
factor of 2 to 3 in pitch) and changes of siren mode near the pass swamp the Doppler step (a
few percent): every method gave drops above 1.3, which no road vehicle can produce.

The time difference is zero when the vehicle is on the microphone pair's front axis. That is
the closest point only if the pair faced the road square on, which the recordings do not
state. So the interval is an estimate, and the scoring keeps a guard band around it.

## What the ground truth gave (`truth.csv`)

7 of 39 recordings have an accepted crossing: 5 dev (616590, 717558, 159742, 350949, 350950)
and only 2 held-out (607782, 71712). The others: 9 are mono, 3 have two crossings of similar
size (two vehicles, or a reflection), and 20 have no gliding crossing (3 of these have nearly
identical channels; in the rest the time difference does not glide from one side to the other:
the microphones may be a coincident pair, or the vehicle never passed in front of them). The
rule was not changed after the held-out acceptances were seen.

`build_clips.py` cuts each accepted recording to a replay clip (`ml/data/trend/clips/`,
gitignored, pinned in `tests/target/trend_clips.sha256`) with the crossing moved to clip time,
and builds the controls: stationary sirens from `ml/fresh` and the 2026-12-11 counted set,
and music only.

## Tools

- `score.py`: the pre-registered scorer (`docs/PREREG-AMENDMENT-2026-12-12-trend.md`).
- `host_eval.py`: the trend on the host (`build-host/po_trend`), for choosing settings on dev.
- `property_host.py`: the trend on and off over every pinned clip set; the states must match.
