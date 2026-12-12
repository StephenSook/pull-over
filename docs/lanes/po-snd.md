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
  needs `libasound.so.5` to start.
- `src/mic/main.cpp` `snd_step`, `snd_label`, `push_samples`, `net_main`, `io_devctl`: a new source,
  `kMicSnd` (`src/common/proto.h`), that reads card 0's capture (default `hw:0,1`), 16 kHz stereo,
  mixed to mono. Like the gate source it is REPLAY unless `--live` is given. mic logs
  `snd source hw:0,1 connected (LIVE (io-snd))` when it connects.
- `src/pullctl/main.cpp` `input_name`, `mic_input`, `print_view`: `pullctl source snd [device]
  [--live]`. The line pullctl prints ends with `label="LIVE (io-snd)"` (or `"LIVE (gate)"` for the
  gate), and `pullctl status` ends with `input=io-snd|gate|tcp|wav|none`. `proto::snd_device_ok`:
  only `hw:0,N` and `plughw:0,N` are accepted, by pullctl and by mic.
- `src/tunes/main.cpp` `snd_main`, `queue_block`: with `PO_SND=<device>` (`plughw:0,0`, the card's
  playback) a thread at the stereo's priority also plays each block through io-snd; it retries every
  2 s while the device is missing.
- `tests/target/po_snd.cpp`: `po_snd play <dev> <Hz> <s>` and `po_snd capture <dev> <s> [wav]`
  (counts 64 ms blocks against the capture's own window).
- `host/qemu_dbus_audio.py`: the Mac side of QEMU's sound card (below). `host/tone_check.py --fixed`.
- `tests/target/snd_check.py` (devices, digital, acoustic) and `tests/target/live_snd.py` (live room
  runs).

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
   guest records old audio from QEMU's input buffer. A trial run raised SIREN again and again after
   the Mac side stopped. The live harness therefore stops capture in QNX (`pullctl source none`)
   before the Mac side stops, and tests input loss by killing io-snd instead.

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

The boot image in every log (`ifs-po.bin`, SHA-256 `dc31d737...`) was rebuilt from the committed
tree: every file compared (`mic`, `tunes`, `pullctl`, `po_snd`, `listener`, `pullover`,
`classifier`, `bridge`, `pogate`, `io-snd`, `libasound.so.5`, the driver, `io-snd-run.sh`,
`pullover.xml`) is byte-identical to the one in the running image. The image file itself differs.

## Live room runs through io-snd

Protocol: `docs/PREREG-AMENDMENT-2026-12-11-snd.md`, committed before any counted run. Results:
`evidence/io-snd-live/`.

No counted run yet (see Not done). Three trial runs, not counted, are in
`evidence/io-snd-live/trials/` and summed up in `evidence/io-snd-live/README.md`. In the two valid
trials the siren played from the speaker was heard through io-snd and raised SIREN with source LIVE
(seq 1880, seq 2217), and in `trial-siren-3` killing io-snd showed NO_SOUND and SLM brought the input
back LIVE. Both valid trials also raised SIREN in the quiet window (1 and 4 times). Right after
`trial-siren-3`, macOS showed Google Chrome playing audio, which the unmuted speaker would have
played into the room; that is why the harness now refuses to run while another app plays audio.

One harness commit came after the amendment and before any counted run, `aca52a5`: the recordings
became private new files, and the harness removes the previous run's copies first. No window, count,
check or pass rule changed.

## Decisions (CHOSEN)

- mic does not depend on `po-io-snd` in SLM. A missing or dead sound card must never stop the
  warning path; with io-snd gone mic shows no input (NO_SOUND), and SLM restarts io-snd.
- The protocol's `source` stays LIVE or REPLAY. The path is shown by pullctl's label and by
  `input=` in `pullctl status`, so the dash, the phones and STATE-PROTOCOL need no change.
- The snd source is REPLAY unless `--live` is given, as the gate's is.
- `--sound` with `--secpol-boot` is refused until the policy has a type for io-snd.
- The live harness refuses to start while another app is playing audio (macOS "Playing audio"
  assertions), because unmuting the speaker for a run would play that audio in the room.

## Not done

- **The counted live room set** (siren-1 to 5, quiet-1 to 3, music-1 to 3). FORCED: Google Chrome
  held a macOS "Playing audio" assertion from about 20:22 EST to at least 20:54 on 2026-12-11, and
  the harness refuses to unmute the speaker while another app plays audio. Needs: that audio
  stopped, guest `po-snd` on the sound image, the Mac audio lock free, then the eleven commands in
  `evidence/io-snd-live/README.md`. So "siren gives SIREN, no siren raises nothing, music reported"
  through io-snd is not claimed yet.
- **io-snd under the boot-time security policy.** CHOSEN: `--sound` with `--secpol-boot` is refused;
  the policy needs a type for io-snd and its driver first.
- **A host unit test for `proto::snd_device_ok`.** FORCED: `src/common/proto.h` includes
  `devctl.h`, which only QNX has. It was checked by hand on the guest (`pullctl source snd` with
  `default`, `hw:1,0`, `hw:0,10` and `plughw:0,1;x` each refused, exit 1); that check has no kept log.
- **QEMU's input with no listener.** Not fixable from our side: `dbus_read` returns old buffer
  contents when the Mac side is gone. The harness works around it (above); a real outage on the Mac
  side would look like old audio to QNX, not like silence.
