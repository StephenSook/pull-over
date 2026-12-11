# Where QNX lives in Pull Over

This map lists each QNX 8.0 feature Pull Over uses, the file and function that holds it (or will), and what a driver sees because of it.

- Target: QNX 8.0 (x86_64) in QEMU on a Mac. Prototype, not for real-world use.
- Status words:
  - PLANNED: not built yet. File and function names are the planned names and can change.
  - WIRED: built, the code is in the repo, and a committed log in `evidence/` shows it ran. The row then links the commit and the log.
  - CUT: dropped. The row says why.
- A row moves to WIRED only with its commit link and its evidence log.

## Map

| QNX feature | File and function (planned names for PLANNED rows) | What the driver sees | Status | Commit and log |
|---|---|---|---|---|
| Message passing: a channel with the fixed-priority, disconnect and unblock flags (`ChannelCreate`, `MsgReceive`, `MsgReply`) | `src/qnx/channel.cpp` `make_channel()`, used in `src/listener/main.cpp` `main()` | The warning comes up when a siren is heard | WIRED | 3556f8a, `evidence/target/c2_replay.log` |
| Duck flag to the stereo in shared memory (`/po_dir`; a pulse was planned, but spike S0 showed a pulse across uids is refused) | `src/listener/main.cpp` `set_duck()`, read in `src/tunes/main.cpp` `play()` | The music turns down while the warning is up | WIRED | 3556f8a, `evidence/target/c4-green.log` |
| Timer pulses for the audio blocks (`timer_create` with `SIGEV_PULSE`) | `src/qnx/pulse_timer.cpp` `PulseTimer::arm()`, used in `src/mic/main.cpp` `on_tick()` | Sound is checked in a steady stream of small blocks; a gap shows NO SOUND | WIRED | 3556f8a, `evidence/target/c2_replay.log`, `evidence/target/c3-green.log` |
| Resource manager `/dev/mic` (`resmgr_attach`, `iofunc_*`) | `src/mic/main.cpp` `main()` (attach), `io_devctl()` | The listener reads sound from one known place | WIRED | 3556f8a, `evidence/target/c2_replay.log` |
| Resource manager `/dev/pullover` with an age lease | `src/pullover/main.cpp` `main()` (attach), `io_devctl()`, `decide()` | The dash and the phone show the state from QNX. If the state service stops, the bridge sends STATE_DOWN and the screen is never blank | WIRED | 3556f8a, `evidence/target/c3-green.log`; c947bff, `evidence/target/c5-green.log` |
| Disconnect notice and age lease for a stopped listener | `src/pullover/main.cpp` `on_death()`, `decide()` | A crash shows RESTARTING with the last-heard age. A hang shows HELD with a growing age | WIRED | 3556f8a, `evidence/target/c3-green.log` |
| Separate processes for the stereo and the AI check | `src/tunes/main.cpp`, `src/classifier/main.cpp`, `src/listener/main.cpp` | The stereo or the AI check can stop and the warning keeps working. With the AI check down, the dash says "AI check offline, warnings still work" | WIRED | 3556f8a, `evidence/target/classifier-green.log`; b3f89df, `evidence/target/c4-green.log` (part 4) |
| Real-time priorities (`SCHED_FIFO`, explicit scheduling) | `src/common/priorities.h`, `src/qnx/sched.cpp` `set_fifo()`; table in `docs/PRIORITIES.md` | The warning stays on time while other work loads the system. The table matches `pidin` | WIRED | 3556f8a, `evidence/target/c2_replay.log` (`pidin` as root) |
| Priority-inheritance mutex (`PTHREAD_PRIO_INHERIT`) | `src/qnx/sched.cpp` `PiMutex` | No visible effect; it keeps a lower-priority holder from stalling the warning path | PLANNED | |
| Shared memory rings (`/dev/shmem`) | `src/qnx/shm.cpp` `create_ring()`, `open_ring()`, used by `mic`, `listener` and `tunes` | The listener hears what the microphone wrote, and knows what the stereo is playing | WIRED | 3556f8a, `evidence/target/c2_replay.log`; b3f89df, `evidence/target/c4-green.log` |
| Boot image (`mkifs`) with our SLM config | `tools/build_ifs_po.py` (the quickstart buildfile plus `config/ifs/po-files.txt` and `config/ifs/slm-po.xml`), booted by `tools/qemu/run-po.sh` | At power-on the alert stack starts by itself from the boot image under its own SLM instance, and `pullctl doctor` says it is up. It loads libc++ from the system disk, so it starts after the root file system | WIRED | 38c9842, `evidence/target/doctor-green.log`, `evidence/boot/cold-boot-doctor.log` (`evidence/target/doctor-red.log`: the stock image) |
| Media on its own virtual disk with its own disk driver | `tools/qemu/run-po.sh` and `tools/build_ifs_po.py` | When the media disk driver stops, the music stops and the warning stays | PLANNED | |
| SLM start order and restart | `config/slm/pullover.xml` | A crashed listener comes back by itself, with a new process ID. Shown under our own `slm` instance; starting from the boot image is the boot-image row | WIRED | 3556f8a, `evidence/target/c3-green.log` |
| Ability drop (`procmgr_ability`) in the network gate | `gate/src/main.rs` `drop_abilities()` (fallback `gate-cpp/main.cpp`) | Nothing on the dash; a refused action is logged as `EPERM` | PLANNED | The Rust gate's drop holds, but it also takes away io-sock's `network/jailroot`, so every dial after it gets `EPERM` and no audio passes (`evidence/target/gate-red.log`, `evidence/target/dial-rootcause.log`). Not in the boot image's SLM until a gate passes `tests/target/gate.py` |
| Security policy (secpol) | `config/secpol/` | Nothing on the dash. Kept only if one allow and one deny are shown on our own image | PLANNED | |
| slog2 logging | `src/qnx/slog2.cpp` `Log::init()` | Logs of our own events, readable with `slog2info` | PLANNED | |
| tracelogger, our own events only | `src/qnx/trace.cpp` `trace_event()` | The order of our own events in a run | PLANNED | |
| io-sock: state stream to the dash and phones | `src/bridge/main.cpp` `refresh()`, `handle()` (protocol in `docs/STATE-PROTOCOL.md`) | The dash and the phone update live. If the link drops they show "link lost" and QNX keeps warning | WIRED | c947bff, `evidence/target/c5-green.log` |
| io-sock: sound in from the host | `gate/src/main.rs` `read_frames()`; `mic`'s gate source reads it on 127.0.0.1:7072 | Sound from the Mac reaches `/dev/mic` after the gate checks each frame | PLANNED | Blocked by the gate's dial `EPERM` (row above). `mic`'s side is in place and refuses any other address (`evidence/target/micsrc-green.log`) |
| io-snd sound stack | `src/tunes/main.cpp`, `src/mic/main.cpp` | The stereo plays and the microphone records through QNX's own sound stack | CUT | Spike S1 failed: `io-snd` runs on the image but has no driver for a virtual sound card, and the SDP sound packages need a myQNX login (`docs/spikes/S1.md`). Sound reaches the guest over io-sock instead. |
