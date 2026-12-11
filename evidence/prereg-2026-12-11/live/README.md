# Counted live condition (PREREG amendment of 2026-12-11)

Prototype, not for real-world use. One room, one Mac, the boot image's binaries (`ifs-po.bin`, SHA-256 in every log), QNX 8.0 in QEMU under TCG on a Mac shared with other work. Counts only. These runs are their own labelled condition (LIVE) and are never pooled with the recorded, hash-pinned software runs.

`python3 -I tests/target/live_counted.py` ran `tests/target/live.py` 10 times at commit 82c8a2c, after `docs/PREREG-AMENDMENT-2026-12-11.md` was committed (82c8a2c). Each run: 20 s with no siren played, then the recorded police siren (`siren_alone__sound_668`, CC BY 4.0) 3 times from the Mac's speaker, heard by the Mac's microphone through the air and sent through the Rust gate, labelled LIVE; then the microphone stops.

- `room-1` to `room-5`: no stereo in the cabin.
- `music-1` to `music-5`: our song `late-drive_take1` from the same speaker through `host/sink.py`.

## Results (`live-summary.txt`, per run in `live-runs.csv`)

| Cabin | Valid runs | Runs with a SIREN while the siren played | SIREN raised with no siren played | Runs with such a false alarm | NO_SOUND after the microphone stopped | Late / dropped blocks |
|---|---|---|---|---|---|---|
| room | 5 of 5 | 5 of 5 | 12 (1, 2, 2, 3, 4) | 5 of 5 | 5 of 5 | 0 / 0 |
| music | 5 of 5 | 5 of 5 | 24 (5, 8, 4, 4, 3) | 5 of 5 | 5 of 5 | 0 / 0 |

Every run's own exit status is 1 because its false-alarm check failed; validity is decided by the prerequisite checks (`tests/target/live_counted.py`).

## What this says

- The siren played through the air raised SIREN with source LIVE in all 10 runs.
- With our song from the speaker, the song raised SIREN in every music run. This was stated before the runs (the listener reads the stereo's reference 128 ms back with 16 ms of taps; over the air the song arrives later).
- **The room runs also raised false alarms in every run (12 in 100 s of listening).** The earlier single room runs (`evidence/live/live-room-red.log`, `live-room-green.log`, about 65 s) raised none. What made the sounds was not found. Two things differed: the room's level in the microphone was about 4 dB higher (most of it below 100 Hz), and the Mac's default output had changed from a headset to the built-in speaker that these runs unmute, so any sound the Mac played during a run reached the room. A host replay of two of the room recordings through the DSP alone (`build-host/po_replay`, no AI check) raised SIREN only when the siren played, so the false alarms on the guest involve the AI check's hint, which lets the listener raise on fewer candidate blocks.

## How the files were made

`live-runs-first-parse.csv` and `live-summary-first-parse.txt` are what `live_counted.py` wrote at the end of the batch: every run marked invalid, because its parser looked for the words "the connected one" while `live.py` writes "the one connected". The parser was fixed and tested against the exact lines (`tests/host/test_live_counted_parse.py`, commit 2e6a68a), and `live_counted.py rescore` parsed the same, unchanged logs again into `live-runs.csv` and `live-summary.txt`. The `child_rc` column comes from the first parse's file.

The microphone copies each run made (`.private/live/`, room audio) are gitignored and are never committed.
