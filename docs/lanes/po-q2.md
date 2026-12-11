# Lane PO-Q2: QNX depth

Prototype, not for real-world use. Every run is on QNX 8.0 in QEMU under TCG on a Mac, in the
lane's own guest (po-b: 2 vCPUs, 2 GB, Mac ports 2224 for ssh and 8092 for the dash stream). All
sound is recorded clips, our own songs and a test tone. Counts, states and levels of our own
software only; no timing of QNX or its parts (licence 4.6(i)). Evidence: `evidence/po-q2/`
(its README lists every green and red log).

The po-b boot image is built with `--gate-port 7272`, so its audio gate dials Mac port 7272, not
7071: it never takes the sender of another guest (the po guest's gate dials 7071). Use port 7272
for any sender aimed at po-b.

## 1. Media on its own disk, on its own bus, with its own driver

- What is new: the stereo's songs are on a second virtual disk on an AHCI (SATA) controller,
  driven by `devb-ahci`; the system disk stays on IDE under `devb-eide`. Our SLM config starts
  the driver from the boot image and repairs it after 20 s. The stereo reads each block of a
  song from the file as it plays, so the music lasts only as long as the media driver.
- Where:
  - `tools/qemu/run-po.sh`: attaches `media.img` to `-device ahci` (and takes per-guest ports,
    memory, vCPUs and MAC from the environment).
  - `tools/build_media_po.py` `main()`: builds `media.img` (QNX6, our own songs) with the SDP's
    `mkqnx6fsimg` in the build container.
  - `config/slm/pullover.xml` `po-pci`, `po-media`: `devb-ahci cam pnp,user=20:20 disk name=media
    blk automount=media0:/media:qnx6`, repaired after 20 s.
  - `config/ifs/po-sdp-files.txt`: `devb-ahci` in `/proc/boot`.
  - `src/tunes/main.cpp` `fill_stream()`, `open_next()`, `go_silent()`; `src/common/wav.h`
    `open_stream()`, `read_stream()` (host test `tests/host/test_wav_stream.cpp`).
- Evidence: `tests/target/po_q2_media.sh`.
  - Green, boot stack: `evidence/po-q2/po_q2_media-boot.log`. Before the kill the stereo played
    32 of 32 blocks with sound; after `kill -9` of devb-ahci, 48 of 48 were silent, tunes logged
    a failed read, `/dev/pullover` went from 1229 to 1315 blocks with the same listener, mic
    and pullover pids, a recorded siren raised SIREN with the media driver still down, then SLM
    started a new devb-ahci, `/media` came back and the stereo played 32 of 32 blocks again.
  - Green, test stack: `evidence/po-q2/po_q2_media-stream.log` (the same checks, 48 of 48 silent,
    blocks 86 to 170).
  - Red: `evidence/po-q2/po_q2_media-red.log` (tunes loads its songs whole, the old mode): after
    the kill 0 of 48 blocks were silent, so the "music stops" check fails.

## 2. The alert stack in the boot image, not waiting for the system disk

- What is new: everything the alert stack loads is in the boot image. Its one missing library,
  libc++, is in `/proc/boot/po-lib/` (from the SDP), and our SLM instance's library path names
  only the boot image (`/proc/boot/po-lib:/proc/boot`), so no other program on the system changes
  the libc++ it loads. Our SLM instance waits only for slogger2, not for the root file system.
  `po-net` now waits up to 300 s for io-sock, since the stack starts earlier.
- Where: `tools/build_ifs_po.py` (INNER: the SDP rows; `main()`: the well-formed XML check, a
  work folder per build), `config/ifs/po-sdp-files.txt`, `config/ifs/slm-po.xml` (`po-slm`:
  `<SLM:depend>slog2`, `<SLM:envvar clear="login">`).
- Evidence: `tests/target/po_q2_noroot.sh`. From a root shell that uses only `/proc/boot`, it
  pauses the system's own SLM (it would restart the disk driver and mount the disk again at
  once), kills `devb-eide`, then kills the listener.
  - Green: `evidence/po-q2/po_q2_noroot.log`. The listener's library path was
    `/proc/boot/po-lib:/proc/boot`; after the kill `/system` no longer answered, SLM started a new
    listener (pid 28679 to 987174), the state was LISTENING with it, and a siren clip from RAM
    raised SIREN; `/system` still did not answer at the end.
  - Red: `evidence/po-q2/po_q2_noroot-red.log` (the git main image): after the same kill no new
    listener came ("Could not load library libc++.so.2"), and no SIREN.
  - The image build: `evidence/po-q2/boot-image.log`.

## 3. A security policy (secpol)

- What is new: `config/secpol/pullover.policy`, compiled by `tools/build_ifs_po.py` with the
  SDP's `secpolcompile` into `/proc/boot/secpol.bin`, with `secpolpush` in the boot image. The
  listener, mic, the AI check and the stereo get types; the listener's channel takes the
  listener's type. The AI check's type may connect to it, the stereo's may not, although both
  run as user 1000. `src/qnx/ability.cpp` `drop_privileges()`: for a typed process the drop
  check accepts the policy's refusal (EACCES), because the policy decides a path attach before
  any ability. `tests/target/po_secpol.cpp` makes the connection the policy decides.
- Evidence: `tests/target/po_q2_secpol.sh`. The kernel logs each refused connection as a
  security event (`tracelogger -a`); the log prints those events without time stamps.
  - Green: `evidence/po-q2/po_q2_secpol.log`. `pidin` shows the four types; LISTENING with
    ai=ON; po_secpol as user 1000 in the AI check's type connected, in the stereo's type it was
    refused (EPERM); the kernel logged `CHANNEL_CONNECT ... DENY as non-root` for that process
    and the listener's type; no such event for mic; a siren raised SIREN with the policy in
    force.
  - Red: `evidence/po-q2/po_q2_secpol-red.log` (no policy pushed): po_secpol as user 1000, with
    no type, connected to the listener (`connect=ok`).
- Not done (FORCED): the policy is not pushed at boot. Once any policy is in force, SLM refuses
  to start a component with no security type ("No secpol type specified ... Security type
  invalid"). The quickstart system's own SLM components (pci-server, the disk drivers, io-sock,
  the serial console) have no types, so with the policy pushed early the guest did not finish
  booting: our SLM instance could not register, pci-server failed, `/dev/ser1` never came up.
  Pushing it at boot needs a type and a set of rules for every component of the system (QNX's
  `mkqnximage --secpol` route with `secpolgenerate`), which this lane did not build. The test
  pushes it after boot and starts the four typed processes with `on -T`; after a push, the guest
  must be rebooted before SLM can restart untyped components.
- Found while building it: an untyped process gets no ability from a policy, and reaching a
  typed channel is an ability (`channel_connect`), so under this policy a process that is not
  root and has no type cannot reach the listener or mic (for example `pullctl doctor` without
  sudo, or a shell's `[ -e /dev/mic ]`).

## 4. tracelogger with our own events

- What is new: the listener, pullover and tunes each send a string event to the kernel trace
  when their state changes (codes 400 to 403). `TraceEvent(_NTO_TRACE_INSERTUSRSTREVENT)` needs
  no ability and is dropped when no tracelogger runs.
- Where: `src/qnx/trace.cpp` `trace_event()`, codes in `src/common/proto.h`; calls in
  `src/listener/main.cpp` `judge()` and the no-block path, `src/pullover/main.cpp` `refresh()`,
  `src/tunes/main.cpp` `play()` (duck) and `go_silent()`, `open_next()` (media).
- Evidence: `tests/target/po_q2_trace.sh` runs `tracelogger` with the kernel's own classes off
  and prints our events in order with their counts. The raw trace stays in the guest.
  - Green: `evidence/po-q2/po_q2_trace.log`: 12 of our events; one warning in order: listener
    SIREN (event 4), pullover SIREN (5), tunes duck on (6), tunes duck off (9).
  - Red: `evidence/po-q2/po_q2_trace-red.log` (the git main programs): 0 of our events.

## 5. SLM repairs the stereo

- What is new: `config/slm/pullover.xml` `po-tunes`: `<SLM:repair backoff="60">restart`. The
  60 s pause keeps a stereo that crashes at once from looping, and keeps the "stereo is gone"
  window that `tests/target/wow.py` checks (its kill-to-check steps take well under 60 s; wow.py
  was not re-run in this lane, it targets the po guest's port 8090).
- Evidence: `tests/target/po_q2_tunes_repair.sh` on the boot stack.
  - Green: `evidence/po-q2/po_q2_tunes_repair.log`: after `kill -9` a siren raised SIREN while
    no tunes ran, SLM then started a new tunes (pid 28684 to 2945060) that played 32 of 32
    blocks, and the warning path kept its pids while `/dev/pullover` went from 47 to 1119 blocks.
  - Red: `evidence/po-q2/po_q2_tunes_repair-red.log` (the git main image): no new tunes after
    120 s.

## 6. The duck at the stereo's output

- What is new: `tests/target/po_refmon.cpp` reads every block the stereo plays (`/po_ref`, the
  same block tunes sends to the speaker path) with the duck flag, and prints runs of blocks with
  their median level. `src/tunes/main.cpp` `PO_TUNES_DUCK_GAIN` and `Makefile.qnx`
  `tunes_noduck`: a mutant with no duck, for the red run only.
- Evidence: `tests/target/po_q2_duck.sh` (a steady 440 Hz tone, so a level change is the duck).
  - Green: `evidence/po-q2/po_q2_duck.log`: 58 blocks at -15.0 dBFS, 41 blocks with the duck
    flag at -29.0 dBFS, then 161 blocks back at -15.1 dBFS.
  - Red: `evidence/po-q2/po_q2_duck-red.log` (the no-duck mutant): -15.0, -15.1, -15.1 dBFS.

## After merging main

Main took the PO-ML lane's listener and detector changes while this lane ran. Commit 99f0ae0
merges main (the listener keeps both PO-ML's new `step()` input and our trace event), and all
seven green runs passed again on that build: `evidence/po-q2-merge/` (boot image 26f700ab...).

## Review

Three Codex rounds (read-only, pinned bases 9d98387, c5c9649, 21aaacc). Round 1: 15 findings;
fixed: an unreadable song could keep the playlist silent, a file that ends early read as a song
end, a chunk size could wrap the WAV parser, SLM's own 50 s wait limit would have cut the 300 s
`waitfor`s, a gate port outside 1 to 65535, and nine test weaknesses (checks that matched a
`block_state=SIREN`, an earlier run's log line, any process's DENY, a reused trace file, an order
the code does not promise). Round 2: four (one product: less than one frame before an early end;
three tests), all fixed. Round 3: two test findings, fixed in one batch without a fourth round.
Kept, and why:
- tunes reads its media on its block thread. If the media driver stops answering without dying,
  tunes stalls (it does not go silent) until the driver dies or answers. The warning path never
  waits for tunes, and the listener then sees the stereo's reference stop and reports it LOST.
- For a typed process the drop check confirms the policy's refusal of a path attach (EACCES),
  not the ability lock; the policy grants those types no pathspace ability
  (`src/qnx/ability.cpp`).

## Seen in these runs, not changed here

- A recorded song or traffic clip looped into the microphone with no siren raised SIREN about
  once in 45 s (one `pullctl watch 45` each, during development, not a counted run). The tests
  here count a warning only from an event with a siren pattern (wail, yelp) and pullctl's own
  verdict. For the detection lanes.
- After the no-root test restarts the listener, the AI check does not show as connected to the
  new listener (`ai=OFFLINE classifier=0` in `po_q2_noroot.log`). Not followed up: whether the
  AI check reconnects to a restarted listener at all, with or without the system disk, is for
  the AI check's owner to look at.
- In `po_q2_tunes_repair.log` the restarted stereo played its 32 blocks with the duck flag on
  (`duck_on=32`): a warning was up then, most likely another song-loop SIREN as above.

## For the other lanes

- A guest booted from an image built at this branch has a silent stereo unless `media.img` is
  attached: `po-tunes` now plays `/media/tunes` only. Build it with
  `python3 -I tools/build_media_po.py --out <guest dir>/media.img`; `run-po.sh` attaches it.
- `tests/target/lib.sh` `po_stop` now also stops `devb-ahci`, and `po_start_supervised` keeps the
  boot image's `devb-ahci` (it drops `po-media` on an image without it).
- `tests/target/run.py` takes `--dir <folder under evidence>` and `--args`, and pushes the SDP's
  `traceprinter` and a test tone.
