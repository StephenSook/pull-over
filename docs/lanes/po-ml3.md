# Lane PO-ML3: fewer false alarms on non-siren alarms

Prototype, not for real-world use. All of this lane's scoring ran on a Mac (clang, po_sim) on recorded audio; no QNX run is counted here. Counts only.

Branch `lane/po-ml3`, from main 199d12a (build 3). The protocol is `docs/PREREG.md`, section "Amendment 2026-12-12: lane PO-ML3" (committed 1336aeb, before any detector ran on the new clips), and its "Result note 2026-12-12".

The problem (from lane PO-ML2's counted runs, `evidence/prereg-2026-12-11-ml2/heldout/`): build 3
raised SIREN on non-siren alarms. On 13 new CC0 alarms (5 car alarms, 8 others) every pass raised
19 to 22 false alarms, 25 with the stereo gate off, and 4 of the 8 other alarms raised even with
the gate off and no song.

## What was tried

One change to the listener's decision rule, in the DSP only (`src/core/siren.cpp`
`SirenDetector::steady_tone()`, `src/core/state.cpp` `step()`, `src/core/tuning.hpp`): a steady
plain tone cannot start a warning. A block is plain when it is tonal, has no second harmonic, one
clean line holds at least 97% of the band's energy across at most 2.6 bins, and the band holds at
least 85% of the block's energy. When at least 5 of the newest 8 blocks are plain and within 10 Hz
of the newest plain block's pitch, and no other candidate block strays more than 31.25 Hz from it
or is fast or not tonal, the block is a steady tone. It still holds a warning that is already up.
A reversing beeper stays on one clean line; a siren sweeps or steps, and the first block off the
line can raise. The AI check is unchanged: it can still only lower the bar for a raise, never
stop one.

Unit tests (`tests/host/test_siren.cpp`, `tests/host/test_state.cpp`): a steady 1046.5 Hz beeper,
on and off and continuous, never raises with the rule and does raise without it; pure-tone wail
and yelp sirens raise on the same block with and without it; a pure hi-lo raises no later than
the block after its first step. Red on build 3's rule, green on the candidate
(`evidence/prereg-2026-12-12-ml3/unit/`).

Chosen on seen data only (`evidence/prereg-2026-12-12-ml3/dev/`): alarm false alarms 246 to 236,
siren hits 2321 to 2321, songs alone 4 to 4. It fixed two clips, both steady beepers.

## The counted test

New clips (`ml/alarms-ml3/`): 23 non-siren alarms (5 car alarms, 18 others: beepers, smoke and
fire alarms, alarm clocks and more) and 12 sirens with a labelled 3.0 s segment. All CC0 from
Freesound, never run through any detector before, pinned by SHA-256 in
`tests/target/prereg_ml3_alarms.sha256` and `prereg_ml3_sirens.sha256`. The siren segments were
labelled by eye from spectrograms (`evidence/prereg-2026-12-12-ml3/regions/`).

Host step, po_sim on both builds (`evidence/prereg-2026-12-12-ml3/host/`):

| What | Build 3 | Candidate |
|---|---|---|
| False alarms on the new alarms (138 cases) | 103 | 103 |
| Siren hits within 8 blocks (144 cases) | 60 | 60 |
| Raises on songs alone, gate on (6 cases) | 0 | 0 |

**Merge rule: FAIL.** The candidate's false alarms are not fewer. Build 3 stays the shipped
build. This is published as an honest attempt; README, JUDGES and the site are unchanged. The
candidate's code is reverted on this branch (ed55131), so merging the branch changes no detector
code. The candidate stays in history at 53af802 and 1336aeb; merge with a merge commit, not a
squash, so those commits stay reachable.

The rule fixed two seen beepers and none of the new alarms. What the traces show:

- Most raises happen with the song in the microphone or the reference off. The rule needs the
  band to hold 85% of the block's energy, which a song in the microphone prevents (seen in
  development).
- Even a pure 884 Hz alarm clock raises, on both builds. Between its beeps the microphone is
  silent, but the echo filter's residual carries a tone 49 to 57 Hz off the beep's line, so the
  newest 8 blocks never read as one steady line.

The guest step was not run. The host part already decides the merge rule, and the brief says to
stop when the host result does not beat build 3. If the counted QNX numbers are wanted, run
`python3 -I tests/target/prereg_ml3.py run` from a checkout of 4faf61e, on guest po-b. On later
commits the harness refuses, because the revert changed the code under test.

What the new clips show about build 3 (both builds score the same): 60 of 144 new siren cases
hit within 8 blocks. 5 of the 12 new sirens never hit within 8 blocks. A mechanical wind-up siren
and a British two-tone raise later. A European two-tone raises only under a song, just after 8
blocks. A distant wail and a comic siren never raise in the 3.0 s segment. These are host numbers
on 12 clips, not counted QNX runs.

A lead for a next attempt, not tried: with the stereo on and the microphone silent, the echo
filter's residual can be louder than the microphone. That tone comes from the filter, not the
cabin. A rule that such a block cannot count as a cabin candidate is a DSP-only idea. It would
need its own unit tests, new clips and a new section.

## Secondary: io-snd set 3's quiet-room false alarms

From committed logs only (`evidence/prereg-2026-12-12-ml3/snd-quiet/`). The cause is not proven.
Set 3 ran `16d1bbf`, where a residual siren block counted toward the 6 of 8 window and the AI
hint's bar whenever the stereo's reference was OK, even with no song being removed; the quiet
runs had the stereo writing a song the room never heard. Build 3 has lane PO-ML2's `d204170`,
which stops exactly that. The logs hold states, not per-block features, and the room recordings
are private, so which rule raised each of the 8 is not shown. To prove it: replay the private
recordings through `tools/po_sim` on both builds, or run new quiet runs on build 3. This lane's
change was not made for these runs; `r1` was not looked at (no fix fell out of this change).

One link, not proven: this lane's host trace shows the same kind of block on build 3. With the
stereo on and the microphone hearing no song, the echo filter's residual carried a tone the
microphone did not have, and the block counted as a candidate
(`evidence/prereg-2026-12-12-ml3/host/trace-806272-a-normal.txt`). Whether such blocks raised in
the quiet room is not shown.

## Files

- The candidate, at 53af802 and reverted by ed55131: `src/core/siren.cpp`, `siren.hpp`,
  `state.cpp`, `state.hpp`, `tuning.hpp` (the rule); `src/core/replay.cpp`,
  `src/listener/main.cpp`, `tools/po_sim.cpp`, `tools/po_tapsim.cpp` (pass the steady-tone flag
  to `step()`, one line each); `tests/host/test_siren.cpp`, `test_state.cpp`, `signals.hpp`
  (unit tests).
- `ml/alarms-ml3/`: how the new clips were found, chosen, fetched and labelled; `host_eval.py`;
  `trace_case.py`.
- `evidence/prereg-2026-12-12-ml3/`: `unit/`, `dev/`, `regions/`, `host/`, `snd-quiet/`.
- `tests/target/prereg_ml3.py`, `prereg_ml3_run.sh`, the pin files; `tests/host/test_prereg_ml3_score.py`.
- `docs/PREREG.md`, section "Amendment 2026-12-12: lane PO-ML3": the protocol, committed before
  the first counted run, and the result note.
