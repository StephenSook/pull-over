# Lane PO-SND: real sound in and out of QNX through io-snd

Prototype, not for real-world use. Runs on QNX 8.0 in QEMU 11.1.4 under TCG on a Mac, guest
`po-snd` (2 vCPUs, 2 GB; its gate dials Mac port 7373). Counts and states of our own software
only; no timing of QNX or its parts (licence 4.6(i)). Evidence: `evidence/io-snd/` (the sound
stack) and `evidence/io-snd-live/` (the live room runs).

## Credit

- The virtio sound driver is not ours: [Midknight56/qnx-virtio-snd](https://github.com/Midknight56/qnx-virtio-snd),
  Apache-2.0, "Copyright 2026 Adrian Ferguson". This repo holds none of its code and no binary of it.
  `tools/build_vsnd.py` clones it at commit `109716e022f6fabc489b217b2614a41dc83ae62b`, checks the
  commit, a clean tree and the Apache-2.0 licence, and builds it in the build container. The boot
  image carries the driver with its LICENSE and NOTICE beside it.
- The approach (QEMU's virtio-sound-pci with that driver under io-snd) comes from codelab PR
  qnx/codelabs #120 by usv240 (`docs/spikes/S1.md`).

## What is new

- `tools/build_vsnd.py`: fetch and build the driver (above), with our one change made to a copy:
  `src/qnx/pcm_play.c` `play_count_return()` counted every returned playback period as an error when
  the device reported a nonzero `latency_bytes`. In the virtio sound spec that field is the device's
  latency, not a failure (the status field carries that), and QEMU 11 fills it in. `--no-fix`
  builds the driver as published, for the red log.
- `tools/build_ifs_po.py --sound` (`add_io_snd`, the `sound` rows): io-snd, libasound, the software
  mixer, aplay and arecord from the installed SDP (`config/ifs/po-snd-sdp-files.txt`), our driver
  build and `config/snd/*` (`config/ifs/po-snd-files.txt`), and a `po-io-snd` component in our SLM
  instance, placed before `po-mic` (`config/snd/io-snd-slm.xml`). `--sound` with `--secpol-boot` is
  refused: our security policy has no type for io-snd yet.
- `config/snd/io-snd-run.sh`: SLM's command for io-snd. It starts io-snd with
  `config/snd/io-snd-virtio.conf`, waits for the capture device, then exits when that device goes
  away, so SLM's `repair restart` brings io-snd back.
- `src/qnx/snd.cpp` `po::qnx::SndPcm` (`open`, `read`, `write`, `close`): opens an io-snd PCM device
  through libasound, which is loaded with `dlopen` only when a process asks for io-snd. No binary
  needs `libasound.so.5` to start. Capture opens non-blocking (a read waits only in a bounded
  `snd_pcm_wait`); `write` finishes a short write; only an overrun or underrun (EPIPE) or a suspend
  (ESTRPIPE) is recovered, and it is counted once the recovery worked; any other error is returned.
  `swap` moves an open device from one owner to another without closing it. Built without the ALSA
  header, it compiles to a stub whose `open` returns ENOENT.
- `src/common/repeat.h` `po::repeat::Detector`, on the sample stream (reads of any size give the
  same answer): every 32-sample window is compared with every window of the last 4096 samples (by a
  64-bit hash); the input is stale when 384 of the last 512 samples end a repeated window. A sample
  is released only after 640 newer ones were checked (40 ms of audio), so no sample of QEMU's loop
  gets out before the loop is found. Fresh again needs 2048 samples in a row whose windows match
  nothing of the stale stretch, at any alignment. A capture overrun is a gap: mic drops the held
  samples and the check starts again after it, so samples on either side are never joined into one
  window (round 4). Each released sample keeps the time it arrived. Host test
  `tests/host/test_repeat.cpp` (reads of 16 samples, a loop read with skips, recovery, mic's queue
  part filled when the loss starts, overruns as gaps, a capture stall, and three known limits).
- `src/mic/main.cpp` `check_snd`, `install_net_source`, `snd_relabel`, `snd_started`, `snd_step`,
  `push_samples`, `net_main`, `io_devctl` (and `src/mic/snd_shared.h`): a new source, `kMicSnd` (`src/common/proto.h`), that reads
  card 0's capture (default `hw:0,1`), 16 kHz stereo, mixed to mono. Like the gate source it is
  REPLAY unless `--live` is given. The request is answered only after mic's loader thread has loaded
  libasound, opened the device and read audio from it (up to 1 s); until then the current source
  keeps running, and a refusal leaves it running and returns the real error (ENOENT without
  libasound, ENODEV without io-snd, ETIMEDOUT when no audio came). The next tick installs the source
  and moves that same open device to the network thread under the lock that changes the request,
  so the network thread never opens it a second time (mic logs `snd source hw:0,1 took the device
  the loader checked (no second open)`). A device lost after that is a lost input, like any other.
  Choosing the device mic already captures from again keeps it open and changes only the label.
  Whether the source is open and the label its blocks carry are set together under `g_net.mu`, and
  only by the newest request (round 4).
  Input the repeat check finds stale is dropped with everything still queued, so the listener says
  NO SOUND when the Mac side is gone. `--mix` with snd is refused (EINVAL).
- `src/pullctl/main.cpp` `input_name`, `mic_input`, `print_view`: `pullctl source snd [device]
  [--live]`. The line pullctl prints ends with `label="LIVE (io-snd)"` (or `"LIVE (gate)"` for the
  gate), and `pullctl status` ends with `input=io-snd|gate|tcp|wav|none`. `proto::snd_device_ok`:
  only `hw:0,N` and `plughw:0,N` are accepted, by pullctl and by mic.
- `src/tunes/main.cpp` `snd_main`, `queue_block`: with `PO_SND=<device>` (`plughw:0,0`, the card's
  playback) a thread at the stereo's priority also plays each block through io-snd; it retries every
  2 s while the device is missing. A playback thread that fails to start is logged as an error.
- `tests/target/po_snd.cpp`: `po_snd play <dev> <Hz> <s>` and `po_snd capture <dev> <s> [wav
  [mixed]]` (counts 64 ms blocks against the capture's own window and prints `count=PASS` or `FAIL`,
  and how many reads returned audio in how many sizes; it writes the capture as a new 0600 file,
  never through a symlink; `mixed` reads 256, 17, 64, 1, 200, 16, 100 and 255 frames in turn).
- `host/qemu_dbus_audio.py`: the Mac side of QEMU's sound card (below). `host/tone_check.py --fixed`.
- `tests/target/snd_check.py` (devices, digital, acoustic), `tests/target/snd_loss.py` (loss and
  refusal, no speaker or microphone) and `tests/target/live_snd.py` (live room runs).

The gate path is unchanged and stays the default: the boot image without `--sound` is built as
before, and mic's source stays whatever `pullctl source` sets.

## QEMU and the Mac

QEMU 11's `coreaudio` backend has no input (`audio/coreaudio.m` sets `max_voices_in` to 0; QEMU says
"Can not open `adc' (no host audio driver)") and plays only to the macOS default output. So the
guest uses QEMU's D-Bus audio backend, and `host/qemu_dbus_audio.py` answers it: the named
microphone ("MacBook Pro Microphone", through `host/mic16k.swift`) for the capture stream, the named
speaker ("MacBook Pro Speakers") and/or a WAV file for playback. Never "default". The flags
(`tools/qemu/run-po.sh` takes them in `QEMU_EXTRA`):

    -display dbus,p2p=yes,audiodev=snd0 -qmp unix:qmp.sock,server=on,wait=off
    -audiodev dbus,id=snd0,in.frequency=16000,in.channels=1,in.format=s16,out.frequency=48000,out.channels=2,out.format=s16
    -device virtio-sound-pci,audiodev=snd0

Two things about QEMU's D-Bus input (`audio/dbusaudio.c` `dbus_read`, v11.1.4) shaped the Mac side:

1. Its rate control is commented out, so whatever a Read returns goes to the guest at once. The Mac
   side paces a clip or silence by the wall clock; the microphone paces itself. `--unpaced` keeps
   QEMU's own behaviour as a red control.
2. With no listener answering, it returns the requested size without filling the buffer, so the
   guest records QEMU's last 480-sample input buffer again and again. A trial run raised SIREN again
   and again after the Mac side stopped. mic now drops input that repeats itself
   (`src/common/repeat.h`), so the listener says NO SOUND (`loss-peer-loss-*.log` below). The live
   harness still stops capture in QNX (`pullctl source none`) before the Mac side stops, and tests
   input loss by killing io-snd.
3. What the guest records of that loop (round 4, `tests/target/snd_loss.py replay-capture`): QEMU
   keeps its last 480-frame buffer (`dbus_read`) and hands it on in order from a ring of exactly that
   size, never over samples not yet taken (`audio/audio-mixeng-be.c` `audio_generic_run_buffer_in`).
   A capture through io-snd with the Mac side killed, read in pieces of 1 to 256 frames, kept the
   480-sample period in all 475 blocks to the end with no overrun
   (`evidence/io-snd/loss-replay-capture-r4b.log`). It is not bit-exact: one sample in about 2,000
   differs by 1 from the one 480 before, and the capture before the loss is a filtered copy of the
   clip (it rings at the start and peaks at 9360 for a clip that peaks at 8000), so something in the
   guest's path filters the audio. Which stage does is not verified (likely a rate conversion; the
   first run, `loss-replay-capture-r4.log`, asked for a bit-exact loop and failed on exactly this).
   The repeat check still finds that loop: each changed sample breaks at most 32 windows (host test
   case 18).

`--out-wav` and `--in-copy` hold room audio, so they are new files, mode 0600, opened with
`O_CREAT|O_EXCL|O_NOFOLLOW`; an existing path or a symlink is refused (a security review of the
first `--in-copy` commit found it opened with default permissions and followed symlinks).

## How it got there

1. QNX's own Intel HDA driver against QEMU's `ich9-intel-hda`: with MSI as QEMU sets it, io-snd
   stopped at `Unable to read MSI capabilities, err: 420`; with `msi=off`, `Codec count = 0`. No
   playback or capture device either way (`evidence/io-snd/hda-msi-default.log`, `hda-msi-off.log`).
2. The virtio driver as published, on QEMU's virtio-sound-pci: 188 of 189 returned playback
   periods counted as errors (`vsnd-latency-published.log`). With the one change above: 189
   returned, 0 counted as errors (`vsnd-latency-fixed.log`).
3. Playback on `hw:0,0` takes only S32_LE, so playback uses `plughw:0,0`. A 1-channel capture
   fails; capture is stereo, mixed to mono in mic.
4. SLM's first start of the wrapper failed: `syntax error: '(' unexpected`, because `stop` is a
   built-in alias in QNX's ksh. The function is now `end_snd`.

## Evidence (red and green)

`evidence/io-snd/`, from `tests/target/snd_check.py`:

| Check | Green | Red |
|---|---|---|
| io-snd under our SLM lists playback and capture (`/dev/snd`, `aplay -l`, `arecord -l`); pullctl doctor passes | `snd-devices-card.log` | `snd-devices-no-card.log` (same image, no sound card: nothing listed) |
| QNX plays 1000 Hz and records a 700 Hz clip through io-snd, both measured with negative controls; the capture's 64 ms block count matches its 10 s window (156 of 156) | `snd-digital-paced.log` | `snd-digital-unpaced.log` (347 blocks for a 156-block window) |
| Through the Mac's own speaker and microphone: QNX's 1000 Hz heard by the microphone and recorded in QNX; the Mac's 700 Hz recorded in QNX, 156 of 156 blocks | `snd-acoustic-air-fixed.log` | `snd-acoustic-muted.log` (speaker kept muted: both tone checks fail) |

The first acoustic run, `snd-acoustic-air.log`, failed: its tone check took the capture's loudest
second, which was room sound before the tone began. `host/tone_check.py --fixed` checks the second
that starts 2.5 s in, while the tone plays. Three later acoustic logs were not kept: a green and a
red run with an earlier form of that check (the loudest second at or after 2.5 s), replaced when the
check became `--fixed`; and a red run that ended when another lane removed and re-created the Mac
audio lock mid-run, which was repeated.

These logs were made from the working tree before their commits. Since then: the Mac side's
docstring changed, `--in-copy` was added and the output files became private (above), and
`take_lock` gained a parameter. None of that changes what the checks run or count.

The boot image in every log above is `ifs-po.bin`, SHA-256 `dc31d737...`. An earlier version of this
note said a rebuild from the committed tree matched it file by file; that comparison was not kept,
so the claim is withdrawn. Which code built that image rests on the logs' own headers.

Loss and refusal, `tests/target/snd_loss.py`, no speaker or microphone. Red on images built from the
code before the fix, green on the fixed images (each log names the mic it ran: mkifs lays each
binary out for its image, so the same build hashes differently in the image with and without io-snd):

| Check | Green | Red |
|---|---|---|
| The Mac side killed while mic captures: NO_SOUND within 8 s, nothing else for 12 s, no SIREN raised | `loss-peer-loss-green-2.log` | `loss-peer-loss-red.log` (no NO_SOUND; SIREN raised again on the looped buffer) |
| `source snd --mix` with the stereo playing is refused and the source stays; then io-snd killed: NO_SOUND, back after SLM restarts it, held 10 s, SLM lists it ACTIVE | `loss-iosnd-loss-green.log` | `loss-iosnd-loss-red.log` (`--mix` accepted, no NO_SOUND within 15 s) |
| `source snd hw:0,7` (no such device) refused with ENOENT, the WAV source keeps running | `loss-refuse-green-hw07.log` | `loss-refuse-red-hw07.log` (rc=0, the WAV source dropped) |
| `source snd` on the image without io-snd refused with ENODEV, the WAV source keeps running | `loss-refuse-green-nosound-2.log` | `loss-refuse-red-nosound.log` |

Two green logs are kept beside their reruns: `loss-peer-loss-green.log` passed, but mic's log
showed single reads after the Mac side died that broke QEMU's loop and were let through, so the
2048-sample wait was added and the test run again; `loss-refuse-green-nosound.log` failed on the
test's wrong expectation of ENOENT (that image keeps libasound, so the error is ENODEV). Regression
on the fixed sound image: `snd-devices-card-fix2.log`, `snd-digital-paced-fix2.log`.

### Round 2 (after the second review)

Images and the code they hold: `evidence/io-snd/round2-build.md`. Green is `cbb37a5` (image
`665a2ad6...`, no-sound image `5f1432ce...`); red is the first counted set's code, `fc2a4f1`, in an
image made by the same image builder (`0a0c6451...`). Each log's header names its image.

| Check | Green | Red |
|---|---|---|
| `source snd` while the WAV source plays: the network thread takes the device the loader opened and read from (one "took the device the loader checked" line, no open of its own); `source snd` again keeps that device open and only changes the label; io-snd stopped (SIGSTOP), `source snd` sent, io-snd killed: refused, the WAV source keeps running; io-snd killed 0 to 0.8 s after `source snd` at 8 points: no request accepted and then an open of mic's own or an open failure (2 refused with the WAV kept, 6 accepted with the checked device taken) | `loss-handoff-r2green.log` | `loss-handoff-r2red.log` (5 checks fail: no handover line, a second open, the reselect closes and reopens; at the 8 points 7 requests were accepted and then the network thread's own open failed or its own open was used) |
| The Mac side killed while mic captures, REPLAY, the Mac side playing the siren clip: SIREN raised before the kill; NO_SOUND within 8 s; every SIREN raised after the kill counted (none allowed); at least 8 stream objects after NO_SOUND, no gap over 3 s | `loss-peer-loss-r2green.log` | `loss-peer-loss-r2red.log` passes too (see below) |
| The same with the Mac's microphone (`--live`, LIVE (io-snd)), under the Mac audio lock, no speaker | `loss-peer-loss-live-r2green.log` | none |
| io-snd killed: NO_SOUND, back after SLM restarts it, new stream objects across the 10 s hold | `loss-iosnd-loss-r2green.log` | none |
| `source snd hw:0,7` refused with ENOENT; `source snd` on the image without io-snd refused with ENODEV; the WAV source keeps running in both | `loss-refuse-r2green-hw07.log`, `loss-refuse-r2green-nosound.log` | the round 1 red logs above |
| Regression: devices listed; 1000 Hz played and 700 Hz recorded through io-snd, 156 of 156 blocks | `snd-devices-card-r2.log`, `snd-digital-paced-r2.log` | none |

The guest peer-loss test does not tell the two rounds apart: on the first set's code it passes as
well, because mic always reads whole blocks and QEMU's loop is found either way. The round 2 repeat
check is shown red and green by host tests instead: `tests/host/test_repeat.cpp` against the first
set's detector fails its cases for QEMU's loop read in pieces of 16, 256 and 1000 samples, for a
loop read in 256-sample pieces that skip ahead, and for samples already queued when the loop is
found; it passes on the new detector.

A first red handoff run (`.private/`, not evidence) was invalid: the media disk hung, so the WAV
source never started. That is why the images above carry `cbb37a5`: in a sound image the media
disk's driver used IRQ 10 beside the sound driver, and every boot that evening had media reads time
out; with MSI for the media driver both work (fourth amendment).

### Round 4 (after the third review)

The third review (Codex, round 3, on `1ff8158`) found three faults: H1, the repeat check missed a
loop that skips samples; M1, held samples were stamped when released, not when they arrived; M2,
the network thread marked the source open outside the lock and then wrote an older label, with no
check that its request was still the newest. Fixes: `6a4d45e` (an overrun is a gap; arrival times
kept; the stale table's duplicate counter saturates), `4c904f5` (`src/mic/snd_shared.h`: open state
and label published together under `g_net.mu`, newest request only). Images and code:
`evidence/io-snd/round4-build.md` (green image `5f7021ea...`, no-sound image `fefd2483...`, code
`4ce1a14`).

Red and green are on the host, because no guest test separates `1ff8158` from the fix: H1 needs a
skip without an overrun at almost every read, M1 has no guest-visible count, M2 is a race.
`evidence/io-snd/host-r4.log` builds `tests/host/test_repeat.cpp` and `tests/host/test_snd_shared.cpp`
against `1ff8158` (its `repeat.h`, and transcriptions of its overrun handling, time stamps and
publish order): both exit 1 (repeat cases 13 to 15 for overruns and 16 for the stall fail, and
snd_shared cases 1, the publish order, and 2, a stale request writing shared state); at HEAD both
exit 0. Cases 11, 12 and 19 are the known limits and pass on both.

| Check | Log | Result |
|---|---|---|
| The guest's capture of QEMU's replay with the Mac side killed, reads of 8 sizes: no overrun, the 480-sample period in every block to the end, samples differing from the one 480 before by 1 at most and under 1%; negative control on the noise before the loss | `loss-replay-capture-r4b.log`, capture `replay-capture-r4b.wav` | pass: 475 of 475 blocks keep lag 480; 115 of 228,084 samples differ, by 1 |
| The same capture, first form (bit-exact loop, the clip itself before the loss), image `c1413e8e...` (`a2b9e13`) | `loss-replay-capture-r4.log`, capture `replay-capture-r4.wav` | fail, 3 checks: 109 samples differ by 1; the capture is a filtered copy of the clip; one read size (that run read only 256 frames) |
| The Mac side killed while mic captures (REPLAY, siren clip): NO_SOUND within 8 s, no SIREN after the kill | `loss-peer-loss-r4green.log` | pass |
| io-snd killed: NO_SOUND, back after SLM restarts it, objects across the 10 s hold | `loss-iosnd-loss-r4green.log` | pass |
| Handover of the checked device, reselect, device lost during the check, io-snd killed at 8 points | `loss-handoff-r4green.log`, `loss-handoff-r4green-2.log` | first run: 1 check failed (below); rerun after a fresh boot: pass |
| `source snd hw:0,7` refused with ENOENT; on the no-sound image refused with ENODEV; the WAV source keeps running | `loss-refuse-r4green-hw07.log`, `loss-refuse-r4green-nosound.log` | pass |
| Regression: devices listed; 1000 Hz played and 700 Hz recorded, 156 of 156 blocks | `snd-devices-r4.log`, `snd-digital-r4.log` | pass |

The first handoff run came after four other tests on the same boot (io-snd killed and restarted
twice). In its step 1 the network thread took the checked device, and its first read then returned
Input/output error, so mic opened the device again: the "no second open" check counted that line.
The round 2 green run had the same error twice, but only in step 4, after io-snd was killed. mic's
read code (`SndPcm::read`, the read in `snd_step`) is the same as at `1ff8158`. The rerun on a
fresh boot passed every check, with that error only in step 4. What made io-snd fail that one read
is not known.

The `--live` peer-loss test (Mac microphone) was not run in round 4.

## Live room runs through io-snd

Protocol: `docs/PREREG-AMENDMENT-2026-12-11-snd.md`, changed before the counted runs by
`docs/PREREG-AMENDMENT-2026-12-11-snd-2.md` (the fixes above, stricter checks, one operator
override for a muted Chrome tab) and after `music-1` by `docs/PREREG-AMENDMENT-2026-12-11-snd-3.md`
(a liveness check that could not pass). After a second review the set was run again on the fixed
code under `docs/PREREG-AMENDMENT-2026-12-11-snd-4.md`, and after a third review again under
`docs/PREREG-AMENDMENT-2026-12-12-snd-5.md`. Results and the per-run tables of all three sets:
`evidence/io-snd-live/`. The sets are never pooled.

Third set, on `4ce1a14` (image `5f7021ea...`), 11 of 11 runs valid, no replacements:

- Siren, 5 runs: SIREN raised with source LIVE during the plays in 5 of 5. False alarms in the 20 s
  quiet windows: 4 (2, 2, 0, 0, 0). Runs that pass: 3 of 5 (`set3-siren-3`, `-4`, `-5`).
- Quiet, 3 runs: 8 false alarms (3, 5, 0). Runs that pass: 1 of 3 (`set3-quiet-3`).
- Music, 3 runs: 0 false alarms.
- Input loss: 11 of 11 showed NO_SOUND when io-snd was killed and came back LIVE, with new stream
  objects across the 10 s hold, after SLM restarted it. Blocks late and dropped: 0 and 0 in every run.

Room sound with no siren still raised SIREN in two of three quiet runs and two of five siren quiet
windows. Fewer false alarms than in the earlier sets is not a measured effect of the round 4 fixes:
the sets differ in code, image, time of day and room (Chrome was not playing audio at any third-set
start), and the fixes act at an overrun, a stall or a source change, which the live logs do not
count.

Second set, on `cbb37a5` (image `665a2ad6...`), 11 of 11 runs valid, no replacements:

- Siren, 5 runs: SIREN raised with source LIVE during the plays in 5 of 5. False alarms in the 20 s
  quiet windows: 14 (2, 4, 2, 0, 6). Runs that pass: 1 of 5 (`set2-siren-4`).
- Quiet, 3 runs: 27 false alarms (4, 10, 13). Runs that pass: 0.
- Music, 3 runs: 14 false alarms (14, 0, 0).
- Input loss: 11 of 11 showed NO_SOUND when io-snd was killed and came back LIVE, with new stream
  objects across the 10 s hold, after SLM restarted it. Blocks late and dropped: 0 and 0 in every run.

So in the second set too, room sound with no siren raised SIREN in every quiet run and in four of
five siren quiet windows. The sets differ in code, image and time of day, so their difference is not
a measured effect of the fixes.

First set (history), counted over valid runs (11 of 13; `music-1` and `music-3` invalid, replaced by
`music-r1` and `music-r2`):

- Siren, 5 runs: SIREN raised with source LIVE during the plays in 4 of 5 (in `siren-4` the state was
  already SIREN from a raise at the end of its quiet window and stayed SIREN through the plays, which
  the rule does not count as a hit). False alarms in the 20 s quiet windows: 17. Runs that pass: 0.
- Quiet, 3 runs: 29 false alarms. Runs that pass: 0.
- Music, 3 runs: 10 false alarms (0, 7, 3).
- Input loss: 11 of 11 showed NO_SOUND when io-snd was killed and came back LIVE for 10 s after SLM
  restarted it. Blocks late and dropped: 0 and 0 in every valid run.

So through io-snd in this room, a played siren coincided with a SIREN raise in 4 of 5 runs, and
room sound with no siren raised SIREN in every quiet window. During the quiet runs QNX played
nothing through the card; what the room sound was is not shown, because the recordings are private.
"No siren raises nothing" through io-snd is not claimed. Every counted run of both sets used the
override for pid 694 ("Chrome tab muted by the operator, Stephen, 2026-12-11"; in the second set
also bound to the app name Google Chrome before the run); the sampled assertion checks (at the start
and every 2 s) reported no other app playing audio in any run.

Three trial runs, not counted, are in `evidence/io-snd-live/trials/` and summed up in its README.
In the two valid trials a SIREN with source LIVE coincided with the siren played from the speaker
(seq 1880, seq 2217); both had already raised SIREN in the quiet window before the plays (1 and 4
times), and their recordings are private, so the trials do not show what caused either.

## Decisions (CHOSEN)

- mic does not depend on `po-io-snd` in SLM. A missing or dead sound card must never stop the
  warning path; with io-snd gone mic shows no input (NO_SOUND), and SLM restarts io-snd.
- The protocol's `source` stays LIVE or REPLAY. The path is shown by pullctl's label and by
  `input=` in `pullctl status`, so the dash, the phones and STATE-PROTOCOL need no change.
- The snd source is REPLAY unless `--live` is given, as the gate's is.
- `--sound` with `--secpol-boot` is refused until the policy has a type for io-snd.
- The live harness refuses to start while another app is playing audio (macOS "Playing audio"
  assertions), because unmuting the speaker for a run would play that audio in the room. It fails
  closed. `--allow-audio-pid` with `--allow-audio-app` lets exactly one pid running one named app
  through, only with a reason the log records; it was used for the counted sets, for a Chrome tab
  the operator had muted.
- Input whose 32-sample windows repeat (as QEMU's looped buffer's do) is dropped rather than judged.
  The guest calls input stale when 384 of the last 512 samples end a 32-sample window that also
  occurs in the last 4096 samples, and fresh again after 2048 samples in a row whose windows match
  nothing of the stale stretch.
  A capture that works can still fail it: exact digital silence, a constant or clipped signal, and a
  pure tone that repeats sample for sample are dropped too, and the listener then says NO SOUND, as
  it does for a lost input.

## Not done

- **Quiet-room false alarms through io-snd.** Every quiet run of both sets raised SIREN (above). Not studied:
  the recordings that would show the room sound stay private, and no setting was changed after the
  runs.
- **io-snd under the boot-time security policy.** CHOSEN: `--sound` with `--secpol-boot` is refused;
  the policy needs a type for io-snd and its driver first.
- **A host unit test for `proto::snd_device_ok`.** FORCED: `src/common/proto.h` includes
  `devctl.h`, which only QNX has. It was checked by hand on the guest (`pullctl source snd` with
  `default`, `hw:1,0`, `hw:0,10` and `plughw:0,1;x` each refused, exit 1); that check has no kept log.
- **QEMU's input with no listener.** Not fixable from our side: `dbus_read` returns old buffer
  contents when the Mac side is gone. mic now drops it (above); that is tested with the Mac side
  killed (SIGKILL), not with every way the Mac side could fail. No freshness signal from the Mac
  side is used: the guest judges only the samples it gets. Any such signal would come over the
  network from the Mac, and the warning path must not depend on the network, so none was added.
- **Known limits of the repeat check (round 4).** A loop that skips samples is not detected unless
  each skip comes with an overrun, and a loop whose samples change in every 32-sample window is not
  detected at all. Host test cases 11, 12 and 19 pin these (64-sample reads that each skip one
  sample after fresh audio: never stale; 16-sample reads that each skip one sample after a stale
  stretch: fresh again; a change every 20 samples: fresh again). The guest's capture of QEMU's
  replay showed neither (above), and io-snd reports lost periods as overruns, but io-snd is closed
  source, so that the capture path has no other skip rests on that one capture, not on its code.
- **A device lost after mic took it over.** The loader's check and the handover close the window
  between checking a device and using it; a device that dies after the network thread took it is a
  loss of a running source (NO_SOUND, as when io-snd is killed later), not a refused request. In the
  handoff test that is 6 of 8 kill points.
- **Why the media disk hung on every sound boot on 2026-12-11 evening.** The first set ran with the
  media driver and the sound driver both on IRQ 10 and its media reads worked. The fix (MSI for the
  media driver in sound images) is tested; the mechanism (edge-triggered IRQ 10 shared by two
  devices) is likely, not proven.
