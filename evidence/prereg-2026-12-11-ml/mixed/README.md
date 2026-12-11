# Counted MIXED-path set on the detection lane's fresh clips (PREREG amendment of 2026-12-11, second)

Prototype, not for real-world use. QNX 8.0 in QEMU under TCG, 4 vCPU, 4 GB, on a MacBook Pro M5 Pro shared with other work. Recorded audio only: each siren clip is replayed and the stereo's song is added in software (MIXED). Counts only; these numbers say nothing about real-time behaviour on vehicle hardware and compare QNX with nothing.

`python3 -I tests/target/prereg_ml.py run` at commit f1f2c92 (its `src/` is the second amendment's, 43f19cc). Before any pass the harness ran `po_kat` on the guest with this build: 32 of 32 exact (`kat.log`). Clips: the detection lane's fresh held-out set (`ml/fresh/`), exported by `ml/sim_eval.py export-guest`, pinned in `tests/target/prereg_ml_clips.sha256`, played from a new guest folder per build. These clips were scored once before, on the host, by the detection lane (`evidence/ml/fresh-2026-12-11/`): held out from tuning, not unseen.

One pass per condition. In each pass: 13 siren segments at -15 and -21 dBFS RMS, each under the song `m01` (vocal rock) and under `n01` (a piece made of siren-like sounds), the stereo restarted on the song before every clip; then each song alone (`m01`, `m16`, `n01`) mixed in for 40 s. 220 cases planned, 220 scored, 220 valid; no gap in the listener's lines (`TR_GAP` 0).

- `raw.log`: each pass's raw records. `runs.csv`: one row per case. `summary.txt`: totals and every lead. `harness.log`: binaries, clips, header.

## Results

Hits are raises 0 to 8 blocks after the onset, out of 13 clips per cell.

| Condition | `m01` -15 dBFS | `m01` -21 dBFS | `n01` -15 dBFS | `n01` -21 dBFS | All 52 | Raises with a song alone (40 s each) |
|---|---|---|---|---|---|---|
| `normal` | 7 | 8 | 8 | 9 | 32 | `m01` 0, `m16` 0, `n01` 0 |
| `AI-off` | 8 | 8 | 8 | 7 | 31 | 0, 0, 0 |
| `REFGATE=0` | 3 | 0 | 1 (9 clips with an early raise) | 0 (13 with an early raise) | 4 | 2, 0, 3 |
| `AI-off+REFGATE=0` | 3 | 0 | 2 (9 with an early raise) | 0 (13 with an early raise) | 5 | 2, 0, 3 |

## What this says, failures included

- **A siren under music on this build: 32 of 52 clips raised within 8 blocks with the gate and the AI check on (62%).** Most misses were late, not silent: in `normal`, 13 of the 20 misses raised 10 to 31 blocks after the onset (every lead is in `summary.txt`), and one segment (`s06`) never raised under either song at either level in any gate-on condition.
- **The AI check added nothing measurable here:** 32 hits on against 31 off, on the same clips.
- **The stereo gate is what makes this work:** with it off, 4 and 5 of 52; the songs raised false alarms on their own (`m01` 2, `n01` 3 in 40 s); and under `n01` the song's own siren-like sounds raised SIREN before the onset in 22 of 26 clips.
- **No false alarm from any song alone with the gate on**, in either AI condition, including `n01`.
- A quieter siren (-21 dBFS) did not do worse than -15 dBFS here (in `normal`, 17 against 15 hits; in `AI-off`, 15 against 16); with 13 clips per cell that difference is noise, not a finding.
