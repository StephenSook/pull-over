# Counted software runs on the detection lane's build (PREREG amendment of 2026-12-11, second)

Prototype, not for real-world use. QNX 8.0 in QEMU under TCG, 4 vCPU, 4 GB, on a MacBook Pro M5 Pro shared with other work. Recorded audio only (REPLAY, or MIXED when the stereo's song is added in software). Counts only; these numbers say nothing about real-time behaviour on vehicle hardware and compare QNX with nothing.

`python3 -I tests/target/prereg2.py run --out evidence/prereg-2026-12-11-ml/software` at commit f83d99c, whose `src/` is the second amendment's commit (43f19cc, with the detection lane's change, PR #43). The QNX binaries were built from f83d99c just before the runs (SHA-256 in `harness.log`); `po_kat` on the guest with this build gave 32 of 32 exact first (`../kat.log`). The same 4 conditions, 5 runs each, the same pinned clips, cases and scoring as the first set (`evidence/prereg-2026-12-11/software/`). 20 of 20 runs complete and valid. Two harness changes since the first set: the cut helper finds the stereo when the gate is off (8d2cffb), and the harness waits up to 12 s for the stereo to start (f83d99c).

## Results, beside the earlier build

Hits are raises 0 to 8 blocks after the labelled onset; leads are in blocks. "Earlier" is `evidence/prereg-2026-12-11/software/`.

| Case | `normal` | `AI-off` | `REFGATE=0` | `AI-off+REFGATE=0` |
|---|---|---|---|---|
| `c1` siren alone | 5 of 5, lead 2 (earlier 5 of 5, lead 2) | 5 of 5, lead 5 (earlier 4 of 5) | 5 of 5, lead 5 | 5 of 5, lead 5 |
| `c2` the song's own siren (false alarms) | 0 (earlier 0) | 0 (earlier 0) | 19 (earlier 15) | 17 (earlier 12) |
| `c3` song plus a real siren | 5 of 5, lead 2 (earlier lead 5) | 5 of 5, leads 4, 7, 5, 5, 5 | 0 of 5, an early raise in 5 | 0 of 5, an early raise in 4 |
| `r1` reference lost, song still in the microphone | 0 of 5, raised 10 blocks after the onset in every run; `ref=LOST` 5 of 5 | the same | 0 of 5, lead 10 in every run | the same |
| `r2` reference lost while SIREN is up | up 5 of 5; `ref=LOST` 5 of 5; drops 0; SIREN after the last block 5 of 5 | the same | up 4 of 5, every time from the song's siren 22 to 24 blocks before the onset; drops 2; SIREN after the last block 4 of 4 | up 5 of 5 (22 to 25 blocks before the onset); drops 8; SIREN after the last block 5 of 5 |
| `ca` car alarm A (false alarms) | 0 | 0 | 0 | 0 |
| `cb` car alarm B (false alarms) | 7, in 5 of 5 runs (earlier 4) | 10, in 5 of 5 runs (earlier 4) | 0 | 0 |
| late / dropped blocks | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

## What this says, failures included

- **A siren under music is raised earlier with the AI check on:** `c3` lead 2 blocks against 5 on the earlier build.
- **Reference lost with the song still in the microphone (`r1`): still a miss in every run on this build too**, raised 10 blocks after the onset, as before. The detection lane's change did not move this case.
- **Car alarm B raised more false alarms on this build:** 7 and 10 in the gate-on conditions, against 4 and 4 before, in every gate-on run. Car alarm A raised none on either build.
- **With the gate off**, the song's own siren raised more false alarms than before (19 and 17 against 15 and 12), a real siren under the song was never a hit (an early raise from the song instead), and in `r2` the warning that was up when the stereo was cut came from the song's own siren in the lead-in, not from the real siren.
- `r2` with the gate on: the warning survived the reference loss in all 10 runs, as on the earlier build.

## Notes

- `prereg2.py audit` on this folder notes 9 runs, all `r2` in a gate-off condition: after the stereo was cut in the lead-in, the song stopped being mixed in, so the listener's later lines show REPLAY. That is the case working as specified (the stereo dies, its song and its reference go together), not a defect.
- `r1`'s `ref=LOST` is not applicable with the gate off (the reference is not in use).
