# Live sound through the air into QNX

Prototype, not for real-world use. Tested only on a Mac, with QNX 8.0 in QEMU under TCG. Never fitted to a car.

These runs put real sound into Pull Over. Nothing is mixed in software. The Mac's speaker plays the sound, the Mac's microphone hears it through the air, and the audio goes into the QNX guest through our Rust gate (`pogate`). The state stream labels the input `LIVE`.

## How a run works

`python3 -I tests/target/live.py --tag <tag> ...` runs on the Mac against the po guest, as its boot image started it (`ifs-po.bin`, SHA-256 in each log header). The alert stack and the gate run under our SLM instance.

1. `pullctl doctor` must exit 0.
2. The speaker is "MacBook Pro Speakers", picked by name (`host/macaudio.py`). Its mute flag is read, cleared for the run and put back after. The flag before and after is in each log.
3. In the music runs, the guest's stereo (`tunes`) is restarted by hand with `PO_SINK`, and `host/sink.py --play --device "MacBook Pro Speakers"` plays what it plays. SLM does not restart `tunes` (`config/slm/pullover.xml`, component `po-tunes`).
4. `host/framed_send.py --mic "MacBook Pro Microphone" --serve 7071 --peer-pid <QEMU pid>` captures the microphone (`host/mic16k.swift`, AVAudioEngine) and sends frames whose source byte is 1 (LIVE). It accepts only the connection held by this guest's QEMU process, because every Pull Over guest's gate dials the same Mac port.
5. `pullctl source gate --live`: `mic` reads the gate. The stream must show `source` `LIVE`.
6. Listen with no siren played. Every SIREN raised then is a false alarm.
7. Green runs only: a recorded siren (`siren_alone__sound_668.wav`, a held-out sireNNet police recording, CC BY 4.0, SHA-256 in the log) plays from the speaker 3 times. A SIREN with source LIVE must be raised while it plays or within 2 s after.
8. The microphone sender stops. The stream must show `NO_SOUND` and stay there.
9. Put back: `pullctl source none`, `tunes` without a sink, the speaker's mute flag.

Each run writes `live-<tag>.log` (exit code in the header, every check as PASS or FAIL) and `live-<tag>-stream.jsonl` (every state object from the bridge, in order, with no arrival times). Counts come from our own processes: the listener's block counters (`pullctl status`) and the stream's objects. Ages are redacted (QNX licence 4.6(i)).

## Results

| Run | Stereo in the cabin | Siren played | SIREN raised with no siren played | SIREN with source LIVE while the siren played | Verdict |
|---|---|---|---|---|---|
| `live-room-red` | none | no (45 s) | 0 | n/a | PASS |
| `live-room-green` | none | 3 times | 0 (20 s) | yes | PASS |
| `live-music-red` | `late-drive_take1` from the speaker | no (30 s) | 9 | n/a | FAIL |
| `live-music-green` | `late-drive_take1` from the speaker | 3 times | 5 (20 s) | yes | FAIL |

In all four runs the stream showed `source` `LIVE`, the listener's `late` and `dropped` counters did not move, the stream showed no `NO_SOUND` while the microphone ran, and it showed `NO_SOUND` once the microphone stopped. The microphone sender's frames covered 0.999 to 1.000 of the Mac's wall time (its own count, last `host:` line of each log).

## What this shows, and what it does not

- **Shown:** a siren played from a speaker, heard by a microphone through the air, reaches the warning path on QNX through the Rust gate and raises SIREN, labelled LIVE. With no music, no SIREN came in 65 s of room sound across the two room runs.
- **Not shown, and a real limit:** with our song playing from the same speaker, the song itself raised SIREN 9 times in 30 s and 5 times in 20 s. The listener reads the stereo's reference 2 blocks (128 ms) back and its filter has 16 ms of taps (`src/listener/main.cpp`, `kRefDelayNs`; `src/core/tuning.hpp`, `kDefaultTaps`). Over the air the song reaches the microphone much later than that, so the reference does not remove it. This lane did not change the detector.
- **The LIVE label:** `framed_send --mic` stamps source byte 1 on every frame. The gate checks that the byte is 1 or 2 and forwards only the PCM (`docs/GATE.md`). The word `LIVE` on the stream comes from `pullctl source gate --live`.
- One recorded siren clip, one song, one room, one Mac. These are single runs, not counted runs.

## `ffmpeg-capture/`: the first set

The same four runs, made first with ffmpeg's avfoundation input for the microphone. That capture delivered fewer samples than real time with no warning (a 10 s check gave 0.888 of the Mac's wall time; `host/mic16k.swift` gave 0.997 in the same check), which left gaps in the live feed: `live-room-red` there shows 4 `NO_SOUND` objects while the microphone ran. The verdicts match the set above: room runs PASS, music runs FAIL with false alarms (5 and 6). The files were moved into this folder before their first commit and are otherwise as written, so the paths printed inside them say `evidence/live/`.

Two earlier trial runs are not here: another guest's gate (also dialing the Mac's port 7071) took the microphone stream, so the guest under test got no input. That is why `framed_send` now needs `--peer-pid` with `--serve`.
