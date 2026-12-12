# Counted software runs on lane PO-ML2's build (PREREG amendment of 2026-12-11, third)

Prototype, not for real-world use. QNX 8.0 in QEMU under TCG, 4 vCPU, 4 GB, on a MacBook Pro M5 Pro shared with other work. Recorded audio only (REPLAY, or MIXED when the stereo's song is added in software). Counts only; these numbers say nothing about real-time behaviour on vehicle hardware and compare QNX with nothing.

`python3 -I tests/target/prereg2.py run --out evidence/prereg-2026-12-11-ml2/software --amendment docs/PREREG-AMENDMENT-2026-12-11-ml2.md` at commit 93d69a9, the commit of `docs/PREREG-AMENDMENT-2026-12-11-ml2.md`. The QNX binaries were built from it just before the runs (SHA-256 in `harness.log`). The same 4 conditions, 5 runs each, the same pinned clips, cases and scoring as the two earlier sets, with the stricter validity rules the amendment names. 20 of 20 runs complete and valid, no `err` case, harness exit 0.

A first start of this set stopped before any run (the push of a binary to the guest failed, see `docs/lanes/po-ml2.md`, "Process notes"); it wrote nothing here.

## Results, beside the two earlier builds

Hits are raises 0 to 8 blocks after the labelled onset; leads are in blocks. "First" is `evidence/prereg-2026-12-11/software/` (main's build), "ML" is `evidence/prereg-2026-12-11-ml/software/` (lane PO-ML's build).

| Case | `normal` | `AI-off` | `REFGATE=0` | `AI-off+REFGATE=0` |
|---|---|---|---|---|
| `c1` siren alone | 5 of 5, lead 5 (first and ML: lead 2) | 5 of 5, lead 5 (first 4 of 5, ML 5 of 5) | 5 of 5, lead 5 | 5 of 5, lead 5 |
| `c2` the song's own siren (false alarms) | 0 (first 0, ML 0) | 0 (first 0, ML 0) | 17 (first 15, ML 19) | 17 (first 12, ML 17) |
| `c3` song plus a real siren | 5 of 5, lead 2 (first lead 5, ML lead 2) | 5 of 5, leads 6, 5, 5, 6, 6 | 0 of 5, an early raise in 5 | 0 of 5, an early raise in 4 |
| `r1` reference lost, song still in the microphone | 0 of 5, raised 10 blocks after the onset in every run; `ref=LOST` 5 of 5 | the same | 0 of 5, lead 10 in every run | the same |
| `r2` reference lost while SIREN is up | up 5 of 5; `ref=LOST` 5 of 5; drops 0; SIREN after the last block 5 of 5 | the same | up 5 of 5, every time from the song's siren 21 to 25 blocks before the onset; drops 4; SIREN after the last block 5 of 5 | up 5 of 5 (24 to 25 blocks before the onset); drops 8; SIREN after the last block 5 of 5 |
| `ca` car alarm A, seen (false alarms) | 0 | 0 | 0 | 0 |
| `cb` car alarm B, seen (false alarms) | 0 (first 4, ML 7) | 0 (first 4, ML 10) | 0 | 0 |
| late / dropped blocks | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

## What this says, failures included

- **Car alarm B raised no false alarm with the gate on**, against 4 and 4 on main's build and 7 and 10 on lane PO-ML's. It is a seen clip: this lane's problem was found on it, so this is not the held-out result. The held-out alarms are in `../heldout/`.
- **`c1` with AI on is raised 5 blocks after the onset, not 2.** Pre-registered: the AI check's lower bar now needs the song measured as removed, and in `c1` no song is heard. Still a hit under K = 8.
- **`r1` is still a miss in every run**, raised 10 blocks after the onset, as pre-registered. This lane does not fix it (`docs/lanes/po-ml2.md`, section 3).
- **`c3` with AI on keeps lane PO-ML's lead of 2 blocks.**
- **With the gate off** the build behaves as before: the song's own siren raises false alarms (17 and 17), a real siren under the song is never a hit, and in `r2` the warning that was up came from the song's own siren in the lead-in. The gate-off conditions do not use this lane's change.
- AI on against AI off: no difference in false alarms; `c3` is raised earlier with AI on (lead 2 against 5 to 6). No claim is made that the AI check helps beyond these counts.

## Notes

- `audit.txt` (`prereg2.py audit` on this folder) notes 10 runs, all `r2` in a gate-off condition: after the stereo was cut in the lead-in, the song stopped being mixed in, so the listener's later lines show REPLAY. That is the case working as specified, as in the ML set.
- `r1`'s `ref=LOST` is not applicable with the gate off (the reference is not in use).
