# PREREG amendment, 2026-12-11 (io-snd)

Prototype, not for real-world use.

This adds one labelled condition to `docs/PREREG.md` and `docs/PREREG-AMENDMENT-2026-12-11.md`: live sound that enters QNX through QNX's own sound stack. It is committed before any of its counted runs; `git log` shows the order. The earlier PREREG texts and their evidence stay as they are.

## Why

The live condition of the 2026-12-11 amendment brings the Mac's microphone into QNX through the Rust gate, over TCP. This condition brings the same microphone into QNX through a sound card: QEMU's virtio sound card, io-snd started by our SLM instance, and libasound inside mic (`docs/lanes/po-snd.md`). The gate path stays the default and nothing about it changes.

## What does not change

The detector, the listener and every setting the earlier texts fix. Counts only: our own processes' block counters and the state stream's objects in order. This condition is reported on its own, labelled LIVE (io-snd), and never pooled with the software conditions or with the gate's LIVE condition.

## The setup

- Guest `po-snd`: QNX 8.0 in QEMU under TCG, 2 vCPU, 2 GB, on the same shared MacBook Pro. Boot image built with `tools/build_ifs_po.py --gate-port 7373 --sound`; its SHA-256 and the full QEMU command are in each log.
- QEMU sound: `-device virtio-sound-pci` on the D-Bus audio backend. `host/qemu_dbus_audio.py` gives the card the Mac's microphone and speaker, both by name ("MacBook Pro Microphone", "MacBook Pro Speakers").
- Harness: `tests/target/live_snd.py`, one run per call, into `evidence/io-snd-live/`. Each run takes the Mac audio lock (`~/dev/_locks/mac-audio`), unmutes the speaker only for the run, and mutes it again.
- The siren clip is the one the gate's live condition uses (`siren_alone__sound_668`, its SHA-256 is in each log). The song is `late-drive_take1` from the guest's media disk.

## What runs, in this order

1. `siren-1` to `siren-5` (kind siren): 20 s with no siren played, then the siren clip 3 times from the speaker.
2. `quiet-1` to `quiet-3` (kind quiet): 40 s, nothing played.
3. `music-1` to `music-3` (kind music): tunes plays the song through io-snd (`PO_SND=plughw:0,0`) to the speaker for the whole 40 s window. No siren.

Every run then kills io-snd (`slay io-snd`) while the microphone still runs, and SLM restarts it.

## What is counted

Per run:

- **False alarms:** each SIREN raised in the window with no siren played.
- **Hit (kind siren):** a SIREN raised with source LIVE while the siren played or within 2 s after it.
- **Input loss:** NO_SOUND shown after io-snd is killed, and the stream LIVE again after SLM restarts io-snd.
- The listener's block counters (blocks, late, dropped) over the run.

A run is **valid** only when every prerequisite check in its log passed: `pullctl doctor`; SLM lists po-io-snd ACTIVE; the state stream answers; the Mac side connected to the card; `pullctl source snd --live` accepted with the label LIVE (io-snd); the stream shows source LIVE and `pullctl status` shows `input=io-snd`; the stream kept coming while listening; every siren play exited 0 (kind siren); tunes opened io-snd (kind music); the input was live just before io-snd was killed; slay killed one process; the microphone delivered audio; no other app played audio while the speaker was unmuted (macOS's "Playing audio" assertions, read every 2 s); the run completed. The outcome checks (false alarms, hit, input loss) never make a run invalid.

Invalid runs are listed with their reason and not totalled. Each kind may add at most 2 replacement runs, at the end of its list, named `<kind>-r1` and `<kind>-r2`. A run that the harness refuses before it starts (another app is playing audio) is not a run: nothing is written and it is tried again later.

Totals over valid runs, per kind: false alarms, hits out of runs, input-loss passes out of runs.

**Pass, per run:** siren: a hit and no false alarm. Quiet: no false alarm. Music: counted and published, with no pass expected (below).

## Stated before any counted run

- Over the air with the song playing, we expect false alarms, as the gate's live music runs had (5 and 9, `evidence/live/`).
- The trial runs (below) raised SIREN on room sound in the quiet window. Afterwards macOS showed another app (Google Chrome) playing audio, which the unmuted speaker would have played into the room. The harness now refuses to start while another app plays audio and checks every 2 s during the run. If quiet windows still raise SIREN, they are published as false alarms.
- Stopping the Mac side is not the input-loss check. With no D-Bus listener answering, QEMU v11.1.4 `audio/dbusaudio.c` `dbus_read` returns the requested size without filling the buffer, so the guest records old audio from QEMU's input buffer. A trial run raised SIREN again and again after the Mac side stopped. Killing io-snd is a loss inside QNX, and the harness stops the Mac side only after mic has stopped capturing.

## Before this amendment

Written here so that nothing is hidden. Before this file was committed, on guest `po-snd`, none of it counted:

- The io-snd checks in `evidence/io-snd/` (devices, digital and acoustic, each with a red run).
- One manual check: the siren clip fed digitally into the card (no speaker, no microphone), source `snd` without `--live` (labelled REPLAY), `pullctl watch`: one SIREN raise.
- Manual checks with no speaker and no microphone: tunes playing through io-snd into a private file; io-snd killed with silence on the card's input (NO_SOUND, source NONE, then LIVE again after SLM restarted io-snd).
- Three trial runs of the harness, not counted, kept in `evidence/io-snd-live/trials/`:
  - `trial-siren`: 1 false alarm in the quiet window, a hit, and the old input-loss step (stop the Mac side) failed because of the stale-buffer behaviour above. The step was changed to kill io-snd.
  - `trial-siren-2`: spoiled. A Mac-side process from a manual check still held QEMU's QMP socket, so the run's own Mac side never connected and the card's input was silence.
  - `trial-siren-3`: 4 false alarms in the quiet window, a hit, and the new input-loss step passed. Chrome's "Playing audio" was found right after it; the foreign-audio guard was added.

No run kind, count, window or pass rule was chosen because of a trial's outcome, except the two harness fixes named above.

## What would change the claims

- Siren: the hit count out of 5 valid runs is the number for "a siren in the room is heard through io-snd". Fewer than 5 is published as it is.
- Quiet: any false alarm is published, and the line "no siren raises nothing" through io-snd then does not hold for this room.
- Music: the false-alarm count is published as it is.
- Input loss: any run without NO_SOUND after io-snd dies, or without LIVE after SLM restarts it, is published, and the recovery line then says so.
