# Counted live runs on lane PO-ML2's build (PREREG amendment of 2026-12-11, third)

Prototype, not for real-world use. QNX 8.0 in QEMU under TCG, 4 vCPU, 4 GB, on a MacBook Pro M5 Pro shared with other work. The Mac's own speaker and microphone through the air, LIVE through the Rust gate; one room, one Mac. Counts only.

`python3 -I tests/target/live_counted.py --amendment docs/PREREG-AMENDMENT-2026-12-11-ml2.md --out evidence/prereg-2026-12-11-ml2/live --lock <lock folder>` at commit 1102581 (an evidence-only commit after the amendment's 93d69a9; `src/` is the same). The stack ran from `/tmp/po/bin` with this build; each program's path and SHA-256 are in `live-header.txt` and match the software and held-out sets. 5 room runs, then 5 music runs, each with 20 s of listening and 3 siren plays. 10 of 10 runs valid, harness exit 0. The harness took the shared audio lock for the runs, then muted the speaker and gave the lock back. `live_counted.py rescore` on this folder gives `live-summary.txt` again.

## Results, beside the two earlier builds

| Set | This build | Main's build (`evidence/prereg-2026-12-11/live/`) | Lane PO-ML's build (`evidence/prereg-2026-12-11-ml/live/`) |
|---|---|---|---|
| Room: false alarms while no siren played | 0, in 0 of 5 runs | 12, in 5 of 5 | 5, in 3 of 5 |
| Room: siren raised while it played | 5 of 5 | 5 of 5 | 4 of 5 |
| Music: false alarms while no siren played | 3, one in each of 3 of 5 runs | 24, in 5 of 5 | 24, in 5 of 5 |
| Music: siren raised while it played | 5 of 5 | 5 of 5 | 5 of 5 |
| NO_SOUND after the input stops | 10 of 10 | 10 of 10 | 10 of 10 |
| Late / dropped blocks | 0 / 0 | 0 / 0 | 0 / 0 |

## What this says, failures included

- **Music runs: 3 false alarms in 5 runs, against 24 on both earlier builds.** Not zero: runs 1, 2 and 5 each raised one SIREN in the 20 s with no siren played. Two things changed at once and these runs cannot separate them, as the amendment says: the rig (the sink now plays the song 0.17 s after the stereo's reference, not 4.26 s) and the build. Every music run's sink recording had the song from its first seconds to the end of the siren plays (checked in each log).
- **Room runs: 0 false alarms, against 12 and 5.** The amendment expected no change here (no song in the room, the reference shown LOST, so this lane's change is not in play). The drop is not explained by anything this lane changed; room sound differs from night to night, and five runs cannot tell. It is published as it came, not claimed.
- The siren was raised in all 10 runs.
- This is one room and one Mac speaker, at one volume, recorded at night. It says nothing about a car.
- The sink logs print the local path of each private recording (as in the earlier batches); the recordings themselves stay in `.private/live/` and are not published.
