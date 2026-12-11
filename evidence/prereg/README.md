# PREREG counted runs

Prototype, not for real-world use.

These are the counted runs that `docs/PREREG.md` (committed before any of them, and not changed since) describes: 5 conditions, 5 runs each, in a fixed order, counts only. Platform for every count: QNX 8.0 in QEMU 11.1.4 under TCG, 4 vCPU, 4 GB, on a MacBook Pro M5 Pro. The 25 counted runs used our custom boot image, `ifs-po.bin`, identified by its SHA-256 in `evidence/target/prereg.log`. All sound is recorded and labelled (REPLAY, or MIXED when the stereo's output is mixed into the microphone in software, the PREREG fallback). These numbers say nothing about real-time behaviour on vehicle hardware and compare QNX with nothing.

- `runs.csv`: one row per run, the RESULT line of `tests/target/prereg_run.sh`.
- `summary.txt`: the totals per condition, as `tests/target/prereg.py` printed them.
- `raw.log`: the harness's filtered output for each run (some watch lines are filtered out by the harness, and state ages and gap lengths are redacted).
- `../target/prereg.log`: the harness run itself (`run.py host-py prereg`), with the commit and boot image.

## What each run does

`floodgen` runs at its fixed load the whole run (4 threads, at its priority from `src/common/priorities.h`, or 10 under FLAT). Then, in order:

1. **Siren alone**: the recorded siren clip with 32 blocks of silence before it, nothing mixed in. The stereo plays, but its output is not in the microphone.
2. **Song with a siren inside it**: 42 s of the stereo playing the first 40 s of our song `city-lights-siren_take1` (its siren effect is in that part), mixed into the microphone. Every warning raised is a false alarm.
3. **Song plus a real siren**: case 1's clip mixed with the stereo's song.
4. **Reference cut**: case 3 again, with the stereo's process (`tunes`) killed with `-9`, scheduled during the replay's lead-in, before the labelled siren onset. Wanted: `ref=LOST` shown and the warning still raised.

A hit is a warning within 8 blocks (K = 8) of the labelled onset. A warning more than 8 blocks before the onset is a false alarm. Late and dropped blocks are the listener's own counters (PREREG definitions), taken over the whole run. This page reports hits, misses, false alarms and the late and dropped counters as test outcomes.

## Where the runs differ from PREREG's text

Written here, not in PREREG, which stays as committed.

- **Stereo kill.** PREREG says `tunes` and its media disk driver are killed. There is no separate media disk in this image (QNX-MAP, "Media on its own virtual disk", PLANNED), so only `tunes` is killed, after case 2, and it stays down: cases 3 and 4 then run with no stereo, and case 4 has nothing to cut (n/a).
- **The onset is 32 blocks into the replay.** After any source change, the listener counts input as available only after 8 on-time blocks (`INCONCLUSIVE`, `docs/CORE.md`). The first smoke run (condition normal, not counted) started the siren at the replay's first block, so that wait fell inside the hit window, and under K = 8 it would have scored the cases as misses because of the wait, not the detector. The onset rule was adjusted after that smoke run and before the counted runs: 32 blocks of silence before the siren, with the onset labelled at block 32. The hit window K = 8 and every other definition in PREREG are unchanged. A second smoke run (normal, not counted) checked the changed harness. Neither smoke run is in `runs.csv` or `summary.txt`, and their raw output is not committed.
- **What the silence does in case 1.** In case 1 the microphone gets nothing but the clip, so the lead-in is exact digital silence, and after 16 exact-zero blocks the listener shows `NO_SOUND` (its rule for a dead input, `docs/CORE.md`) until the siren starts. In cases 3 and 4 the stereo's song is mixed in, so the lead-in is music.
- **Case 3's siren.** PREREG asks for a real recorded siren at a different pitch and a lower level than the song's siren. Case 3 used a different recorded siren source, a held-out police siren recording (`siren_alone__sound_668`, from `data/clean/sirennet/police/sound_668.wav`, `ml/heldout.sha256`). No committed measurement establishes its pitch or level relative to the song's siren.
- **The classifier table** (hit, miss and false-alarm counts with Wilson intervals at five siren-to-music ratios) is not part of these runs. Classifier-only evaluation is reported separately, in the ML evaluation.

## Results

Counts over the 5 runs of each condition (`summary.txt`, and per run in `runs.csv`):

| Condition | Case 1 hits | Case 2 false alarms | Case 3 hits | Case 4 hits | Case 4 `ref=LOST` | Late blocks | Dropped blocks |
|---|---|---|---|---|---|---|---|
| normal | 5 of 5 | 1 | 3 of 5 | 5 of 5 | 5 of 5 | 1 | 0 |
| FLAT | 5 of 5 | 0 | 2 of 5 | 5 of 5 | 5 of 5 | 0 | 0 |
| flag-only | 5 of 5 | 0 | 3 of 5 | 5 of 5 | 5 of 5 | 0 | 0 |
| REFGATE=0 | 5 of 5 | 10 | 1 of 5 | 5 of 5 | n/a (no reference in use) | 0 | 0 |
| stereo-kill | 5 of 5 | 0 | 5 of 5 (no stereo) | n/a | n/a | 0 | 0 |

No warning came more than 8 blocks before an onset in any run. `summary.txt` prints 0 for the stereo-kill case 4 totals and for the REFGATE=0 `ref_lost` total because those rows are n/a in `runs.csv`, not because anything failed.

What they say, case by case, failures included:

- **Scheduling: a null.** FLAT (the PREREG harness processes, `floodgen` included, at priority 10, and no fixed-priority flag on the listener's and the state service's channels) had no more late or dropped blocks than normal: 0 late and 0 dropped against normal's 1 late and 0 dropped, under `floodgen`'s fixed load in this QEMU guest. By PREREG's own rule, we publish the null and the QNX beat leads with fault survival (stereo kill, AI kill, restart), not with scheduling. The load test at the highest ordinary-user priority (`evidence/target/prio_busy-*.log`, pass or fail) is a separate test.
- **Case 1, siren alone:** a hit in all 25 runs.
- **Case 2, the song's own siren:** with the residual gate on, 1 false alarm in 20 runs (normal, run 5). With it off (REFGATE=0), 10 false alarms over the 5 runs. For this song, the gate reduced the false alarms.
- **Case 3, a real siren under the song:** the weakest case. 3 of 5 in normal and in flag-only, 2 of 5 in FLAT. In those misses the warning came after the 8-block window. With the gate off, 1 of 5 (three runs raised nothing). With no stereo (stereo-kill), 5 of 5, with no song mixed in.
- **Case 4, the reference cut:** the harness checked for a hit and for a `ref=LOST` line anywhere in the replay's log. With the gate on, both were recorded in all 15 runs. It did not check that a warning already up survived the cut, since the kill was scheduled before the onset. With the gate off there is no reference to lose, and the warning still came in all 5.
- **Stereo kill:** after `tunes` was killed, the siren raised the warning in every run (case 3, 5 of 5).
