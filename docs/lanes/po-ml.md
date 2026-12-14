# Lane PO-ML: detection under music (host first)

Prototype, not for real-world use. Everything in this note ran on the host (a Mac, clang), offline, on recorded or mixed audio. Nothing here is a QNX measurement. Lead times are counted in 64 ms blocks of the input, never measured on a clock. Lane PO-Q1 runs this code on the guest.

Branch `lane/po-ml` (draft PR #43). Commits in order (`git log c7c35fe..HEAD`):

| Commit | What |
|---|---|
| `51ab58c` | `tools/po_sim.cpp` (a host model of the listener's per-block decision and of the classifier process) and `ml/sim_eval.py` (the evaluation harness); the int8 known-answer test as a host test (`kat_host`) |
| `5952c98` | harness: "air" items (the song 300 ms late through a speaker stand-in) |
| `2d9fb83` | the fresh held-out set (`ml/fresh/`, `ml/DATA-CARD.md` amendment 3) and `docs/PREREG-ML-FRESH.md`, before every DSP commit and before the set was scored |
| `c6a4744` | `SirenDetector::peek` |
| `e5a2b29` | gate: hold the taps while a siren the song does not explain plays; a late reference keeps the taps and its block is unjudged |
| `d2111c8` | state: 6 cabin siren blocks of the last 8 raise a warning |
| `719aedf` | gate: `DelayFinder`, for a song that reaches the mic later than the taps reach (the live path through the air) |
| `bd33458` | classifier: a window every 8 frames |
| `8c3fef2` | harness: `export-guest` (pinned clips for PO-Q1) |
| `2875746` to `8c4b3ec` | review round 1 (Codex): delay and double-talk tests tightened; a stereo known dead is judged at once; the window and the hint count cabin blocks only; a missing reference is never used as silence, the hold is bounded |
| `ac7555b` | harness: `report` reads the committed `results.csv` |
| `5e507f7` to `8017df4` | review round 2: no veto on the song's siren pitch (it could silence a real siren); a block the mic missed keeps the ring in time; unjudged blocks are no evidence |
| `45bd6f5` to `73bb118` | review round 3: the missed-block test bound (it failed at `8017df4`); missed blocks restart the delay traces; a late block's raw siren counts again |

The fresh run below is at `73bb118`.

## What was wrong (checked in the code first)

1. **The filter chased the siren.** On main, `src/core/nlms.cpp` adapted on every sample with step 0.6. With a siren in the mic and only the song in the reference, the filter fits part of the siren with the song's own samples and puts song back into the residual, in proportion to the siren's level. On the dev set at main, a siren alone with the stereo running (gate on) was found in 22 of 90 tune items against 36 of 90 with the gate off, and under music the gate-on hits did not rise as the siren got louder (10 of 45 at +10 dB and at -12 dB).
2. **Six in a row inside an 8-block window.** On main, `src/core/state.cpp:86-94` raised only on 6 candidate blocks in a row. Sirens under music drop out of single blocks (the guest's own decisions in `tests/host/test_state_flicker.cpp` `recorded()` show it), so one dropout pushed the warning past K = 8. The counted case-3 leads in normal were 0, 5, 5, 13 and 13 (`evidence/prereg/runs.csv`).
3. **A late reference wiped the filter.** On main, one missing reference block reset all the taps (`nlms.cpp:83-86`), and the block was judged on the raw mic, song included.
4. **The AI hint came too late.** The classifier judged a window every 16 frames (8 blocks), the first one 16 blocks into a stream, so on the counted protocol (onset at block 32) the first window holding a real share of the siren ended 8 blocks after onset; its hint could not land inside K = 8.
5. **No delay search.** The listener reads the reference 128 ms back and the filter has 256 taps (16 ms). Over the air (PO-Q1's live runs) the song reaches the mic later, so nothing was removed and the song itself raised SIREN (PO-Q1: 9 and 5 in two room runs).

The MIXED path's alignment is right: `src/mic/main.cpp:82` mixes the stereo 2 blocks + 5 ms back and `src/listener/main.cpp:54` reads it 2 blocks back through the same `refwin` rule, so the song in the mic is exactly 80 samples behind the reference, inside the taps; the delay finder finds 80 and shifts nothing.

## What changed (file:function)

- `src/core/siren.cpp` `SirenDetector::peek`, `examine`: the per-block check without recording the block.
- `src/core/nlms.cpp` `Nlms::predict` (the residual with the taps held, no state change), `Nlms::subtract(..., step)`, `Nlms::restart`.
- `src/core/nlms.cpp` `ResidualGate::process`:
  - holds the taps for 8 blocks (`kTapHoldBlocks`) when the held-taps residual shows a siren candidate whose peak is not within 90 Hz (`kExplainedHz`) of a siren-like peak in the song itself; while held the step is at most 0.05 (`kHeldStep`) and 0 when the song is 20 dB under what is left (`kHeldQuieter`);
  - a residual candidate at the song's own siren-like peak (`GateResult::explained`) is not a cabin candidate; it still counts as a raw-mic candidate (6 in a row), as main counted every residual candidate;
  - a late reference keeps the taps (history restart only) and its block is unjudged (`GateResult::judged`) within the 2-block grace;
  - `DelayFinder` compares one loudness value per 32 samples for the mic and reference. It checks 1,024 values at each lag from 0 to 1,023. It checks 32 lags per block for 32 blocks, then waits 32 blocks before the next search. The first two searches finish at input blocks 96 and 160 if no blocks are missing. The best correlation must reach 0.3 and beat every lag more than 8 values away by 0.1. The next search must agree within 2 values. The gate keeps 36 blocks of reference and feeds the filter the reference (lag - 96) samples later. It resets the taps when that moves by more than 48 samples. Missing reference blocks are marked. A block whose aligned reference touches one uses the raw mic. A block the mic missed is stored as missing so the ring keeps time.
- `src/core/state.cpp` `step`: two 32-bit masks (any siren block, cabin siren block). A warning is raised on 6 siren blocks in a row (any source, as before) or on 6 cabin siren blocks among the last 8 (`kRaiseWindowBlocks`). The hint lowers the raise only to 3 cabin siren blocks in a row. A late (unjudged) block counts the raw mic's siren as a siren block, never a cabin one; without a siren it is not a miss.
- `src/listener/main.cpp` `judge`: passes `judged`; judges a stereo known dead at once; logs "reference offset now N samples (B blocks + S samples) beyond the default" when the offset changes (a count, not a time).
- `src/classifier/main.cpp` `kWindowHopFrames` 16 to 8. The model and the int8 code are unchanged.

The fusion rule holds: the hint can only lower the DSP's threshold, only on the DSP's own cabin candidates (`tests/host/test_fusion.cpp`, unchanged, green). The audio path stays free of heap allocation (`tests/host/test_allocations.cpp`, now 200 blocks so a delay search runs); the gate's working buffers are members, not stack. Every per-block loop is bounded (the delay search does 32 lags of 1,024 values per block).

## Review (Codex, three rounds, pinned bases)

Round 1 (`2d9fb83..8c3fef2`): 9 findings, all checked against the code. Fixed: a dead stereo's blocks were skipped; raw blocks could fill the window and the hint; zeros from a missing reference were used as the song; the hold could still fit a tone; raise above 32; test gaps. Kept by design: explained candidates count as raw-mic candidates (as on main); the offset log line (once per change, like the existing state-change log). Pre-existing, not changed: `test_fusion.cpp:20` asserts that DSP-only SIREN implies AI-on SIREN, and main breaks it too (AI-on can be showing CLEARING after its own earlier warning while DSP-only raises; both are warning). Checked with a small trace at `c7c35fe`.
Round 2 (`8c3fef2..ac7555b`): a 16-block veto added in round 1 could silence a real siren (removed); a missed mic block shifted the ring (fixed); late blocks let a run join across a gap (fixed); a mixed trace (cabin, raw, miss, cabin) raises later than at `8c3fef2` because raw blocks no longer fill the cabin window: kept, it is the round-1 fix's cost.
Round 3 (`ac7555b..8017df4`): silence fed to the delay search for a missed block could move a right estimate (fixed: the traces restart); an alternating late reference could stop a sustained siren from ever making 6 in a row (fixed: the late block's raw siren counts). Three rounds is the cap; the round-3 fixes were checked by the tests below, not by a fourth review.

## Tests and evidence

The table uses the original logs in `evidence/ml/po-ml-2026-12-11/`. Paths in logs are shortened to `~`.

2026-12-14: The original double-talk test set the siren level before it delayed and reduced the song.
We now measure both signals over the same samples at the microphone.
We reran `test_double_talk` at +10, 0 and -6 dB with two siren shapes and three synthetic songs.
All 18 cases raised a warning within 8 blocks. The filter held its taps in each case.

| Claim | Red | Green |
|---|---|---|
| Original double-talk mix with the siren louder than intended | `double_talk-red.log` records 9 misses in 18 cases on main | `double_talk-green.log` records 18 hits in 18 cases |
| A delay beyond the taps is found and applied: 0 to 24,000 samples through a speaker stand-in, offset = delay - 96 (none at 0 and 80); no song warning once applied, none still showing 24 blocks later; a siren within 8 blocks; one missed mic block keeps the song removed | `delay-red.log`: the finder's result ignored, offset 0, siren late at 11,200 | `delay-green.log` (1 song warning before the offset was found, at 2,048 samples: a known limit) |
| The int8 known-answer test is exact on the host: 32 of 32 logits, 32 of 32 inputs, 3 of 3 constants, 0 allocations | (the model did not change) | `kat-host.log` |
| Every host test (12) | | `ctest.log` |
| The QNX cross-build (q++ in `qnx-dev`): all 8 processes and 18 target tests, no warning | | `qnx-build.log` (built, not run: PO-Q1) |

## Development set (what this lane was tuned on; not held-out)

`ml/sim_eval.py build dev`: sireNNet train ("tune") and val ("check") originals under our songs' train and val takes (windows-down; alarm-drop, which has a siren synth), the same item rules as the fresh set. Tuning used only this set. Every number here is optimistic for that reason. Full tables: `evidence/ml/po-ml-2026-12-11/dev-tune.md`, `dev-check.md` (base `c7c35fe`, lane `73bb118`).

Siren under windows-down, gate on, headroom, hits within 8 blocks (all ratios):

| Part | base AI off | lane AI off | base AI on | lane AI on |
|---|---|---|---|---|
| tune (45 per ratio) | 47 of 225 | 135 of 225 | 47 of 225 | 137 of 225 |
| check (37 per ratio) | 32 of 185 | 78 of 185 | 57 of 185 | 97 of 185 (3 early) |

Songs alone, gate on: 0 of 21 false alarms in each part, for base and lane.

What was tried on the dev set and dropped, so nobody repeats it: a two-filter (foreground and background) canceller (fits part of a siren in one block at step 0.6; still lost onsets on a sweeping synthetic song); taking the background's residual when it removed more; a "song accounted for" gate on cabin candidates (cut siren-alone hits below main's with the AI on); matching a residual peak against the song's last 2 s (suppressed real sirens on tonal songs); a 16-block veto on the song's own siren pitch after a reset (could silence a real siren; review round 2). A held step of 0 failed the existing synthetic gate test (a sweeping song leaks while the taps cannot follow it); 0.05 and 0.15 both passed it with mixed dev counts, and the smaller step was kept.

## Fresh held-out set (scored once)

The run pre-registered in `docs/PREREG-ML-FRESH.md`, at `73bb118`, once, on 2026-12-11. Everything is in `evidence/ml/fresh-2026-12-11/` (README, every row in `results.csv`, `report.md` recomputed from it).

Primary: siren under a song (24 songs), gate on, headroom mix, hits within 8 blocks.

| Build | AI | Hits | Early false alarms | Median lead (blocks) |
|---|---|---|---|---|
| base `c7c35fe` | off | 216 of 800 (27%, 24 to 30) | 0 | 5 |
| lane | off | 414 of 800 (52%, 48 to 55) | 0 | 5 |
| base | on | 252 of 800 (32%, 28 to 35) | 0 | 5 |
| lane | on | 426 of 800 (53%, 50 to 57) | 0 | 5 |

Songs alone, gate on (148 items of 10 s): base 0 (AI off) and 3 (AI on) with a false alarm; lane 1 and 4.

**By the pre-registered rule we may not say "better under music"**: the hits rose, but the lane's songs-alone false alarms exceed base's by one in each AI setting. What may be said: on these recordings, offline on the host, the lane warned within 8 blocks on 414 of 800 siren-under-song items against 216 for main, with one more false alarm than main on 148 song-only items.

Paired AI on against off, lane: 426 against 414 hits; base: 252 against 216. The AI adds little on top of the lane's DSP here (12 items of 800).
Gate on against off (lane, AI off): 414 against 100 hits; with the gate off, 35 early false alarms and 30 of 142 songs alone with a false alarm (the raw path is unchanged from main).
Lead time: a median of 5 blocks for every build and condition above; the window rule raises warnings that main missed, not earlier ones.
Air (the song 300 ms late, the live path): lane 53 of 160 hits against 10, but 32 early false alarms against 12 (AI off) and 7 of 24 songs alone with a false alarm at some time against 2; from block 160 on (after the delay can be found) 2 of 25 against 1. Before the delay is found the song is not removed, and the window rule then turns more song blocks into warnings than main's 6-in-a-row did. That is the open problem for the live path.

## PO-Q1's room recordings (training data, not held-out)

PO-Q1's two private room recordings (`.private/live/`, gitignored, never committed): the mic over the air, and the reference aligned offline. Used only as a check of the delay finder, so they are training data. The reference was advanced by 0, 4,800, 8,000 and 12,000 samples to stand in for an unknown over-the-air delay, and `po_sim` ran base (`c7c35fe`) and this lane (`73bb118`, AI off):
- The finder found the offset exactly every time (applied offset = advance - 96 samples; 0 at an advance of 0).
- music-red: this lane raised no warning at any advance; base raised 1 at 4,800.
- music-green (a song, then a siren, per PO-Q1): this lane (at `73bb118`) raised 1 warning, at block 389 to 391, at every advance, plus 1 more at block 79 to 80 at 8,000 and 12,000 samples, before the offset had been found; base raised 1 to 2, at blocks 238 to 507.
- With no reference at all both raised 2 (red) and 4 (green), as PO-Q1 measured.

## Trend ("getting closer", "it has passed"): not built

`trend` stays `unknown` (`src/common/statejson.h:16`). A trend claim needs a measured test on real recordings where the approach and the pass are known, and there is none: sireNNet clips are 3 s, scraped and augmented, with no geometry; the dev songs carry no siren; the only recordings with an approach or a pass ("arriving", "passing", "driving off" in the fresh set) are held-out and carry no pass time either. Building a level or pitch trend without that test would show the driver a word we cannot back. CHOSEN, for lack of labelled data; it needs recordings with a known pass time (for example a car passing a fixed recorder with a logged time) and a pre-registered test.

## Hand-off to PO-Q1 (guest)

Build the commit this note is merged at (or `lane/po-ml` HEAD) and use only that build for the runs below.
1. Cross-build in `qnx-dev` (tar-pipe the tree, `make -f Makefile.qnx`); every process links the changed core, but only `listener` (gate, state, offset log) and `classifier` (window step) behave differently. Rebuild the boot image as for any change.
2. Check the guest build first: `po_kat` must stay 32 of 32 exact; `pidin` as before.
3. For a live room run with a delayed song, start the stereo first. Wait for the listener to log `reference offset now N samples (B blocks + S samples) beyond the default` with a positive offset. Then play the siren. The listener logs changes only. If the offset stays at zero, this log cannot confirm a lock. Record that limit. A song can raise a warning before the filter removes it. Do not publish the offset as a time.
4. Counted runs: write the dated PREREG amendment first. Clips: `ml/.venv/bin/python -I ml/sim_eval.py export-guest <dir>` writes, from the fresh set, one siren segment per recording (13) after 32 blocks of silence at -15 and -21 dBFS RMS and three 40 s songs (m01, m16, n01) at -15 dBFS RMS, with `guest-clips.sha256`. Pin that file in the amendment. Suggested pairs: case 3 with each siren clip under m01 (vocal rock) and n01 (the siren-sound piece), AI on and off, gate on and off. These clips come from the fresh set, which the host run below has already scored once; say so.
5. Counted numbers come only from the guest logs; nothing in this note is a guest number.

