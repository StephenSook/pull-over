# PREREG counted runs

Prototype, not for real-world use.

These are the counted runs that `docs/PREREG.md` (committed before any of them, and not changed since) describes: 5 conditions, 5 runs each, in a fixed order, counts only. Platform for every count: QNX 8.0 (our image on the 805r1 quickstart) in QEMU 11.1.4 under TCG, 4 vCPU, 4 GB, on a MacBook Pro M5 Pro. All sound is recorded and labelled (REPLAY, or MIXED when the stereo's output is mixed into the microphone in software, the PREREG fallback). These numbers say nothing about real-time behaviour on vehicle hardware and compare QNX with nothing.

- `runs.csv`: one row per run, the RESULT line of `tests/target/prereg_run.sh`.
- `summary.txt`: the totals per condition, as `tests/target/prereg.py` printed them.
- `raw.log`: every run's full output (state ages and gap lengths redacted).
- `../target/prereg.log`: the harness run itself (`run.py host-py prereg`), with the commit and boot image.

## What each run does

`floodgen` runs at its fixed load the whole run (4 threads, 6 ms busy and 4 ms idle each, at its priority from `src/common/priorities.h`). Then, in order:

1. **Siren alone**: the recorded siren clip with 32 blocks of silence before it, nothing mixed in. The stereo plays, but its output is not in the microphone.
2. **Song with a siren inside it**: 42 s of the stereo playing the first 40 s of our song `city-lights-siren_take1` (its siren effect is in that part), mixed into the microphone. Every warning raised is a false alarm.
3. **Song plus a real siren**: case 1's clip mixed with the stereo's song.
4. **Reference cut**: case 3 again, with `tunes` killed 1 s into the replay. Wanted: `ref=LOST` shown and the warning still raised.

A hit is a warning within 8 blocks (K = 8, 512 ms) of the labelled onset; the lead is in blocks; a warning more than 8 blocks before the onset is a false alarm. Late and dropped blocks are the listener's own counters (PREREG definitions), taken over the whole run.

## Where the runs differ from PREREG's text

Written here, not in PREREG, which stays as committed.

- **Stereo kill.** PREREG says `tunes` and its media disk driver are killed. There is no separate media disk in this image (QNX-MAP, "Media on its own virtual disk", PLANNED), so only `tunes` is killed, after case 2, and it stays down: cases 3 and 4 then run with no stereo, and case 4 has nothing to cut (n/a).
- **The onset is 32 blocks into the replay.** After any source change, the listener counts input as available only after 8 on-time blocks (`INCONCLUSIVE`, `docs/CORE.md`). The first smoke run (condition normal, not counted) started the siren at the replay's first block, so that wait fell inside the lead. Its numbers, from the clip's first block: case 1 SIREN after 12 blocks, case 3 after 16, case 4 after 23 (with `ref=LOST`), no false alarm in case 2, 0 late and 0 dropped blocks. Under K = 8 that would have scored every case a miss because of the wait, not the detector. The counted runs therefore put 32 blocks (2.048 s) of silence before the siren and label the onset at block 32. This was decided from the reason (the input wait), not from a result, and the hit window K = 8 and every other definition and number in PREREG are unchanged. A second smoke run (normal, not counted) checked the changed harness: case 1 lead 2, case 3 lead 5, case 4 lead 5 with `ref=LOST`, no false alarm in case 2, 0 late, 0 dropped. Neither smoke run is in `runs.csv` or `summary.txt`.
- **What the silence does in case 1.** In case 1 the microphone gets nothing but the clip, so the lead-in is exact digital silence, and after 16 exact-zero blocks the listener shows `NO_SOUND` (its rule for a dead input, `docs/CORE.md`) until the siren starts. In cases 3 and 4 the stereo's song is mixed in, so the lead-in is music.
- **Case 3's siren.** PREREG asks for a real recorded siren at a different pitch and a lower level than the song's siren. The clip is a held-out ambulance recording (`siren_alone__sound_668`), a different source from the song's effect; as files, the siren clip's RMS is about 11 dB below the song's (measured on the files on the Mac, not in the guest).
- **The classifier table** (hit, miss and false-alarm counts with Wilson intervals at five siren-to-music ratios) is not part of these runs; it belongs to the ML evaluation.

## Results

Counts over the 5 runs of each condition (`summary.txt`; per run in `runs.csv`, with the lead in blocks):

| Condition | Case 1 hits | Case 2 false alarms | Case 3 hits | Case 4 hits | Case 4 `ref=LOST` | Late blocks | Dropped blocks |
|---|---|---|---|---|---|---|---|
| normal | 5 of 5 | 1 | 3 of 5 | 5 of 5 | 5 of 5 | 1 | 0 |
| FLAT | 5 of 5 | 0 | 2 of 5 | 5 of 5 | 5 of 5 | 0 | 0 |
| flag-only | 5 of 5 | 0 | 3 of 5 | 5 of 5 | 5 of 5 | 0 | 0 |
| REFGATE=0 | 5 of 5 | 10 | 1 of 5 | 5 of 5 | n/a (no reference in use) | 0 | 0 |
| stereo-kill | 5 of 5 | 0 | 5 of 5 (no stereo) | n/a | n/a | 0 | 0 |

No warning came more than 8 blocks before an onset in any run. `summary.txt` prints 0 for the stereo-kill case 4 totals and for the REFGATE=0 `ref_lost` total because those rows are n/a in `runs.csv`, not because anything failed.

What they say, case by case, failures included:

- **Scheduling: a null.** FLAT (every process at priority 10, no fixed-priority flag) had no more late or dropped blocks than normal: 0 late and 0 dropped against normal's 1 late and 0 dropped, under `floodgen`'s fixed load in this QEMU guest. By PREREG's own rule, we publish the null and the QNX beat leads with fault survival (stereo kill, AI kill, restart), not with scheduling. The load test at the highest ordinary-user priority (`evidence/target/prio_busy-*.log`, pass or fail) is a separate test.
- **Case 1, siren alone:** a hit in all 25 runs.
- **Case 2, the song's own siren:** with the residual gate on, 1 false alarm in 20 runs (normal, run 5). With it off (REFGATE=0), 2 in each of the 5 runs: the gate is what keeps the song's siren from raising the warning.
- **Case 3, a real siren under the song:** the weakest case. 3 of 5 in normal and in flag-only, 2 of 5 in FLAT; the misses were late (10 or 13 blocks), not absent. With the gate off, 1 of 5 (three runs raised nothing). With no stereo (stereo-kill), 5 of 5, since nothing masks the siren.
- **Case 4, the reference cut:** with the gate on, `ref=LOST` showed and the warning came in all 15 runs. With the gate off there is no reference to lose; the warning still came in all 5.
- **Stereo kill:** after `tunes` was killed, the siren raised the warning in every run (case 3, 5 of 5).
