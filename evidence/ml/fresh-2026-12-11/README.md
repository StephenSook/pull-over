# Fresh held-out set: the one scored run (host only)

Prototype, not for real-world use. Offline, on the host (a Mac, clang), on mixes of recorded audio. No QNX, no clock, no timing: lead times are 64 ms blocks of the input. These numbers say nothing about a car, a microphone or QNX timing.

What ran: `docs/PREREG-ML-FRESH.md` (committed in `2d9fb83`, before any DSP commit and before this run), once, on 2026-12-11. Base is `c7c35fe` (main before lane PO-ML); lane is `73bb118` (clean tree). Both were built by `ml/sim_eval.py bins` (`bins.json`); the items by `ml/sim_eval.py build fresh` from the pinned set (`ml/fresh/fresh-heldout.sha256`, checked before scoring: 76 of 76 match, `run.log`).

| File | What |
|---|---|
| `results.csv` | every run: 27,476 rows (item, condition, first SIREN block, warnings raised) |
| `items.jsonl`, `items.sha256` | the 2,813 items (song offsets, ratios, segments) and the SHA-256 of their audio, which `build fresh` reproduces |
| `report.md` | every table, recomputed by `ml/.venv/bin/python -I ml/sim_eval.py report evidence/ml/fresh-2026-12-11/results.csv` |
| `summary.md` | the primary comparison and the main secondary rows |
| `run.log` | the bins, the dev run before it, the build and the run |

Item counts differ from the pre-registration's text in one place: songs alone are 148, not 150, because one 10 s window of m22 and one of m23 were near-silent (under -50 dBFS RMS) and the builder skips such windows (a rule in `ml/sim_eval.py` since `51ab58c`, which the pre-registration did not spell out).

## Primary comparison (pre-registered)

Siren under a song (m01 to m24), gate on, headroom mix: hits within 8 blocks of onset, with Wilson 95% intervals.

| Build | AI | Hits, all ratios | Early false alarms | Median lead (blocks) |
|---|---|---|---|---|
| base | off | 216 of 800 (27%, 24 to 30) | 0 | 5 |
| lane | off | 414 of 800 (52%, 48 to 55) | 0 | 5 |
| base | on | 252 of 800 (32%, 28 to 35) | 0 | 5 |
| lane | on | 426 of 800 (53%, 50 to 57) | 0 | 5 |

Per ratio (+10, 0, -6, -12, -18 dB), lane AI off: 84, 84, 83, 85, 78 of 160; base AI off: 45, 45, 44, 44, 38 of 160.

Songs alone (10 s each), gate on: items with a false alarm. Base 0 of 148 (AI off) and 3 of 148 (AI on); lane 1 of 148 (AI off) and 4 of 148 (AI on).

**What we may say, by the pre-registered rule:** the lane's hits are higher, but its songs-alone false alarms (1 against 0 with the AI off, 4 against 3 with it on) exceed base's, so "better under music" may NOT be claimed. What may be said: on these recordings, offline, the lane warned within 8 blocks on 414 of 800 siren-under-song items against base's 216, and raised one more false alarm than base on 148 song-only items (AI off).

## Secondary rows

| Case | base AI off | lane AI off | base AI on | lane AI on |
|---|---|---|---|---|
| siren under the siren-sound piece (n01) | 98 of 400 | 180 of 400 | 104 of 400 | 192 of 400 |
| clamped mix (the guest's MIXED fallback adds at full level) | 216 of 800 | 412 of 800 | 255 of 800 | 426 of 800 |
| 10% of reference blocks dropped | 134 of 800 | 276 of 800 (1 early) | 167 of 800 (1 early) | 294 of 800 (2 early) |
| gate off (no reference) | 100 of 800 (35 early) | the same | the same | the same |
| siren alone (song as reference, not in the mic) | 26 of 80 | 45 of 80 | 42 of 80 | 53 of 80 |
| air: siren under a song 300 ms late through a speaker stand-in, 0 and -6 dB | 10 of 160 (12 early) | 53 of 160 (32 early) | 8 of 160 (30 early) | 48 of 160 (47 early) |
| siren-sound piece alone (6 items) | 0 false alarms | 0 | 0 | 0 |
| songs alone, gate off | 30 of 142 with a false alarm | the same | the same | the same |
| air: songs alone (20 s), a false alarm at any time | 2 of 24 | 7 of 24 | 5 of 24 | 11 of 24 |
| air: songs alone, a false alarm from block 160 on (25 items) | 1 of 25 | 2 of 25 | 4 of 25 | 3 of 25 |

The air rows are the live path's weak point: before the delay is found (about 8 s of song) the song is not removed, and with the window rule the lane raises more early false alarms than base there (32 against 12 with the AI off). After block 160 the counts are close (2 against 1). Full tables with intervals: `report.md`.

## Limits

Items are not independent (up to 8 segments per recording, songs reused), so the intervals are narrower than the truth. Each item starts cold. Segment onsets are labelled region starts. The air delay and speaker are fixed stand-ins. Wikimedia Commons licences are as Commons states them (`ml/DATA-CARD.md` amendment 3). The set has now been scored once; any later use of it is a second use and must say so.

## 2026-12-14 correction

We recomputed the median lead from the saved hits in `results.csv`.
For both base `air_song` rows, `report.md` lists the upper middle value of 6 blocks.
The median is 5.5 blocks with AI off (10 hits) and with AI on (8 hits).
The first two delay searches finish at input blocks 96 and 160 with uninterrupted input.
The estimate of about 8 seconds above was too short. Agreement can take longer.
