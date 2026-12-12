# PREREG amendment, 2026-12-11 (third): lane PO-ML2's build

Prototype, not for real-world use.

This amends `docs/PREREG.md`, `docs/PREREG-AMENDMENT-2026-12-11.md` and `docs/PREREG-AMENDMENT-2026-12-11-ml.md` for counted runs on lane PO-ML2's build. It is committed before any of those runs; `git log` shows the order. Every earlier text and result stays as it is, and the earlier builds' results are published beside these.

## The build

The commit this file is committed in, or a later commit on this branch whose `src/`, `Makefile.qnx`, `ml/export` and `config/` match it. The harnesses refuse anything else (`tests/target/prereg2.py` `preflight()`), build the QNX binaries from that commit, and record each binary's SHA-256.

What differs from main's build 8bf2913, all in the listener (`docs/lanes/po-ml2.md` has the detail):

- The stereo gate measures how much of the song it removes: the raw block's level minus the residual's, averaged over blocks with a song playing and no siren on the residual (`src/core/nlms.cpp` `ResidualGate::process`). The measure starts over after any break (a sequence or time gap, a missing reference block, a lost reference, a new delay, a block with no song playing, a new or dead stereo writer) and on a no-siren block whose microphone does not follow the predicted song (correlation 0.1 or less), unless that block is more than 6 dB louder than the song as last heard: then it is a sound over the song, not the song stopping, and the measure is kept (`kSongDrownedRatio`, `src/core/tuning.hpp`).
- Whenever the measure starts over, for any of those reasons, the song's level is learned again too (`ResidualGate::restart_song`, review rounds 4 and 5). Review round 4 also added a check that started the measure over when a louder block still showed the song missing; review round 5 found it hid sirens after loud noise, and it was taken out before this file.
- The warning rule's window (6 siren blocks among 8) and the AI check's lower bar count only while that measure is at least 6 dB (`src/core/state.cpp` `step()`). The rule of 6 siren blocks in a row is unchanged.
- The filter's step is divided by the reference's energy in its taps plus the taps times 1e-6 (the power of a -60 dBFS reference, `kNlmsFloorPower`), not plus 1e-8. With the old floor, a song starting after silence, or after any restart of the filter's history, blew up the taps and put the song back into the residual 20 to 70 dB louder than the microphone (`src/core/nlms.cpp` `Nlms::subtract`).
- Chosen on train and dev data only, before this file: 6 dB, the window and the hint both gated, correlation 0.1, and the 6 dB louder-than-the-song check (`evidence/ml2-dev/`; the last one also on a synthetic sweep of a loud sound before a siren, `evidence/ml2-dev/loud-before-siren-*.log`). The missing-song check's 3 standard deviations (`choice-missing.txt`) went out with the check (`choice-round5.txt`: taking it out changed nothing on the train or dev sets). The step floor was not chosen from results: it is the gate's existing -60 dBFS "song playing" level, one value, checked afterwards on train and dev (`choice-floor.txt`). The floor's defect was found by replaying lane PO-SND's counted room recordings on the host for diagnosis (`evidence/ml2-dev/snd-quiet-replay.txt`); its value was not chosen from them, and those recordings are not part of this file's counted sets. No counted clip and no held-out clip was run through a detector to choose any of them.
- The cost, measured on dev before this file: with a siren alone while the stereo writes a song the microphone does not hear, the measure stays under 6 dB, so only 6 siren blocks in a row can raise. On the dev mixes of that kind, hits within K fell from 61 to 32 of 90 (tune half) and from 47 to 23 of 75 (check half), and sirens with no warning at all rose from 3 to 14 and from 6 to 29 (`evidence/ml2-dev/final-r3.txt`, `alone-detail.txt`; the same on this build, `final-r6.txt`, `alone-detail-r6.txt`). With the stereo off, both builds give 12 and 26 with no warning on the same clips.
- Two defects found in review are open on this build (`evidence/ml2-dev/README.md`, "Review round 5"; `synthetic-final.txt`). A reference that stays quiet (-51 to -81 dBFS) for many blocks and then gets loud, with only room noise in the microphone, can raise a false SIREN (on all five of the reviewer's synthetic cases; main raises on three). And a song that stops in the microphone while the stereo still writes, followed by louder noise and a tone, raises, as it does on main. Any raise they cause in a counted run is a false alarm and is published as one.

The rig also changed, on the Mac, for the live music runs only: `host/sink.py` now writes to the speaker's player unbuffered. With main's sink the song left the speaker 4.265 s after the stereo's reference; with this one 0.160 s (`evidence/ml2-rig/`). The listener looks for the stereo's delay within about 2 s, so every earlier live music run had the song outside that range. `host/mic16k.swift` now refuses Apple's voice processing (it was off) and prints that it is off.

## What runs, in this order

1. **The software set again**, unchanged in conditions, runs, clips, cases and counting rules: `python3 -I tests/target/prereg2.py run --out evidence/prereg-2026-12-11-ml2/software --amendment docs/PREREG-AMENDMENT-2026-12-11-ml2.md`. 4 conditions, 5 runs each, the clips pinned in `tests/target/prereg2_clips.sha256`. Car alarm A (`ca`) and car alarm B (`cb`) are seen clips: both ran on the earlier builds, and car alarm B is where this lane's false-alarm problem was found. Their counts are labelled seen and are not the held-out result. The harness only got stricter about when a result exists: it builds from a `git archive` of the commit, a run whose guest command failed is invalid, a case that played another clip than its own, or a replay of another length in blocks than its clip (the lengths are recorded in `harness.log`), or with any replay event or listener change inside it of another source (in `r1` and `r2` up to the block where the stereo is stopped), or with no listener line inside it, or (except `r2`, where the stereo is stopped inside it) whose replay ends on another source, is `err`, and it exits 1 unless every planned run was scored once, valid, with no `err` case. Rescoring the two earlier software batches with it (`rescore --legacy`: they recorded no clip lengths) gives their published summaries line for line.
2. **The fresh held-out negatives** (new): `python3 -I tests/target/prereg_ml2.py run --out evidence/prereg-2026-12-11-ml2/heldout`. Passes in this order: `normal` run 1, 2, 3, then `AI-off` run 1, then `REFGATE=0` run 1. After each case the guest prints which stereo is running (`TUNES_END`); it must be the one that started the case, and with the gate on the listener must name it too (with the gate off the listener names none).
3. **The live condition again**, unchanged in its cases and checks: `python3 -I tests/target/live_counted.py --amendment docs/PREREG-AMENDMENT-2026-12-11-ml2.md --out evidence/prereg-2026-12-11-ml2/live --lock <lock folder>`. 5 room runs, then 5 music runs. It builds this commit and puts every program the stack runs in `/tmp/po/bin` (listener, classifier, mic, pullover, bridge and tunes from this build; the audio gate `pogate`, which this lane does not change or build, copied from the boot image), restarts the stack from there and records each program's path and SHA-256, the boot image's `tunes` that the music runs play the song with (as in every earlier batch), and the song's SHA-256 (`live-header.txt`). A run is valid only if its own log shows every one of those programs running from that path with that hash, this commit, its own tag and the planned arguments (3 siren plays, 20 s of listening). A music run is valid only if, in addition, tunes loaded the song and the sink's recording of it is above -50 dBFS from within its first 10 s to the stereo's stop, with no silent second, for at least the 20 s of listening, and the recording lasts at least from the moment the stereo connected to the end of the siren plays. The harness exits 1 when a run left no log or any run is invalid. After a music run the stack's own tunes is restarted; if that fails, the log says FAIL.

Step 3 needs the Mac's speaker and microphone, which another lane shares through a lock. It runs with `--lock <lock folder>`: after the build and deploy it takes the lock, holds it for the 10 runs (about 11 minutes), then mutes the speaker and gives it back. If another lane holds the lock, step 3 waits for it (up to 30 minutes; after that it stops before any run and is started again later into a new, empty folder). Waiting changes nothing else.

## The held-out negatives

Clips: made by `tests/target/prereg_ml2.py make` from gitignored data; never committed. Each is 32 blocks of silence, then one held-out recording of `ml/alarms-ml2/manifest.csv` (split `heldout`), its 16 kHz WAV checked against the manifest's SHA-256 first. The song is the first 60 s of our song `late-drive_take1`. All recordings are from Freesound, licence CC0 1.0 (each row of the manifest names the sound, author, page and licence). They were picked and split by a fixed rule before any detector ran on them (`ml/alarms-ml2/README.md`), and no detector has run on the held-out split before this file.

| Clip | Freesound id | Kind | SHA-256 |
|---|---|---|---|
| `alarm-165257.wav` | 165257 | car alarm | `4f5dce4dcf5a2b188209a856b65ca48494b71df909c4a5f516946b0aa147b0bf` |
| `alarm-488549.wav` | 488549 | car alarm | `bbc4dca5103eb11286d6cda1c093f7695d7d27d25325ce5ebf318f1a943c232b` |
| `alarm-534976.wav` | 534976 | car alarm | `f92183fad4ec5613fa5a1af7602c25ad8b950fece33f3070b943e7707665b3ae` |
| `alarm-575557.wav` | 575557 | car alarm | `a24d52baca0125f19c924114659406b42c3195f787e78e4b1f733a4e3cb98838` |
| `alarm-807730.wav` | 807730 | car alarm | `1466b2e5af022e542f88112037fb54c0ed19d6a74b90edf00c7244f9f0aba41d` |
| `alarm-207750.wav` | 207750 | other alarm | `e224de55d9f35a478c856ecdf1c11cffceaf2a04874b91cf70a0861bf2607f26` |
| `alarm-209523.wav` | 209523 | other alarm | `b750132960d54456478bbd7403c3e5fa4068536e3764cce09e71ca1549a7c88a` |
| `alarm-369880.wav` | 369880 | other alarm | `9b7bf4a4d591ee603c81ee81be394b059e03cf6db2e77f2270220c0a17bd3db8` |
| `alarm-434055.wav` | 434055 | other alarm | `abd3fbc56e2f4f6bf49271cc6787f52984a8baf97f3ae77bca9c58bd608840ae` |
| `alarm-675682.wav` | 675682 | other alarm | `3ada7b4df3468f04193101f7b322debf3feedca77e65e90ba024d38d205e396e` |
| `alarm-680073.wav` | 680073 | other alarm | `3a0bd9ff162e801de51f9d5342cab230e3787cb542582a6013b0e3b16c9158a2` |
| `alarm-878172.wav` | 878172 | other alarm | `56e07d4572daf5992a8489ff7b978bcd4c5866a592d964546174b3763d5cd01b` |
| `alarm-882933.wav` | 882933 | other alarm | `7321ecbec9df3be7235e3463a6596e98285f0a683ab86a05117be774c9adb9a9` |
| `song60.wav` | (our song) | the stereo's song | `91b177d34a6dc40f6cbcca7ff0f3057bfe274800ca9c3b43bc7545216706efbb` |

The same list is in `tests/target/prereg_ml2_clips.sha256`; `run` refuses if any clip differs from it.

Per pass (`tests/target/prereg_ml2_run.sh`), with `po_floodgen` at the same fixed load for the whole pass, for each alarm in the order of the pins:

| Case | Input | Counted |
|---|---|---|
| `a<id>` | the stereo plays `song60.wav` (its reference is in the ring) but the clip has no song: the speaker is quiet while the stereo writes (`pullctl replay`, source REPLAY) | raises inside the replay |
| `b<id>` | the same clip with the stereo's song mixed in (`--mix`, source MIXED) | raises inside the replay |

Scoring (`prereg_ml2.py` `score()`, host tests in `tests/host/test_prereg_ml2_score.py`): a raise is a listener transition into SIREN from any state other than CLEARING, at a block seq inside the case's replay (its first block to its last), read from the listener's own log lines after every case. Every raise in these clips is a false alarm. A case is `err` (never a pass, never a count) when it started twice, its replay of its own pinned clip (by path) did not finish, the replay's length in blocks is not that clip's, its replay events are not all of the expected source and inside the replay, the stereo did not start, the stereo that started it is not the one named at the replay's end or the replay's final source is not the expected one, the AI setting is not the condition's, no listener line falls inside the replay, or a listener line inside it has another source. A whole pass is `err` when the guest run failed, the listener's settings do not match the condition, the load ended early, the block counters could not be read at both ends, listener lines were lost (`TR_GAP`) or unread (`TR_FAIL`), or the pass did not end. Every `err` is published with its reason. Results are given per pass and per kind (car, other) and situation (a, b), as false alarms and as clips with at least one. The harness exits 1 unless every planned case of every pass was scored once and valid.

What passes, stated now: no raise on any held-out clip. Stated before seeing them: the dev alarms (`evidence/ml2-dev/`) suggest fewer raises than main's build, and some raises are likely; they are published as they come. The `a` cases are the situation the step floor is about (the stereo writes a song the microphone does not hear); with the gate off (`REFGATE=0`) the floor plays no part.

## What we expect on the other sets, stated now

- **Software set, `r1`** (the reference lost with the song still in the microphone): no change. With the reference lost the window was already off on main's build and stays off, so only 6 siren blocks in a row can raise, and the song's loud moments break that run. We expect the same late raise (10 blocks after the onset, a miss under K = 8) and publish it as a miss. This lane does not fix `r1`; `docs/lanes/po-ml2.md` says why.
- **Software set, `ca` and `cb`**: seen clips; counts published, labelled seen.
- **Software set, `c1`** (the siren alone while the stereo writes a song that is not in the clip): with AI on, main's build raised 2 blocks after the onset through the AI check's lower bar; on this build that bar needs the song measured as removed, and here no song is heard, so we expect the raise about 5 blocks after the onset, as with AI off on every build. Still a hit under K = 8.
- **Software set, `c3`, `r2`**: hits as before. `c3` (siren under the song, mixed in) may raise later than on main's build, because the window now waits until the song is measured as removed.
- **Live music runs**: with the sink fixed, the song now reaches the microphone within the listener's delay range. We expect fewer false alarms than the earlier builds' 24 in 5 runs; any count is published.
- **Live room runs**: no song in the cabin and the stereo's reference shown LOST (as in trial run t5), so the window is off on this build and was already off on the earlier ones (with the reference lost only the reference-OK path sets the cabin flag, `src/core/nlms.cpp`). We expect the same as before (12, then 5 false alarms in 5 runs on the earlier builds).

## Before this amendment

Written here so nothing is hidden. Before this file was committed, none of it counted:

- Five trial runs of `tests/target/live.py` on the po guest (tags `ml2-t1` to `ml2-t5`, logs gitignored in `.private/live/`), while finding the cause of the music false alarms, with earlier versions of the sink and the listener (listener SHA-256 `d6381d07...` in t1, `c9a6fd70...` in t2 to t5). Music runs t1 to t4 raised 3, 0, 4 and 1 false alarms in their no-siren windows; room run t5 raised none; every run heard the siren. They found that the song left the speaker about 4 s late (the sink's buffer), which `evidence/ml2-rig/` measures.
- `tests/target/po_tap.cpp` recorded the microphone and reference blocks the listener read in those runs; `tools/po_tapsim` replays them on the host. They were used for diagnosis only.
- The latency checks in `evidence/ml2-rig/` (rig only, no guest): main's sink 4.26 s late (FAIL); this branch's sink failed twice on room noise (it found 8 and then 4 of the 10 click starts, all at 0.17 to 0.20 s), then passed at 0.170 s with 10 of 10. A stricter check of the kept click times (review round 5) rescored all four to the same results.
- Host replays of lane PO-SND's three counted quiet-room microphone recordings (`evidence/ml2-dev/snd-quiet-replay.txt`), which found the filter's step-floor defect. Exploratory; PO-SND's results are theirs and are not re-scored here.
- Five rounds of second-model review (Codex) of the detector and harness diffs, two more than this lane was given: rounds 4 and 5 were run because each round before them had found a product defect. Every finding was checked against the code; the fixes are in the commits before this file, and the two findings left open are named above (`docs/lanes/po-ml2.md`). No sixth round.

No clip, case, condition, threshold or scoring rule was chosen or changed because of those outcomes. The changes they led to are the sink fix, the step floor (its value is the gate's existing -60 dBFS level), the review fixes and the harness fixes above.

## What would change the claims

- Held-out negatives: the false-alarm counts, per kind and situation, AI on and off, are this build's numbers for non-siren alarms. Any raise is published as a false alarm.
- Live music runs: fewer false alarms than 24 in 5 would be evidence that the fixed rig and this build stop the song's false alarms over the air; the same or more is published as it is. The rig change and the build change both apply, and these runs cannot separate them.
- `r1`: a hit would be published; a miss is published as a miss.
- AI on against off: a null difference is published as a null. This build makes no claim that the AI check helps.
