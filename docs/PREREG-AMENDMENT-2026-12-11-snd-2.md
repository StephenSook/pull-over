# PREREG amendment, 2026-12-11 (io-snd, second)

Prototype, not for real-world use.

This changes the io-snd live condition of `docs/PREREG-AMENDMENT-2026-12-11-snd.md` before any of its counted runs. That file and the earlier PREREG texts stay as they are; where this file differs, this file holds. It is committed before the counted runs; `git log` shows the order.

## Why

A review of the io-snd work (Codex, before the counted runs) found three faults on the live path and several in the harness. They are fixed first, so the counted runs test the fixed code with the stricter checks.

## Changes to the code under test

- **Fresh input only.** After the Mac side is gone, QEMU v11.1.4 hands the guest its last 480-sample input buffer again and again. mic now drops captured input that repeats itself exactly (`src/common/repeat.h`, a run of 512 samples or more that each equal the sample one fixed lag earlier), and after such a stretch it waits for 2048 fresh samples in a row before it makes blocks again. With no blocks the listener says NO SOUND.
- **Refusal before the switch.** `pullctl source snd` is answered only after mic has loaded libasound and opened the device once. A refusal returns the real error (ENOENT without libasound, ENODEV without io-snd, the device's own error otherwise) and the current source keeps running.
- **No `--mix` with snd.** It is refused (EINVAL): the reference would keep blocks coming after the capture stops.
- Capture opens non-blocking; playback writes the whole block; only an overrun, underrun or suspend is counted and recovered. A tunes playback thread that fails to start is logged as an error.

The default path (the Rust gate) is not changed.

## Changes to the harness (`tests/target/live_snd.py`)

New checks that make a run **invalid** when they fail (added to the list in the first amendment):

- No gap in the state stream longer than 3 s while listening (pass or fail only).
- Kind music: exactly one new tunes process was started for this run, it logged `snd plughw:0,0 open`, it still runs at the end of the window, and the card's output grew during the window (the Mac side's byte count).
- The audio guard fails closed: a `pmset` failure, an answer it cannot read, or a watcher that stopped counts as another app playing audio.

The **input loss** outcome is stricter: after SLM restarts io-snd, the stream must come back LIVE and stay LIVE with no NO_SOUND for 10 s, and SLM must list po-io-snd ACTIVE.

Also: logs and stream files are written once, as new files (a tag that already has a log is refused before anything runs). A run that cannot take the Mac audio lock changes nothing: the speaker and mic's source are put back only by the run that changed them. An earlier run's private recordings with the same tag are removed only after the audio check and the lock have passed.

## Operator override for one muted tab

macOS shows Google Chrome (pid 694) holding a "Playing audio" assertion while every check is due. The operator, Stephen, confirmed the tab is muted (2026-12-11). (On 2026-12-13 a quoted chat message in this sentence was replaced by this summary. Nothing else here changed.) The harness gets one narrow override for it:

- `--allow-audio-pid 694 --allow-reason "Chrome tab muted by the operator, Stephen, 2026-12-11"`.
- Only that pid passes, and only under the app name it held at the start of the run. Any other app, or Chrome under a new pid, still stops the run before it starts and fails it during the run.
- Every run that uses it writes the override and its reason into its log, and `evidence/io-snd-live/README.md` lists it.

If the muted tab did reach the room, the quiet runs' false-alarm counts would show it: they are published as they are, whatever the cause.

## What does not change

The run kinds, their order and names, the windows, the siren clip, the song, what is counted, the pass rules, the replacement-run limit and the totals. Counts only, no timings (QNX licence 4.6(i)).

## Before this amendment

Written here so nothing is hidden. Before this file was committed, on guest `po-snd`, none of it counted and none of it used the speaker or the microphone:

- Planted loss and refusal tests, red on the code before the fix and green after it (`tests/target/snd_loss.py`, logs `evidence/io-snd/loss-*.log`): the Mac side killed while mic captured; io-snd killed with the stereo playing and `--mix` asked for; `source snd` on the image without io-snd and with a device name that does not exist. The first green run of the refusal on the image without io-snd failed on a wrong expectation in the test (it expected ENOENT; that image keeps libasound, so the error is ENODEV). The test was corrected and rerun; both logs are kept.
- The first green peer-loss run passed, but mic's log showed single reads after the Mac side died that broke QEMU's loop and were let through as fresh. The 2048-sample wait above was added and the test was run again (`loss-peer-loss-green-2.log`).
- Regression runs of `tests/target/snd_check.py` devices and digital on the fixed image (`snd-devices-card-fix2.log`, `snd-digital-paced-fix2.log`).

No run kind, count, window or pass rule was chosen because of any of these outcomes.
