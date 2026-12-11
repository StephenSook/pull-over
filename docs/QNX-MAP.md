# Where QNX lives in Pull Over

This map lists each QNX 8.0 feature Pull Over uses, the file and function that will hold it, and what a driver sees because of it.

- Target: QNX 8.0 (x86_64) in QEMU on a Mac. Prototype, not for real-world use.
- Status words:
  - PLANNED: not built yet. File and function names are the planned names and can change.
  - WIRED: built, the code is in the repo, and a committed log in `evidence/` shows it ran. The row then links the commit and the log.
  - CUT: dropped. The row says why.
- A row moves to WIRED only with its commit link and its evidence log.

## Map

| QNX feature | Planned file and function | What the driver sees | Status | Commit and log |
|---|---|---|---|---|
| Message passing: a channel with the fixed-priority and disconnect flags (`ChannelCreate`, `MsgReceive`, `MsgReply`) | `src/qnx/channel.cpp` `Channel::create()`, used in `src/listener/main.cpp` `main()` | The warning comes up when a siren is heard | PLANNED | |
| Duck flag to the stereo in shared memory (`/po_dir`; a pulse was planned, but spike S0 showed a pulse across uids is refused) | `src/listener/main.cpp` `set_duck()`, read in `src/tunes/main.cpp` `play()` | The music turns down while the warning is up | WIRED | 3556f8a, `evidence/target/c4-green.log` |
| Timer pulses for the audio blocks (`timer_create` with `SIGEV_PULSE`) | `src/qnx/pulse_timer.cpp` `PulseTimer::arm()`, used in `src/mic/main.cpp` | Sound is checked in a steady stream of small blocks; a gap shows NO SOUND | PLANNED | |
| Resource manager `/dev/mic` (`resmgr_attach`, `iofunc_*`) | `src/qnx/resmgr.cpp`, `src/mic/main.cpp` `attach_dev_mic()` | The listener reads sound from one known place | PLANNED | |
| Resource manager `/dev/pullover` with an age lease | `src/pullover/main.cpp` `attach_dev_pullover()`, `renew_lease()` | The dash and the phone show the state from QNX. If the state service stops, the screen says STATE SERVICE DOWN and is never blank | PLANNED | |
| Disconnect notice and age lease for a stopped listener | `src/pullover/main.cpp` `on_disconnect()`, `check_age()` | A crash shows RESTARTING with the last-heard age. A hang shows HELD with a growing age | PLANNED | |
| Separate processes for the stereo, its media disk driver and the AI check | `src/tunes/main.cpp`, `src/classifier/main.cpp`, `src/listener/main.cpp` | The stereo, its disk driver or the AI check can stop and the warning keeps working. With the AI check down, the dash says "AI check offline, warnings still work" | PLANNED | |
| Real-time priorities (`SCHED_FIFO`, explicit scheduling) | `src/common/priorities.h`, `src/qnx/sched.cpp` `set_fifo()`; table in `docs/PRIORITIES.md` | The warning stays on time while other work loads the system. The table matches `pidin` | PLANNED | |
| Priority-inheritance mutex (`PTHREAD_PRIO_INHERIT`) | `src/qnx/sched.cpp` `PiMutex` | No visible effect; it keeps a lower-priority holder from stalling the warning path | PLANNED | |
| Shared memory rings (`/dev/shmem`) | `src/qnx/shm.cpp` `ShmRing`, used by `mic`, `listener` and `tunes` | The listener hears what the microphone wrote, and knows what the stereo is playing | PLANNED | |
| Boot image (`mkifs` buildfile) | `config/ifs/pullover.build` | The warning path starts from the boot image, so it does not depend on the media disk | PLANNED | |
| Media on its own virtual disk with its own disk driver | QEMU run script and `config/ifs/pullover.build` | When the media disk driver stops, the music stops and the warning stays | PLANNED | |
| SLM start order and restart | `config/slm/pullover.xml` | A crashed listener or stereo comes back by itself, with a new process ID | PLANNED | |
| Ability drop (`procmgr_ability`) in the network gate | `gate/src/main.rs` `drop_abilities()` (fallback `gate-cpp/main.cpp`) | Nothing on the dash; a refused action is logged as `EPERM` | PLANNED | |
| Security policy (secpol) | `config/secpol/` | Nothing on the dash. Kept only if one allow and one deny are shown on our own image | PLANNED | |
| slog2 logging | `src/qnx/slog2.cpp` `Log::init()` | Logs of our own events, readable with `slog2info` | PLANNED | |
| tracelogger, our own events only | `src/qnx/trace.cpp` `trace_event()` | The order of our own events in a run | PLANNED | |
| io-sock: state stream to the dash and phones | `src/bridge/main.cpp` `serve_state()` (protocol in `docs/STATE-PROTOCOL.md`) | The dash and the phone update live. If the link drops they show "link lost" and QNX keeps warning | PLANNED | |
| io-sock: sound in from the host | `gate/src/main.rs` `read_frames()` | Sound from the Mac reaches `/dev/mic` after the gate checks each frame | PLANNED | |
| io-snd sound stack | `src/tunes/main.cpp` `open_pcm()`, `src/mic/main.cpp` `open_capture()` | The stereo plays and the microphone records through QNX's own sound stack. Kept only if the audio spike passes | PLANNED | |
