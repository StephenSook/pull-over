# Pull Over architecture

Pull Over runs in a QNX 8.0 guest. The guest decides the warning. The dash and phones show the state sent by the guest. Prototype, not for real-world use.

```mermaid
flowchart LR
  clip[Recorded clip] --> mic[mic] --> ring[/"/po_mic"/] --> listener[listener]
  ring --> classifier[classifier] -->|Hint| listener
  tunes[tunes] --> ref[/"/po_ref"/] --> listener
  listener --> state[/"/dev/pullover"/] --> bridge[bridge]
  bridge -->|GET /state| display[Dash and phones]
```

## Processes and priorities

| Process | Priority | What it does |
| --- | ---: | --- |
| `mic` | 70 | `main` attaches the `/dev/mic` resource manager. `io_devctl` selects the audio source. `on_tick` calls `produce` to write audio to the `/po_mic` shared ring. [Code](../src/mic/main.cpp) |
| `listener` | 69 | `drain` reads the ring. `judge` checks the audio for a siren and can use the stereo reference from `/po_ref`. `publish` sends `DCMD_PO_UPDATE` to the state service. [Code](../src/listener/main.cpp) |
| `pullover` | 68 | `main` attaches the `/dev/pullover` resource manager. `io_devctl` checks who sent each warning update. It serves state with `DCMD_PO_GET`. `on_tick` checks whether the state is still fresh. [Code](../src/pullover/main.cpp) |
| `pogate` | 40 | `read_frames` checks framed network audio. `forward` sends accepted PCM samples to `mic` over loopback TCP when that input is selected. The first counted runs use replay instead. The live runs send the Mac microphone through it, labelled LIVE. [Code](../gate/src/main.rs) · [Counted run harness](../tests/target/prereg_run.sh) · [Live runs](../evidence/live/README.md) |
| `bridge` | 35 | `read_view` reads `/dev/pullover` with `DCMD_PO_GET`. `refresh` prepares state and sends it with `sse_send`. [Code](../src/bridge/main.cpp) |
| `classifier` | 20 | Reads audio from the shared ring and sends a hint with `send`. The listener uses hints to lower its threshold only when its own signal check finds a candidate. [Classifier](../src/classifier/main.cpp) · [Listener](../src/listener/main.cpp) |
| `tunes` | 12 | `on_tick` publishes the stereo reference and reads the shared duck flag to lower the level. [Code](../src/tunes/main.cpp) |

The C++ processes in the table request `SCHED_FIFO` through `set_fifo`. System Launch and Monitor (SLM) starts `pogate` at priority 40 with round-robin scheduling. The counted tests also run `po_floodgen` at priority 30, or 10 in FLAT. [Priority constants](../src/common/priorities.h) · [Scheduling wrapper](../src/qnx/sched.cpp) · [SLM settings](../config/slm/pullover.xml) · [Load generator](../tests/target/po_floodgen.cpp)

## Channels and resource managers

QNX pulses tell a process that it has work to do. A `PulseTimer::arm` timer sends a pulse to `mic`. After `mic` writes an audio block, `notify_listener` calls `MsgSendPulse`. Audio samples stay in the shared ring. [Timer](../src/qnx/pulse_timer.cpp) · [mic](../src/mic/main.cpp)

`listener` receives pulses and classifier messages with `MsgReceive` on `po_listener`. Its channel uses `_NTO_CHF_FIXED_PRIORITY` and `_NTO_CHF_DISCONNECT`. The first flag keeps the listener at its own priority while it handles a hint. The second lets it see when the classifier disconnects. [Channel setup](../src/listener/main.cpp#L508) · [Receive loop](../src/listener/main.cpp#L553)

The resource managers are guest services that appear as device paths. `mic` uses a plain channel. `pullover` normally uses a fixed-priority channel. `PULLOVER_FLAT=1` and `PULLOVER_NOFIXED=1` turn off the fixed-priority flag on the listener and state service. [mic setup](../src/mic/main.cpp#L983) · [pullover setup](../src/pullover/main.cpp#L382) · [Priority switches](../src/common/priorities.h)

## Boot and restart

`tools/build_ifs_po.py` adds the files in `po-files.txt` and `po-sdp-files.txt` to `/proc/boot` and builds `ifs-po.bin` with `mkifs`. The system SLM starts the Pull Over SLM instance at `/dev/slm-po` once slogger2 is up. It does not wait for the root file system: every program and library the alert stack needs is in the boot image, with libc++ in `/proc/boot/po-lib`, the only folder on the instance's library path besides `/proc/boot`. The image also carries `devb-ahci` for the stereo's media disk and our compiled security policy (`secpol.bin`). On the default image the policy is not pushed at boot: the quickstart system's own components have no security type, and SLM refuses to start them once a policy is in force. Only the test `tests/target/po_q2_secpol.sh` pushes it, after boot. An opt-in image, built with `--secpol-boot`, pushes it in the boot script before the system's SLM starts and gives every SLM component a type from `config/secpol/slm-types.txt`. [Policy from boot](../evidence/po-secboot/README.md) · [Image builder](../tools/build_ifs_po.py) · [File list](../config/ifs/po-files.txt) · [SDP file list](../config/ifs/po-sdp-files.txt) · [System SLM snippet](../config/ifs/slm-po.xml) · [Listener restart with the system disk gone](../evidence/po-q2/po_q2_noroot.log)

`po_shm_init` creates the shared memory objects first. The app components depend on it. The bridge and gate also depend on `po-net`, which runs `waitfor` on `/dev/socket`. The warning path has no network startup dependency. `po-media` starts `devb-ahci`, which mounts the stereo's media disk at `/media`, and SLM restarts it after a pause if it dies. SLM also restarts `tunes` after a pause if it exits. The committed listener restart test shows `RESTARTING` followed by `LISTENING` from a new process. [Shared memory setup](../src/po_shm_init/main.cpp) · [App SLM config](../config/slm/pullover.xml) · [Cold boot](../evidence/target/doctor-green.log) · [Restart test](../evidence/target/c3-green.log) · [Media driver test](../evidence/po-q2/po_q2_media-boot.log) · [Stereo repair test](../evidence/po-q2/po_q2_tunes_repair.log)

`mic`, `listener`, `pullover` and `bridge` call `drop_privileges` after setup. The gate applies its own ability mask through `pogate_drop_abilities`. [C++ ability policy](../src/qnx/ability.cpp) · [Gate ability policy](../gate/src/qnx_flags.c) · [Target log](../evidence/target/drop-green.log)

## What the dash and phones read

`bridge` serves JSON state over `GET /state` as Server-Sent Events (SSE). Each `state` event carries the warning, audio source, stereo reference status and AI status. The bridge also sends `heartbeat` events and offers a single snapshot at `GET /state.json`. [Bridge handler](../src/bridge/main.cpp#L521) · [State protocol](STATE-PROTOCOL.md)

The dash reads the stream in `connect`. The iOS core uses `StateStreamClient.connectOnce`. Android uses `CarClient.stream`. In replay mode, the dash reads saved state from the replay index and files. [Dash stream](../web/dash/src/transport.ts) · [Dash replay](../web/dash/src/main.ts) · [iOS stream](../mobile/ios/PullOverCore/Sources/PullOverCore/StateStreamClient.swift) · [Android stream](../mobile/android/app/src/main/java/com/stephensookra/pullover/CarClient.kt)

## Known limits

- `pullctl replay --expect` uses the last state the listener judged. If the listener is stopped or starved near the end of a clip, it can skip the last block as too old. The verdict then comes from the block before it. ([Verdict](../src/pullctl/main.cpp) · [Skipped blocks](../src/listener/main.cpp))
- `pullctl replay` does not check that the last block came from its own clip. If another source is chosen while the clip plays, the verdict can come from that source. ([Verdict](../src/pullctl/main.cpp))
- The listener does not judge the first block ever written to an empty microphone ring. It starts with the second one. ([First look at the ring](../src/listener/main.cpp))
