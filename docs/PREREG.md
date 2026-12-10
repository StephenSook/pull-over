# Pre-registration: Pull Over

Written and committed before any counted run. Changes after the first counted run are new sections with their own date; the original text stays.

Date: 2026-12-10. Platform for every count: QNX 8.0.5 (805r1 image) in QEMU 11.1.4 under TCG, 4 vCPU, 4 GB, on a MacBook Pro M5 Pro. Every published number carries that label. Counts only; no claims about real-time latency on vehicle hardware, and no comparison with any other operating system.

## Definitions
- **Block**: 64 ms of audio stamped by the `mic` process when it is written to the ring.
- **Late block**: a block handled by `listener` more than 2 block periods (128 ms) after its stamp.
- **Dropped block**: a gap in the block sequence numbers seen by `listener`.
- **Hit**: the warning state is raised within K = 8 blocks (512 ms) of the labelled siren onset.
- **Miss**: no warning within K blocks of onset, for a clip labelled siren.
- **False alarm**: a warning raised on a clip labelled no-siren, or more than K blocks before a labelled onset.
- **Lead time**: labelled onset to warning, in blocks, from the event log.

## Conditions (5 runs each, fixed seed, fixed clip order)
1. **normal**: all processes at their designed priorities, fixed-priority channel.
2. **FLAT**: `PULLOVER_FLAT=1`, all processes at priority 10, no fixed-priority flag.
3. **flag-only**: designed priorities, fixed-priority flag removed.
4. **REFGATE=0**: residual gate (stereo-signal subtraction) off.
5. **stereo kill**: `tunes` and its media disk driver killed mid-run.

`floodgen` runs at its fixed load in every condition.

## Acoustic cases (pass counts published as they come out, failures included)
- **siren alone**: siren played, no music. Pass: hit in each run.
- **song with a siren inside it**: the stereo plays a song that contains a siren sound. Pass: no warning from the song's siren while the residual gate is on.
- **song plus a real siren**: the same song plus a real recorded siren at a different pitch and a lower level. Pass: hit in each run.
- **reference cut**: the stereo's reference signal is cut mid-run. Pass: the system fails toward the alert (`ref=LOST` shown, detection continues without subtraction).

## Classifier table
Hit, miss and false-alarm counts with Wilson 95% intervals on held-out clips, at siren-to-music ratios of +10, 0, -6, -12 and -18 dB. Held-out clip hashes are pinned in `ml/heldout.sha256` before training starts; a test fails if any held-out file changes. Lead time with the classifier on versus off on the same clips.

## Fallback, stated now
If the live acoustic path misses its counts, the song is mixed into the microphone feed inside the `mic` resource manager with a known delay, labelled "mixed in software" wherever it is shown. The live acoustic path stays in the film for the cases it passes.

## What would make us change the claim
- If FLAT shows no more late or dropped blocks than normal across 5 runs, we publish the null and the QNX beat leads with fault survival (stereo kill, AI kill, restart), not scheduling.
- No direction arrow is shown unless a measured direction test at known bearings passes.
