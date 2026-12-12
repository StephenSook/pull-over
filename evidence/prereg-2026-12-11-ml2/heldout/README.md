# Counted held-out negatives on lane PO-ML2's build (PREREG amendment of 2026-12-11, third)

Prototype, not for real-world use. QNX 8.0 in QEMU under TCG, 4 vCPU, 4 GB, on a MacBook Pro M5 Pro shared with other work. Recorded audio only (REPLAY, or MIXED when the stereo's song is added in software). Counts only.

`python3 -I tests/target/prereg_ml2.py run --out evidence/prereg-2026-12-11-ml2/heldout` at commit 26f8e74 (a docs-only commit after the amendment's 93d69a9; `src/` is the same, and every binary's SHA-256 in `harness.log` matches the software set's). 13 fresh CC0 non-siren alarms (5 car, 8 other), never run through any detector before, pinned in `tests/target/prereg_ml2_clips.sha256`. Each pass plays each alarm twice: `a`, the stereo plays our song but the clip has no song (the speaker is quiet while the stereo writes); `b`, the clip with the stereo's song mixed in. Passes: `normal` 3 times, then `AI-off`, then `REFGATE=0` (the gate off). Every raise is a false alarm. 130 of 130 planned cases scored and valid, harness exit 0. `prereg_ml2.py rescore` on this folder gives `summary.txt` again.

## Result: FAIL

The pre-registered pass was no raise on any held-out clip. Every pass raised.

| Pass | `a` car (5 clips) | `a` other (8) | `b` car (5) | `b` other (8) | All |
|---|---|---|---|---|---|
| `normal` 1 | 2, in 2 clips | 5, in 5 | 4, in 2 | 8, in 7 | 19 |
| `normal` 2 | 2, in 2 | 5, in 5 | 4, in 3 | 10, in 7 | 21 |
| `normal` 3 | 4, in 2 | 5, in 5 | 5, in 2 | 8, in 7 | 22 |
| `AI-off` | 2, in 2 | 6, in 6 | 4, in 2 | 7, in 7 | 19 |
| `REFGATE=0` (gate off) | 1, in 1 | 4, in 4 | 11, in 5 | 9, in 7 | 25 |

Per clip (false alarms in `normal` 1, 2, 3, `AI-off`, `REFGATE=0`):

| Clip | `a` | `b` |
|---|---|---|
| car 165257 | 1 1 1 1 1 | 1 2 2 1 1 |
| car 488549 | 0 0 0 0 0 | 0 1 0 0 1 |
| car 534976 | 0 0 0 0 0 | 0 0 0 0 1 |
| car 575557 | 1 1 3 1 0 | 3 1 3 3 6 |
| car 807730 | 0 0 0 0 0 | 0 0 0 0 2 |
| other 207750 | 0 0 0 1 0 | 2 0 1 1 1 |
| other 209523 | 1 1 1 1 1 | 1 1 1 1 0 |
| other 369880 | 1 1 1 1 0 | 1 1 1 1 2 |
| other 434055 | 1 1 1 1 1 | 1 2 1 1 1 |
| other 675682 | 0 0 0 0 0 | 1 3 2 1 2 |
| other 680073 | 0 0 0 0 0 | 0 1 0 0 1 |
| other 878172 | 1 1 1 1 1 | 1 1 1 1 1 |
| other 882933 | 1 1 1 1 1 | 1 1 1 1 1 |

## What this says, failures included

- **This build does not stop non-siren alarms from raising.** Most of the 8 other alarms raise in almost every pass, with the gate on or off, and with or without the song. Four of them (209523, 434055, 878172, 882933) raise even with the gate off and no song in the microphone (`a`, `REFGATE=0`): there the siren detector itself takes them for sirens, and this lane's change (when the window and the AI hint may count) cannot touch that.
- **With the song mixed in (`b`), the gate lowers the car-alarm false alarms**: 4 to 5 per pass against 11 with the gate off (575557: 1 to 3 against 6; 807730 and 534976: 0 against 2 and 1). That is the mechanism this lane added, working on unseen clips, but not to zero.
- **With the song in the reference only (`a`), the gate on raised slightly more than the gate off**: car 2 to 4 against 1 (575557 raises with the gate on and not off), other 5 against 4 (369880). This is the situation of the open review finding on the filter's step (a reference the microphone does not hear; `evidence/ml2-dev/README.md`, "Review round 5"). Whether that defect causes these raises is not established.
- **The dev set was too kind.** On dev the gate-on other alarms raised 3 warnings in 2 of 8 items per situation (`evidence/ml2-dev/final-r6.txt`); here 5 in 5 of 8 and 8 to 10 in 7 of 8.
- **AI on against AI off: null.** 19, 21 and 22 against 19. No claim is made that the AI check helps.
- There is no main-build pass on these clips (the amendment planned this build only); the `REFGATE=0` pass is the gate-off comparison on the same build.
