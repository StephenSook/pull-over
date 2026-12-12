# Lane PO-ML2: false alarms from our song and from other alarms

Prototype, not for real-world use. Host work ran on a Mac (clang) on recorded or mixed audio; guest work ran on the po guest (QNX 8.0 in QEMU under TCG, 4 vCPU, 4 GB, on a MacBook Pro M5 Pro). Counts only; no timing of QNX parts is published.

Branch `lane/po-ml2`, from main 8bf2913. Counted runs are under `docs/PREREG-AMENDMENT-2026-12-11-ml2.md` (committed 93d69a9, before them).

## Counted results (`evidence/prereg-2026-12-11-ml2/`)

All three sets ran on the same binaries (the same SHA-256 in each header), every planned run valid, every harness exit 0.

| Set | Result | Earlier builds |
|---|---|---|
| Live music runs (song through the Mac speaker, 5 runs) | 3 false alarms, one in each of 3 runs; siren raised 5 of 5 | 24 in 5 of 5 on both main's and lane PO-ML's build |
| Live room runs (5 runs) | 0 false alarms; siren raised 5 of 5 | 12 (main), 5 (PO-ML); this drop was not expected and is not explained by this lane's change |
| Software set, car alarm B (seen), gate on | 0 and 0 false alarms (AI on, AI off) | 4 and 4 (main), 7 and 10 (PO-ML) |
| Software set, `c1` / `c3` / `r1` / `r2` | hits 5 of 5 (`c1` lead 5 with AI on, as predicted, against 2 before); `c3` lead 2 with AI on; `r1` still a miss in every run (10 blocks after the onset); `r2` held | as predicted in the amendment |
| Fresh held-out non-siren alarms (13 CC0 clips, never seen) | **FAIL**: 19, 21, 22 false alarms per gate-on pass, 19 with AI off, 25 with the gate off; the gate lowered car alarms under the song (4 to 5 against 11) but other alarms raised in 7 of 8 clips | no earlier run |

The music runs changed two things at once (the rig's sink and the build), so they cannot say which one stopped most of the song's false alarms. The held-out set shows this lane did not solve non-siren alarms: four of the eight other alarms raise even with the gate off and no song, which is the siren detector itself, not the gate.

## 1. Our song raised false SIRENs over the air

**What was wrong.** The brief listed five suspects. Each was checked before anything changed:

| Suspect | Finding |
|---|---|
| Is the estimated offset applied to the residual? | Yes, when found (`src/core/nlms.cpp` `ResidualGate::process`, `DelayFinder`). Over the air it was never found: the song reached the microphone outside the search range (next row). |
| Is the reference ring long enough for about 1.2 s? | Yes: 36 blocks (`kRefRingSamples`, 2.3 s); the search covers 1,024 lags of 2 ms (about 2 s, `kDelayLags`). |
| Are 16 ms of taps enough for a room? | Not the cause. On the host, the live music recordings replayed with 256 taps and with 1,024 taps raised the same warnings except one more at 1,024 in one run. |
| Does the Mac's microphone path process the sound? | No. `host/mic16k.swift` takes the raw input node; Apple's voice processing is off. It now refuses to run if it is on, and prints its state (`evidence/ml2-rig/README.md`). |
| Does the filter converge? | Yes, once the delay is found. On the host, the live recordings with the sink's own copy as the reference raised no warning after the delay locked. |

**The cause was the rig.** `host/sink.py` (the stereo's stand-in speaker on the Mac) wrote to the player's pipe through Python's buffered writer: 128 KiB, 4.1 s of this audio. The song left the speaker 4.265 s after the stereo's reference, beyond the listener's 2 s search, so the gate never found it and the song itself raised warnings. Measured with clicks at uneven times through the real speaker and microphone: main's sink 4.265 s (FAIL), this branch 0.160 s (PASS) (`evidence/ml2-rig/`).

**What changed.**
- `host/sink.py`: the player's pipe is unbuffered and every block is written in full.
- `host/mic16k.swift`: refuses voice processing; prints that it is off.
- `src/core/nlms.cpp` `ResidualGate::process`: measures the song removed (`GateResult::removed_db`, `removing`); see section 2.
- `src/core/state.cpp` `step`: the 6-of-8 window and the AI hint count a block only while the song is being removed (`AlertInput::removing_song`).
- `src/listener/main.cpp` `judge`: passes `removing`; a new or dead stereo writer starts the measure over.
- `src/core/nlms.cpp` `Nlms::subtract`, `src/core/tuning.hpp` `kNlmsFloorPower`: the filter's step floor; see "A second cause" below.
- `src/core/nlms.hpp` `ResidualGate::restart_song`, called at every place the measure starts over: the song level the louder-than-the-song check uses is learned again too (review rounds 4 and 5).

**A second cause, found late, from lane PO-SND's data.** PO-SND's live room runs through io-snd raised SIREN 29 times in 3 quiet runs while the stereo wrote its song into the reference ring and the speaker played nothing. Replaying their three room recordings on the host (`tools/po_sim`, song in the reference) showed the residual 47.7 dB louder than the microphone at the median block, on main and on this lane's round-4 build alike. The filter's step is divided by the reference's energy in its taps plus a floor; the floor was 1e-8 in all, so the tiny first samples of a song after silence (or after any restart of the filter's history) moved the taps by tens in one sample, and the song came back into the residual 20 to 70 dB too loud, for many blocks, often siren-like. The floor is now the taps times 1e-6, the power of a -60 dBFS reference, the level below which the gate already treats a song as not playing. One value, taken from that constant, not tuned. Red at cc61c20, green at 94269d0 (`tests/host/test_gate.cpp` `song_starts_after_silence_unheard`, `evidence/ml2-dev/floor-*.log`). On train and dev it removed some alarm warnings and added hits, with no new warning (`evidence/ml2-dev/choice-floor.txt`). On PO-SND's three recordings the residual median fell to 0.1 dB over the microphone and the host raises from 5 to 4; without any reference the same recordings raise once on every build, so 3 raises remain unexplained there, and the host cannot reproduce the guest's ring timing. This is exploratory and not counted (`evidence/ml2-dev/snd-quiet-replay.txt`; the final build gives the same, `snd-quiet-replay-final.txt`). It did not change this lane's own trial replays (t1 to t5). Review round 5 found where the floor stops short: a reference that stays quiet but not off (-51 to -81 dBFS) for 10 blocks and then gets loud, with only room noise in the microphone, still raises (all 5 synthetic seeds; main raises on 3 of 5). A near-end step (also dividing by 0.3 times the microphone's power) fixed those seeds but lost dev hits and added raises, so it was not shipped. Open (`evidence/ml2-dev/README.md`, "Review round 5").

## 2. Car alarm B raised false alarms with the gate on

Car alarm B is a seen, counted clip; nothing was tuned on it.

**New data.** 39 CC0 non-siren alarm recordings from Freesound (15 car alarms, 24 other alarms), each pinned by SHA-256 with its licence, author and page (`ml/alarms-ml2/manifest.csv`, `README.md`, `fetch.py`). They were split by a fixed hash rule before any detector ran: 13 train, 13 dev, 13 held-out. The held-out split was pinned and pre-registered (`tests/target/prereg_ml2_clips.sha256`) before any detector ran on it.

**Mechanism.** On main, the 6-of-8 window and the AI hint (which lowers the bar to 3 in a row) counted any residual candidate while a reference was present, even when the filter was removing nothing. A non-siren alarm under a song the gate cannot remove then looks like "a siren under music" and gets the lower bar. Now the gate measures how much of the song it removes (raw level minus residual level, averaged over blocks with a song playing and no siren on the residual) and the window and hint count only while that is at least 6 dB. The measure starts over after any break (a sequence or time gap, a missing reference block, a lost reference, a new delay, a block with no song playing, a new or dead stereo writer) and on a no-siren block whose microphone does not follow the filter's predicted song (correlation 0.1 or less), unless that block is more than 6 dB louder than the song as last heard (`kSongDrownedRatio`; a loud sound over the song is not the song stopping). Each block counts at most 12 dB. The rule of 6 siren blocks in a row is unchanged, and clearing still comes from the DSP.

**Choice, on train and dev only** (`evidence/ml2-dev/README.md`): 6 dB (3 dB left more car-alarm warnings; 10 dB gave the same as 6); window and hint both gated (gating the window only gave more train warnings); correlation 0.1 (0.3 to 0.7 cost more dev hits; a 3 dB level margin failed when the filter had already adapted down; a fast-falling measure cost 37 of 282 hits). The louder-than-the-song check (6 dB; 10, 14 and 20 dB also passed the synthetic sweep, 6 dB kept the most dev hits) came from review round 3. Final build against main on dev (`evidence/ml2-dev/final-r6.txt`): car-alarm warnings with the song mixed in 3 to 0 (AI on); tune hits 300 to 285 and early raises 30 to 10; check hits 209 to 195, early raises 31 to 9, warnings on songs alone 2 to 1. Train alarms, AI on: B car 4 to 2 warnings, A and B other 4 and 4 to 1 and 2. Fewer hits is the cost: the lower bar now waits until the song is measured as removed. It falls on the siren alone while the stereo writes a song the microphone does not hear: there the measure stays under 6 dB and only 6 in a row can raise, so hits within K on those dev mixes fell from 61 to 32 of 90 (tune) and 47 to 23 of 75 (check). With no warning at all: 14 of 90 and 29 of 75 on this build against 3 and 6 on main. With the stereo off, both builds give the same on those clips (12 and 26 with no warning), so this build with an unheard song is close to the stereo-off case, a little worse (`evidence/ml2-dev/alone-detail.txt`, unchanged on the final build in `alone-detail-r6.txt`). Main did better there only through the same path that raised the car-alarm warnings.

**Safety rule kept.** The classifier may only lower the raise bar on the DSP's own cabin candidates, and now only while the song is removed; clearing comes from the DSP. `tests/host/test_fusion.cpp` (AI-on warnings include DSP-only warnings, on generated audio and on 512 generated traces, with the removal flag varied) is green.

## 3. Reference lost with the song still in the microphone (`r1`): NOT FIXED (chosen)

**Why it misses.** With the reference lost, the gate judges the raw microphone and only the rule of 6 siren blocks in a row can raise (the window needs the reference-OK path, on main and here). In `baked.wav` the song's loud moments break the siren's run: on the host, raw candidate blocks 32, 33, 34, then 35 and 36 not (the song's transient), then 37 to 41, so the raise comes at block 42, 10 blocks after the onset, a miss under K = 8. A 6-of-8 window on the raw microphone would raise at block 39 (onset + 7).

**Why not changed.** Letting the window count raw blocks with no reference was tried on the dev tune set: hits 86 to 115 but early raises 51 to 105 and songs alone raising 12 to 14. It doubles false alarms in song lead-ins, so it was rejected. Skipping blocks masked by a loud song (M = 6, 10, 15 dB) gave no measurable dev gain. A fix needs a way to tell the song's transients from a siren's breaks without the reference (for example, the song's own siren-likeness or a classifier hint that counts with no reference); none was found that held on dev data. K, the hit rule and every threshold are unchanged.

## 4. LIVE label on the dash: DONE

`web/shared/view.ts` `labelsOf()` adds a LIVE chip on every live frame, never on a replay or a placeholder; `web/shared/view.test.ts` covers both (commit `26d4933`). `node` is blocked on this Mac, so the web tests run only in CI's web job.

## Tools added

- `tests/target/po_tap.cpp`: on the guest, records the microphone and reference blocks the listener reads.
- `tools/po_tapsim.cpp`: replays a po_tap recording through the gate, classifier model and warning rule on the host; follows writer changes and the listener's hint freshness.
- `tools/sim_classifier.hpp`: the classifier model shared by `po_sim` and `po_tapsim`; `po_sim --trace` prints the delay, levels, judged and removed.
- `tests/target/sink_latency.py`: the rig's speaker delay, with `--selftest`.
- `ml/alarms-ml2/eval/`: the host evaluation scripts.
- `ml/alarms-ml2/eval/loud_before_siren.cpp`: a synthetic sweep of a loud non-siren sound just before a siren (384 cases), for the song-removal measure.
- Harness: `prereg2.py` builds a `git archive` of the commit and takes `--amendment`; a failed guest run, a case that played another clip, or a missing run is never a pass. `live_counted.py --amendment` puts every stack program in `/tmp/po/bin` from that build (pogate from the boot image), pins each by SHA-256, and checks each run's log for those programs, the commit, its tag and arguments, the song loaded and the sink's sound. `prereg_ml2.py` and `prereg_ml2_run.sh` run and score the held-out negatives (`tests/host/test_prereg_ml2_score.py`).

## Reviews (Codex)

Round 1 (on the detector and rig diff): 2 high, 8 medium, 3 low, all checked against the code. Fixed: the measure now starts over after a gap in time, on the first missing reference block, after a missing aligned block, and on a block with no song; `replay.cpp` and the tests pass the real `judged`; `po_tapsim` follows the ring's writer, resets the classifier on a gap and refuses a partial file; the trace prints the effective level; the latency check matched clicks on a grid and could pass on periodic bursts. Not changed: a strict "DSP-only SIREN implies AI-on SIREN" counterexample through the clearing hold, which main has too (the active-warning inclusion holds; lane PO-ML recorded the same).

Round 2: 1 high, 3 medium. The measure could stay high after the speaker went quiet while the stereo still wrote (a tone with breaks then raised through the window): fixed with the correlation check and the per-block cap, chosen on train and dev. A writer that took over before the next block kept the old measure: fixed (`restart_song()`). The latency scorer could report an early delay when extra starts came 40 ms early, and its median of ten took the upper value: fixed, with both cases in `--selftest`, and the room measurement repeated. `po_tapsim` delivered a hint queued before a gap: fixed.

Round 3 (verdict BLOCK): a high product finding, confirmed and fixed: the correlation restart (round 2) made a siren that follows a loud non-siren sound miss, because the loud block failed the correlation and the filter had adapted to it (synthetic sweep: 5 of 384 misses). Comparing against the current prediction fixed nothing (still 5); comparing against the song as last heard did (0 of 384; red at `1b12951`, green after, `evidence/ml2-dev/loud-before-siren-*.log`, host test `loud_sound_before_siren`). Also fixed: `po_tapsim` started a hint's hold when queued rather than delivered; the latency scorer now needs the same click match at every delay that fits (a case with early starts used to pass); the held-out harness checks each case's own clip, length, stereo and listener lines and plans from the manifest; the live harness now deploys and pins every stack program, not only the listener and classifier; the software harness builds from the commit, invalidates a failed guest run and a wrong clip, and exits 1 when anything is missing. Not fixed (open, chosen): a quiet tone at the song's own pitch under the song can raise; main's build raises on the same input at the same block, so it is not new here.

Round 4 (verdict BLOCK, 4 high and 5 medium, each checked against the code). Product, both reproduced first and fixed in cc61c20 (red at 1b82ae2, green after, `evidence/ml2-dev/round4-*.log`): the song stopping under a louder sound kept the measure, so a tone after it raised at block 46 (main raises there too); and the song level the check compares with was kept across a pause, so a siren after a loud sound under a quieter song raised one block late. Fixed with the missing-song check and by learning the song level again whenever the measure starts over (`evidence/ml2-dev/choice-missing.txt`). Round 5 took the missing-song check out again (below). Harness, all fixed with host tests: held-out cases with the gate off could never be valid (the listener names no stereo then; the guest now reports the stereo at each case's end); the live header's stereo pin was written in a form the reader skipped, and an empty log scored 0 instead of exit 1; software cases did not check the replay's length or the source of every event inside it; the music runs' sound check counted the whole recording, not the song's continuity; the put-back after a music run could restart the wrong stereo silently; `run.py` reported a clean tree when git failed; the latency rescore trusted any `sent.txt`. Rescoring both earlier software batches still gives their published summaries line for line.

Round 5 (verdict BLOCK, 3 high product and 5 harness findings, each reproduced before any change). This lane was given 3 review rounds; rounds 4 and 5 ran because the round before each had found a product defect. No sixth round. Product:
- The round-4 missing-song check hid sirens: two louder noise blocks under a song that kept playing restarted the measure, and a 10-block siren after them was never raised. The check is out (3b2be42; red at 5152269, green after, `evidence/ml2-dev/round5-noise.log`, host test `short_siren_after_loud_noise(false)`). It changed nothing on train or dev (`choice-round5.txt`). The round-4 case it was for (the song stops in the microphone, then louder noise and a tone) raises again at block 46, as on main. A missed siren is worse than that false alarm. Open, shared with main.
- Five of the measure's restarts kept the song level: a louder song, a reference gap and a quieter song hid a short siren. Every restart now calls `restart_song()` (5152269; red at 933fb6e, `round5-gap.log`, `short_siren_after_loud_noise(true)`).
- The step floor does not cover a quiet reference that later gets loud (section 1). Open.
Harness, all fixed with host tests and red logs at the commit before (`round5-harness.log`): a software case with no listener line inside its replay scored a miss, and one whose replay ended on another source scored at all (16d1165); `prereg2.py rescore` silently used the legacy rules when `harness.log` was missing (now `--legacy` must be asked for); the live music check did not require the sink's recording to last to the end of the siren plays (0c8a4b9); the latency rescore let each click frame move by a frame on its own (2642890, now one start must round to all ten). The earlier software batches and the kept latency recordings rescore to their published results.

## Still not fixed

| What | Why | Status |
|---|---|---|
| Non-siren alarms on the fresh held-out set: 19 to 22 false alarms per gate-on pass; other alarms raise in 7 of 8 clips | Four of them raise with the gate off and no song: the siren detector itself takes them for sirens. This lane changed only when the window and the hint may count | Open; needs a detector that tells such alarms from sirens, trained and checked on new data (the held-out clips are now seen) |
| `r1`: the reference lost with the song in the microphone raises 10 blocks after the onset (section 3) | No fix held on dev data without doubling false alarms in song lead-ins | CHOSEN; needs a way to tell the song's transients from a siren's breaks without the reference |
| The siren alone while the stereo writes a song the microphone does not hear (`c1`, dev `alone`): fewer hits within K than main (section 2) | The cost of gating the window and hint on the song being removed; close to the stereo-off case | CHOSEN; the lane's task was false alarms |
| A reference quiet (-51 to -81 dBFS) for many blocks, then loud, with room noise only: false SIREN | Found in round 5; the one candidate fix lost dev hits and added raises | Open; needs a filter step that also respects the microphone's level without costing dev hits |
| The song stops in the microphone, then louder noise and a tone: false SIREN at block 46 | The round-4 check for it hid sirens (round 5) | Open; main raises at the same block |
| A quiet tone at one of the song's pitches between siren-like blocks under the song (round 3) | Not found a fix that kept dev hits | Open; main raises at the same block |
| A strict "DSP-only SIREN implies AI-on SIREN" counterexample through the clearing hold (round 1) | Present on main too; the active-warning inclusion holds (`tests/host/test_fusion.cpp`) | Open, pre-existing |
| PO-SND's 29 guest raises in quiet rooms (no sound played, stereo writing into the ring) | Host replays of their three recordings with the song in the reference: the floor removes the song blow-up (residual median 47.7 dB to 0.1 dB over the microphone; raises 6 on main, 4 on this build, AI off). With no reference the recordings raise once on every build (quiet-3). The host cannot reproduce the guest's ring timing | Partly covered, host only, not verified on the guest; the room sound alone still raises once on every build, and 3 host raises with the song in the reference are unexplained |

## Process notes

- The Mac's speaker and microphone are shared with lane PO-SND through a lock folder. Once, a chained command of this lane released the lock while PO-SND held it; it was put back at once. Every sound this lane played was under its own lock, with the speaker muted afterwards. After the third latency check the speaker was found unmuted (the check puts back the state it found, which was unmuted) and was muted by hand; the log says so.
- One second-model review (round 3) was started with a shell `&` instead of the tool's background mode; it ran to the end and its report was read in full.
- The latency check through the real speaker failed twice on room noise (8, then 4 of the 10 clicks found, all at 0.17 to 0.20 s) before it passed at 0.170 s with 10 of 10. All three logs are published (`evidence/ml2-rig/`).
- The first start of the counted software set stopped before any run: the push of `pullover` to `/tmp/po/bin` failed with "Resource busy", because this lane's live trials had left part of the stack running from that folder. Nothing was written to the output folder. The stack was restarted from the boot image (`tests/target/stack.sh boot`), and the set was started again with nothing else changed. The same restart runs before the held-out and live sets.

