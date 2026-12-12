# PREREG amendment, 2026-12-11 (io-snd, fourth)

Prototype, not for real-world use.

Committed after every run of the first counted set and before any run of the second set; `git log` shows the order. The earlier texts, and the first set's logs and table, stay as they are.

## Why

A second review of the io-snd work (Codex, round 2, on the code the first set ran) found faults on the live path:

- The repeat check judged each read on its own. A read shorter than 32 samples was never searched, and a loop with skips in it (reads of a loop that overruns) could pass as fresh, so samples of QEMU's looped buffer could still reach the listener.
- Samples already queued when the input went stale could still become blocks.
- mic's loader opened the device to check it, closed it, and the network thread opened it again later. A device lost in between gave an accepted source that could not open, with the old source already gone.

The mic binary changes, so the live set is run again on a boot image built from the fixed code. The first set is kept and published as it is, as history. The two sets are reported side by side and never pooled.

## Changes to the code under test

- **Repeat check on the sample stream** (`src/common/repeat.h`, commit `563e2d1`). Every 32-sample window is compared with every window of the last 4096 samples; the input is stale when 384 of the last 512 samples end a repeated window. A sample is released only after 640 newer ones were checked (40 ms of audio), so no sample of a loop gets out before the loop is found. Fresh again needs 2048 samples in a row whose windows match nothing of the stale stretch. When the input goes stale, mic empties its queue as well.
- **The checked device is the device used** (`src/mic/main.cpp`, commit `201f9c8`). The loader opens the device and reads audio from it (up to 1 s; no audio is refused with ETIMEDOUT) while the current source keeps running; that same open device then goes to the network thread, which never opens it a second time. Choosing the device mic already captures from again keeps it open and changes only the label.
- An overrun or underrun is counted only after the stream recovered (`src/qnx/snd.cpp`, commit `9be95bb`).

The default path (the Rust gate) is not changed.

## Change to the sound boot image (commit `cbb37a5`)

While preparing these runs, every boot of a sound image (including the image the first set ran) had a media disk whose reads timed out (`eide_timer` in the log, `/media` reads hung), so the stereo could not play. Cause, from the guest: the media disk's driver (`devb-ahci`) ran without `PCI_CAP_MODULE_DIR`, could not load the PCI server's MSI module, and used the AHCI line interrupt, IRQ 10; the virtio sound driver is on IRQ 10 too, and the guest programs IRQ 10 edge-triggered (QEMU `info pic` during a hang: IO-APIC pin 10 edge-triggered, and line 10 shown raised in the 8259's request register), so this is a likely mechanism, not a proven one. The first set ran with the same sharing and its media reads worked; why it fails on every boot now is not known. `tools/build_ifs_po.py --sound` now puts `PCI_CAP_MODULE_DIR=/proc/boot` in po-media's environment, so `devb-ahci` uses MSI (seen as irq 0x100 or 0x103) and nothing shares IRQ 10 with the sound card. Images without the sound card are not changed. The stereo, the song and the speaker path are otherwise the same as in the first set.

## Changes to the harness (`tests/target/live_snd.py`, commit `1a5d1a4`)

- The override now names the app: `--allow-audio-pid 694 --allow-audio-app "Google Chrome" --allow-reason "Chrome tab muted by the operator, Stephen, 2026-12-11"`. Before anything runs, `ps` must show pid 694 running Google Chrome, whether or not it plays audio then; otherwise the run does not start and is not a run. After that only pid 694 under that name passes. The reason is the same, the operator's word that the tab is muted. If the muted tab did reach the room, the quiet runs' false-alarm counts would show it: they are published as they are, whatever the cause.
- New validity checks (a run is invalid when one fails): a "Playing audio" row the audio check cannot parse counts as another app playing; the Mac side must still run when the run stops it, and exit 0.
- The **input loss** outcome is stricter: after SLM restarts io-snd, new stream objects must arrive across the whole 10 s hold (no gap over 3 s), besides the existing LIVE and no-NO_SOUND conditions.
- Log wording says what the audio check is: sampled checks of macOS's assertions, at the start and every 2 s.

## The second set

The same kinds, order, windows, siren clip, song, counts, pass rules and replacement limit as the first amendment, under new names: `set2-siren-1` to `set2-siren-5`, `set2-quiet-1` to `set2-quiet-3`, `set2-music-1` to `set2-music-3`, with replacements `set2-<kind>-r1` and `set2-<kind>-r2`. Every run uses the override above. The boot image is built from a clean `git archive` of commit `cbb37a5`, SHA-256 `665a2ad6dcdab03fbe35fa1a425b91c5aa327b5a11713409c90cc602b6b99d29`; its build record (commit, tree, program hashes) is `evidence/io-snd/round2-build.md` (commit `869b54e`), and each log records the image it booted. A run on any other image is not a run of this set. Counts only, no timings (QNX licence 4.6(i)).

## Before this amendment

Written here so nothing is hidden. Before this file was committed, on guest `po-snd`, none of it counted:

- Host tests: `tests/host/test_repeat.cpp` red against the first set's detector and green now; `tests/host/test_live_snd_guard.py` red against the first set's harness (4 of 11 fail) and green now (11 of 11).
- Planted guest tests (`tests/target/snd_loss.py`, `tests/target/snd_check.py`), logs in `evidence/io-snd/` ending `-r2red` and `-r2green` or `-r2`: listed with their results in `docs/lanes/po-snd.md` (commit `c318aaa`). One `-live` test opened the Mac's microphone under the Mac audio lock; none played through the speaker.
- Boots of sound images whose media disk hung (the image change above), and one red handoff run that was invalid because of it (kept private, not evidence).

No run kind, count, window or pass rule was chosen because of any of these outcomes.
