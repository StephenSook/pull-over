# Pre-registration: detection under music on a fresh held-out set (host only)

Prototype, not for real-world use.

Written 2026-12-11 and committed before the fresh set is scored. This file is not edited after that; a change is a new dated section, committed before the run it changes.

## What is tested, and where
The listener's decision path (the residual gate and the raise rule in `src/core/`) and a model of the classifier process, run on the host by `tools/po_sim.cpp`. Counts only, in 64 ms blocks of the input. No QNX, no clock, no timing. These numbers say nothing about a car, a microphone or QNX timing. The guest runs are a separate lane (PO-Q1).

Two builds are scored on the same items:
- **base**: commit `c7c35fe` (main before this lane), classifier window every 16 frames.
- **lane**: the lane's final commit, named in the run log, built from a clean tree (`ml/sim_eval.py` refuses a dirty one), with the classifier window step read from its own `src/classifier/main.cpp`.

The int8 model is the shipped one (model id `115dd9309f28ad9d`, `ml/export/`) in both. It is not retrained.

## The fresh set
`ml/fresh/` and `ml/DATA-CARD.md` amendment 3: 13 siren recordings and 25 songs from Wikimedia Commons, pinned by SHA-256 in `ml/fresh/fresh-heldout.sha256`; 80 siren segments of 3.0 s from the labelled regions in `ml/fresh/regions.csv`. Nothing in it was used for development.

## Items (`ml/sim_eval.py build fresh`, seed 20261212)
Every item models the guest's counted case 3 (`tests/target/prereg_run.sh`): the song reaches the microphone 80 samples (5 ms) after the listener's reference window, as on the MIXED path.
1. **Siren under a song**: each segment with two of the 24 songs (a seeded order, used in turn) and with the siren-sound piece `n01`; at siren-to-music ratios of +10, 0, -6, -12 and -18 dB (RMS over the siren's 3.0 s); the song at -15 dBFS RMS over the same span (the guest's case-3 song measured -14.6 dBFS); 32 blocks of song, then the siren, then 16 blocks of song. Two mixes: **headroom** (one gain on mic and reference so no sample passes 0.99) and **clamp** (no common gain; samples past full scale are clamped, as the guest's MIXED path adds the stereo at full level). 2,400 items.
2. **Siren alone**: each segment once at -15 dBFS RMS after 32 blocks of silence; the reference is a song that is not in the microphone (as the guest's case 1). 80 items.
3. **Songs alone**: each of the 25 songs, 6 items of 10 s spread over the song. 150 items.
4. **Air**: the song reaches the microphone 4,800 samples (300 ms) later than in item 1, through a fixed stand-in for a small speaker and a room (`speaker()`: a high-pass and two reflections), as when a laptop or phone plays it. Each segment with one song at 0 and -6 dB, after 192 blocks of song (so a delay can be found): 160 items. Each song alone for 20 s: 25 items.

## Conditions
For base and lane: gate on (the reference given) and gate off (no reference, REFGATE=0); AI on and off; both mixes for item 1. Gate on with 10% of reference blocks dropped (seeded per item), AI on and off, headroom only. Air items: gate on, headroom, AI on and off.

## Definitions (the guest harness's rules)
- **Lead**: the item's first SIREN block minus the labelled onset (block 32; 192 for air items).
- **Hit**: 0 <= lead <= 8 (K = 8).
- **Early false alarm**: lead < -8. Counted apart from misses.
- **Miss**: anything else (no warning, a warning after K, or a first warning less than K blocks before the onset).
- **Song alone**: a false alarm is any warning raised in the item. Air songs alone are also counted from block 160 on (after a delay can have been found).

## What is reported (`ml/sim_eval.py report`)
Every cell: hits out of items with a Wilson 95% interval, per ratio and in total; early false alarms; the median lead of the hits in blocks; songs alone: items with a false alarm and warnings raised. Every condition is published, the nulls and the losses included. The primary comparison, stated now: **lane against base, gate on, headroom mix, songs `m01` to `m24`, AI off and AI on, hits by ratio, and songs-alone false alarms with the gate on.** Everything else is secondary.

## What we may say afterwards
Only the counts in the tables, with "offline, on the host, on these recordings". "Better under music" may be said only if the lane's primary hits exceed base's and the lane's songs-alone false alarms (gate on) do not exceed base's. If they do not, we say so and keep base's behaviour in the claims.

## Limits, stated now
- Items are not independent (one recording gives up to 8 segments; songs are reused), so the intervals are narrower than the truth.
- Each item starts cold: the filter has not heard the song before the item. On the guest the listener runs all the time.
- Segment onsets are the labelled starts of siren regions; a siren may be quieter at some segment starts than others.
- The air condition's delay and speaker filter are fixed stand-ins, not a measured car or room.
