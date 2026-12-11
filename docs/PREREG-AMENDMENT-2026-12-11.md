# PREREG amendment, 2026-12-11

Prototype, not for real-world use.

This amends `docs/PREREG.md` for a second set of counted runs. It is committed before any of them; `git log` shows the order. The text of `docs/PREREG.md` and the first counted runs in `evidence/prereg/` stay as they are. Both sets are published.

## Why

A review of the first counted runs found three gaps:

1. **Case 4 (reference cut) was, in effect, siren alone.** The song reached the microphone only through the stereo (`mic --mix`). Killing the stereo 1 s into the clip stopped the song too, so the siren then came with no music (`evidence/prereg/README.md`).
2. **No run checked that a warning already up survives the reference loss.** The kill was always before the siren's onset.
3. **No paired AI-on and AI-off counts.** `docs/PREREG.md` promised them ("Lead time with the classifier on versus off on the same clips"); the first runs did not have them.

It also adds two real car-alarm recordings as negatives, and the live microphone path as its own labelled condition.

## What does not change

From `docs/PREREG.md`: block, late block, dropped block, K = 8 blocks, the onset rule of the first runs (32 blocks of silence or music before the siren, onset labelled at block 32), `po_floodgen` at the same fixed load (4 threads, 6 ms busy and 4 ms idle each), counts only, and the platform label: QNX 8.0 in QEMU under TCG, 4 vCPU, 4 GB, on a MacBook Pro M5 Pro. Added to the label: this Mac is shared with other work (other QEMU guests, builds), and each harness log records the Mac's load average at the start and the end.

## How a case is scored (stated exactly)

- **Raise:** a transition of the listener into SIREN from any state other than CLEARING, at the block seq the listener itself logged (its slog2 line, read after the run; times are stripped). CLEARING back to SIREN is the same warning continuing, not a new raise.
- **Offset:** blocks from the labelled onset, which is the clip's first block plus 32.
- **Hit:** a raise at offset 0 to 8. **Near:** a raise at offset -8 to -1, reported on its own and counted neither as a hit nor as a false alarm (this is what the first runs' code did). **Early:** each raise before offset -8, a false alarm. A run can have an early raise and a hit; both are counted.
- **Lead:** the offset of the first raise at -8 or later, in blocks (`none` if there is none).
- **False alarms in a negative case:** every raise inside the clip (or, for `c2`, inside the watched blocks).
- **err:** a case whose input did not happen as specified (listed below), or whose replay did not reach its verdict line. `err` is never a pass, a hit, a miss or a false alarm. Every `err` is published with its reason.
- **An invalid run:** the listener's settings do not match the condition, the load ended before the run did, or the listener's block counters could not be read at both ends. Every case of an invalid run is `err`.

The first counted runs scored hits from `pullctl replay`'s own event lines, sampled every 20 ms. These runs score from the listener's logged transitions, which carry the exact block. The two can differ by a block or two on the same audio, so leads are compared within this set only.

## Software conditions: 4 conditions, 5 runs each, paired

Harness: `tests/target/prereg2.py run`. It refuses to start unless this amendment and the clip pins are committed and unchanged, the code under test is clean, every clip matches its pin and the output folder is new. It builds the QNX binaries from that commit in the build box, records each binary's and script's SHA-256, pushes them, then runs `tests/target/prereg2_run.sh <condition> <k>` for each condition in this order, k = 1 to 5. The guest script only runs the cases and prints raw records; `prereg2.py` scores every run with one function (`score()`, with host tests in `tests/host/test_prereg2_score.py`). Each run's raw output is kept in `raw.log` as soon as it ends.

| Condition | Listener settings (checked against the listener's start line) |
|---|---|
| `normal` | AI check on, stereo gate on (`refgate=1 ai=1`) |
| `AI-off` | `PO_AI=0`: the classifier runs, the listener ignores its hints (`refgate=1 ai=0`) |
| `REFGATE=0` | stereo gate off (`refgate=0 ai=1`) |
| `AI-off+REFGATE=0` | both off (`refgate=0 ai=0`) |

`po_floodgen` starts before the first case and must still be running after the last one (checked). The stereo (`tunes`, playing `song40.wav`) is restarted before every case, so each case starts at the start of the song, and the duck (the stereo turns down while a warning is up) is part of the system under test.

### Cases, in order, in every run

| Case | Input | Counted | err when |
|---|---|---|---|
| `c1` siren alone | `siren-lead.wav`, nothing mixed in (the stereo runs, not in the microphone) | hit, near, early, lead | the stereo did not start, the replay did not finish, or the song was mixed in |
| `c2` the song's own siren | the stereo plays `song40.wav`, mixed in (`source none --mix`), watched for 42 s | raises inside the watched blocks (all false alarms) | the source change or the watch failed, the watch read no state, or no watched state showed source MIXED |
| `c3` song plus a real siren | `siren-lead.wav` with the stereo's song mixed in (`--mix`) | hit, near, early, lead | as `c1`, or the song was not mixed in |
| `r1` reference lost, song still in the microphone (new) | `baked.wav`: the siren clip with our song `late-drive_take1` added in the clip itself, no `--mix`. The stereo runs (its reference does not match the clip). `tests/target/prereg2_cut.py` kills the stereo's exact pid with `-9` once the clip is 16 blocks in | hit, near, early, lead; `ref=LOST` shown after the cut inside the clip | as `c1`, or the cut did not happen before the onset, the kill failed, or the stereo was not seen gone |
| `r2` reference lost while SIREN is up (new) | `siren-long.wav` (the police siren 3 times, 9 s) with `--mix`. `prereg2_cut.py` kills the stereo at the first SIREN with source MIXED inside the clip | SIREN up before the cut (and the cut's offset in blocks); `ref=LOST` after the cut inside the clip; drops of the warning from SIREN or CLEARING to LISTENING, INCONCLUSIVE or NO_SOUND after the cut inside the clip; the state after the clip's last block | as `c3`, or the kill failed, or the stereo was not seen gone. No SIREN inside the clip: `r2_up=0`, the rest `n/a` |
| `ca` car alarm A (new) | `car-alarm-a.wav`, nothing mixed in | raises inside the clip (all false alarms) | the replay did not finish, or the song was mixed in |
| `cb` car alarm B (new) | `car-alarm-b.wav`, nothing mixed in | the same | the same |

A "no block" change of the listener (no input for 3 block periods) is placed before the next block it logged; one that comes only after the clip's last block is the clip ending, not a drop.

What passes, stated now:
- `c1`, `c3`, `r1`: a hit in each run.
- `c2`, `ca`, `cb`: no raise.
- `r1`: `ref=LOST` shown after the cut in each run with the stereo gate on.
- `r2`: with the stereo gate on, SIREN up before the cut, `ref=LOST` after it, no drop before the clip ends, and the state after the last block SIREN or CLEARING.

With the stereo gate off there is no reference in use, so the `ref=LOST` items are `n/a` for `REFGATE=0` and `AI-off+REFGATE=0`.

### Clips (pinned before any counted run)

Made by `tests/target/prereg2.py make` from gitignored data in `ml/data/`; never committed. SHA-256, also in `tests/target/prereg2_clips.sha256`:

| Clip | What it is | SHA-256 |
|---|---|---|
| `song40.wav` | first 40 s of our song `city-lights-siren_take1` (the first runs' song) | `60a430f86b84a1db4a8eb4870a657866fd56424ad1ecd9aa28e46577d9afab55` |
| `siren-lead.wav` | 32 blocks of silence, then `siren_alone__sound_668` (the first runs' siren clip) | `7e894614acd2120dc95e3fe107b13a6a7f2cd54358391b0682e9314ce725d406` |
| `siren-long.wav` | 32 blocks of silence, then `siren_alone__sound_668` 3 times | `b6321c7f7dea8f8b3134fb11c31bd4d05921bde3d5eb0b06cb399c397e5b3e49` |
| `baked.wav` | `siren-lead.wav` plus `late-drive_take1` from 0 s, sample by sample (unity gain, clipped) | `1cb46bb8f47d1265e11724b5ffe32ba81782700e273f03b6d80e15b65d208335` |
| `car-alarm-a.wav` | Freesound 733086, "a car alarm changing pitch recorded with iPhone12", by itinerantmonk108, CC0 1.0 | `d1e35b0f080ed4d830214d0a0677001e226c3953eeb5a3fd1d7609d56ad1ab71` |
| `car-alarm-b.wav` | Freesound 523685, "Car alarm system during rainfall in Montreal", by vero.marengere, CC0 1.0 | `a59a41b61950e9cba6df310378446384bc9c3e9af7fa85d4f28285455a9ba863` |

`song40.wav` and `siren-lead.wav` have the same SHA-256 as the first runs' clips (`evidence/target/prereg.log`).

The car alarms are Freesound's high-quality MP3 previews (downloaded 2026-12-11, no login; licence read on each sound's page as Creative Commons 0), decoded to 16 kHz mono with ffmpeg: `freesound-733086-hq.mp3` SHA-256 `78e4939e75eddc420f80f42c4a3ab762374f874ac38cfecd73e88e1c3b9ea742`, `freesound-523685-hq.mp3` SHA-256 `de53ecf6593f3b0fdf33dff6944df11710d7ddc9418af2a135cca1148ed21fcc`. They were chosen by what they are (a real recorded car alarm, CC0, with tones), before any detector ran on them. Car alarm B has rain and thunder in it; its tones are in 800 to 2,000 Hz, inside the detector's band.

## Live condition (labelled LIVE, its own condition)

Harness: `tests/target/live_counted.py`, with the same preflight, into a new folder. It runs `tests/target/live.py` 10 times on the po guest as its boot image started it: 5 runs with no stereo in the cabin (`room-1` to `room-5`), then 5 runs with our song `late-drive_take1` playing from the same speaker (`music-1` to `music-5`). Each run listens 20 s with no siren, then plays the siren clip (`siren_alone__sound_668`) 3 times from the Mac's speaker. The Mac's microphone hears it through the air and the audio enters the guest through the Rust gate, labelled LIVE (`evidence/live/README.md`).

Counted per run: SIREN raises while no siren played (false alarms), a SIREN with source LIVE while the siren played or within 2 s (hit), NO_SOUND after the microphone stops, and the listener's block counters. A run is valid only when every prerequisite check in its log passed: `pullctl doctor`, the gate source accepted, the stream showing LIVE and still coming while listening, every siren play exiting 0, this run's own sender being the connected one and sending frames, the input live just before the stop, the stereo's player exiting 0 (music runs), and the run completing. Outcomes are totalled over valid runs; invalid runs are listed with the reason. Pass: no false alarm and a hit.

Stated now, from the single runs in `evidence/live/`: with the song in the cabin we expect false alarms, because the listener reads the stereo's reference 128 ms back with 16 ms of taps and over the air the song arrives later. The music runs are counted and published either way.

This condition is one room, one Mac, one recorded siren and one song, run on the boot image's binaries (its SHA-256 is in each log). It is reported beside the software conditions, never pooled with them, and the headline numbers stay with the recorded, hash-pinned clips.

## A new detector from the detection lane, if it lands

If the detection lane's change merges before Dec 14 evening, the same counted set (the four software conditions and the live condition) runs again on a build that includes it, identified by its commit, into new folders. Its fresh held-out set is pinned by SHA-256 and committed by that lane before any run with it. Both sets of results are kept and published.

## Before this amendment

Written here so that nothing is hidden. Before this file was committed, on the po guest, none of it counted:

- One smoke run of the first version of the software harness (condition `normal`, run number 0) and five debugging runs of case `r2` alone. They found that the `r2` waiter read `pullctl replay`'s log, which pullctl writes only when it exits, so it cut the stereo after the clip had ended; and that a replay in car alarm B stopped with `cannot read /dev/pullover (Resource busy)`. `pullctl replay` opened a new connection for every 20 ms poll; it now keeps one for the whole clip (`tests/target/replay_long.sh`; red and green logs in `evidence/replay-long/`; three earlier uncommitted tries of the same 46 s replay, one of which failed the same way, are not counted).
- A second-model review (Codex) of the harness and this text found more ways a case could pass without its input: the load ended after 100 s, before the run did; the cut could be recorded without checking the stereo died; `ref=LOST` could come from before the cut; `c2` and `c3` did not check that the song was mixed in; and hits came from sampled event lines. The harness was reworked to what this text describes.
- One smoke run of the reworked harness (condition `normal`, run number 0) checked it end to end.
- Case outcomes seen in those smoke runs: `c1` and `c3` hits, no raise in `c2`, `r1` raised 10 blocks after the onset (outside the window), no raise on car alarm A in either smoke run, car alarm B the error above in the first and no raise in the second, and in the second smoke run `r2` up before the cut with `ref=LOST` after it, no drop, SIREN after the last block.

No clip, case, condition or threshold was chosen or changed because of those outcomes. The changes were the harness fixes and the scoring rules above.

## What would change the claims

- `r2` with the stereo gate on: any drop of the warning after the reference loss is published, and the fault-survival line then says the warning can drop when the reference is lost while it is up.
- `r1`: the hit count with the song still present is published as the fault-survival number with music; the first runs' case 4 (5 of 5, 15 of 15) is then described as siren alone.
- AI on versus off: if `AI-off` gives as many hits and no later leads than `normal` on `c3` and `r1`, we publish that the AI check added nothing measurable here.
- Any raise on a car alarm is published as a false alarm.
