# Counted software runs under the PREREG amendment of 2026-12-11 (build before the detection lane)

Prototype, not for real-world use. QNX 8.0 in QEMU under TCG, 4 vCPU, 4 GB, on a MacBook Pro M5 Pro shared with other work. Recorded audio only (REPLAY, or MIXED when the stereo's song is added in software). Counts only; these numbers say nothing about real-time behaviour on vehicle hardware and compare QNX with nothing.

`python3 -I tests/target/prereg2.py run --out evidence/prereg-2026-12-11/software` at commit 2e6a68a, after `docs/PREREG-AMENDMENT-2026-12-11.md` was committed (82c8a2c). The QNX binaries were built from 2e6a68a just before the runs; their SHA-256, the scripts' and the clips' are in `harness.log`. 4 conditions, 5 runs each, 20 of 20 runs complete and valid.

- `raw.log`: every run's raw records (the listener's state changes with block seq, times stripped; each case's replay; the cut helper's trace).
- `runs.csv`: one row per run, scored by `prereg2.py` `score()`. `summary.txt`: totals per condition.
- `prereg2.py audit` on this folder: every case's listener lines show the source the case needs and the AI check in the condition's state (0 runs with a note).

## Results

Hits are raises 0 to 8 blocks after the labelled onset; leads are in blocks.

| Case | `normal` | `AI-off` | `REFGATE=0` | `AI-off+REFGATE=0` |
|---|---|---|---|---|
| `c1` siren alone | 5 of 5, lead 2 | 4 of 5, leads 5, 5, 5, 16, 5 | 5 of 5, lead 5 | 5 of 5, lead 5 |
| `c2` the song's own siren (false alarms) | 0 | 0 | 15 | 12 |
| `c3` song plus a real siren | 5 of 5, lead 5 | 5 of 5, lead 5 | 0 of 4 (1 err), 1 early raise | 0 of 5 |
| `r1` reference lost, song still in the microphone | 0 of 5: raised 10 blocks after the onset in every run; `ref=LOST` 5 of 5 | 0 of 5, the same | err 5 (see below) | err 5 |
| `r2` reference lost while SIREN is up | up before the cut 5 of 5; `ref=LOST` 5 of 5; drops 0; SIREN after the last block 5 of 5 | the same | no SIREN inside the clip in 5 of 5 | the same |
| `ca` car alarm A (false alarms) | 0 | 0 | 0 | 0 |
| `cb` car alarm B (false alarms) | 4 (one in each of 4 runs) | 4 (one in each of 4 runs) | 0 | 0 |
| late / dropped blocks | 0 / 0 | 0 / 0 | 28 / 0 | 0 / 0 |

## What this says, failures included

- **Reference lost while the song keeps coming (`r1`): a miss under the counted rule in every run.** The warning came, but 10 blocks after the onset, 2 blocks outside K = 8. The first counted runs' case 4 (5 of 5) was, in effect, siren alone (`docs/PREREG-AMENDMENT-2026-12-11.md`); with the song still in the microphone this build is late.
- **A warning already up survives the reference loss (`r2`):** in all 10 gate-on runs SIREN was up before the stereo was killed, `ref=LOST` was shown after, the warning never dropped, and it was SIREN after the clip's last block.
- **The stereo gate matters:** with it off, the song's own siren raised 15 and 12 false alarms and a real siren under the song was missed in every valid run (`c3`), and in `r2` no SIREN came at all.
- **The AI check:** on siren alone it raised 3 blocks earlier (lead 2 against 5) and its absence cost one miss (lead 16); on the song plus a siren (`c3`) and `r1` it changed nothing here.
- **Car alarm B raised a false alarm in 4 of 5 runs with the gate on**, AI on and off; none with the gate off. Car alarm A raised none.

## err rows and harness notes

- `r1` in both gate-off conditions (10 runs) is `err`: the cut helper took the stereo's pid from `pullctl status`, which reports none when the gate is off, so the stereo was never cut and the case's input did not happen as specified. The replays ran; outside the counted rule, their first raise came 10 blocks after the onset in all 10, as with the gate on. The helper was fixed after this set (8d2cffb).
- `c3` in `REFGATE=0` run 3 is `err`: the stereo's start line had not appeared within the fixed 3 s on a loaded Mac (that run has 24 of the condition's 28 late blocks). The harness now waits up to 12 s (f83d99c).
- Hits here come from the listener's own logged transitions; the first counted runs (`evidence/prereg/`) used pullctl's sampled event lines and a stereo that kept playing between cases, so leads are compared within this set only.
