# Pull Over

A prototype siren warning for Deaf and hard-of-hearing drivers: light on a dash and a buzz on a phone. So far it has been tested only with recorded sirens, in a QNX 8.0 guest under QEMU on a Mac.

Prototype, not for real-world use. It has never been fitted to a vehicle. It is advisory, not a safety system: it adds a visual and haptic warning on top of the driver's own attention to the road.

What runs today, each with a log in `evidence/target/`: the warning path (`mic`, `listener`, `pullover`), the AI check (`classifier`), the stereo stand-in (`tunes`) and the state stream for the dash and phones (`bridge`) run as separate processes on QNX 8.0. With the Rust audio gate (`pogate`) that makes seven, and all seven start by themselves from our own boot image, under their own SLM instance. In the cold-boot test (`evidence/target/doctor-green.log`), the `tests/target/doctor.sh` harness listed all seven with their priorities and sampled the gate's abilities, and `pullctl doctor` checked the warning path and the bridge and reported the optional stereo and AI check as running. The image is the QNX quickstart image plus our files, built by `tools/build_ifs_po.py`. In one cold-boot run, the test killed the stereo and a recorded siren still raised the warning (`evidence/target/wow-green.log`, with the dash stream as received in `evidence/target/wow-final-stream.jsonl`). Sound reaches the guest as recorded clips played inside it, or over io-sock through the gate, labelled REPLAY or MIXED. We have not installed QNX's sound packages (they need a myQNX login, `docs/spikes/S1.md`), so QNX's own sound stack is not used. `docs/QNX-MAP.md` lists each QNX feature with its status and log.

Work in progress for the QNX Global Hackathon (December 2026). See `docs/PREREG.md` for the pass rules written before any counted run.

## What the counted runs showed

25 counted runs (5 conditions, 5 runs each) followed the rules in `docs/PREREG.md`, which was committed before any of them. All sound was recorded. Platform: QNX 8.0 in QEMU under TCG on a Mac. Details, failures included, are in `evidence/prereg/README.md`.

- **Fault survival.** In the reference-cut case, the test killed the stereo's process (`tunes`, with `-9`) during the replay's lead-in, before the labelled siren onset. The stream showed `ref=LOST` and the warning still came in 5 of 5 normal runs, and in 15 of 15 runs across the three conditions with the stereo gate on. With the stereo killed and left down (condition stereo-kill), the recorded siren raised the warning in 5 of 5 runs.
- **A real siren under the song is the weak case.** With the song mixed in, a recorded siren met the hit rule (a warning within 8 blocks of the labelled onset) in 3 of 5 normal runs, 3 of 5 flag-only, 2 of 5 FLAT, and 1 of 5 with the stereo gate off. In the normal, flag-only and FLAT misses the warning came after the 8-block window. With the gate off, three runs raised nothing.
- **Siren alone:** a hit in 25 of 25 runs. **A song with its own siren effect:** 1 false alarm in 20 runs with the stereo gate on, and 10 in 5 runs with it off: the gate reduced the false alarms from the song's own siren, but did not stop them.
- **Scheduling: a null.** FLAT (the PREREG harness processes at priority 10, with no fixed-priority flag) had no more late or dropped blocks than normal. By the rule we wrote before the runs, we publish the null and lead with fault survival, not scheduling.
- **The AI helper.** With the AI helper stopped, the mixed-siren clip did not raise a warning in the one filmed run (`evidence/film/po-t4b-20261211T095114Z`); with the AI helper on it did, in both PO-T1 takes (`evidence/film/README.md`). In the other PO-T4 take, SLM restarted the killed AI helper, and the clip did not raise a warning then either (`evidence/film/po-t4-20261211T095012Z`). With the AI helper stopped, the siren alone still raised the warning (`evidence/target/classifier-green.log`).

The website and the in-car dash screen are in `web/`. See `web/README.md` to run them and `web/DESIGN.md` for the shared design system.

## Where QNX lives

Each line names the code and a log of it running on the QNX 8.0 guest. `docs/QNX-MAP.md` has the full table, with the status of every row.

- **Message passing:** `src/listener/main.cpp` `main()` makes its channel with `ChannelCreate` (`_NTO_CHF_FIXED_PRIORITY`, `_NTO_CHF_DISCONNECT`) through `src/qnx/channel.cpp` `make_channel()`, then serves it with `MsgReceive`, `MsgReply` and `MsgError`. `src/mic/main.cpp` writes each block to the ring, then `notify_listener()` tries to send the listener a pulse with `MsgSendPulse`. The listener also checks the ring on its own timer and can skip blocks it can no longer use. `src/classifier/main.cpp` sends its hint with `MsgSend`. Logs: `evidence/target/c2_replay.log`, `evidence/target/classifier-green.log`.
- **Resource managers** `/dev/mic` and `/dev/pullover`: `resmgr_attach` and `io_devctl()` in `src/mic/main.cpp` and `src/pullover/main.cpp`. Log: `evidence/target/c3-green.log`.
- **Timer pulses and death notices:** `src/qnx/pulse_timer.cpp` `PulseTimer::arm()` (`timer_create` with `SIGEV_PULSE_INIT`) and `src/qnx/death.cpp` `watch_deaths()` (`procmgr_event_notify_add`). Log: `evidence/target/c3-green.log`.
- **Priorities:** `src/common/priorities.h` and `src/qnx/sched.cpp` `set_fifo()`. The warning path ran at 70, 69 and 68. In the tested guest, an ordinary-user probe could set 63 and was refused at 64 (`docs/spikes/S0.md`, probe 4). Log, with `pidin`: `evidence/target/prio_busy-green.log`.
- **Ability drop:** `src/qnx/ability.cpp` `drop_privileges()` and, in the Rust gate, `gate/src/qnx_flags.c` `pogate_drop_abilities()`, both with `procmgr_ability`. Logs: `evidence/target/drop-green.log`, `evidence/target/gate-green.log`.
- **Boot image and SLM:** `tools/build_ifs_po.py` (`mkifs`), `config/ifs/po-files.txt`, `config/ifs/slm-po.xml` and `config/slm/pullover.xml`. Logs: `evidence/target/doctor-green.log` (the harness lists all seven processes after a cold boot), `evidence/target/doctor-gate-boot.log`.
- **State stream over io-sock:** `src/bridge/main.cpp` `main()`, `refresh()` and `handle()`. Log: `evidence/target/c5-green.log`.
- **The stereo-kill run:** `tests/target/wow.py`. Log: `evidence/target/wow-green.log`, with the dash stream in `evidence/target/wow-final-stream.jsonl`.

## Build and run

- **QNX version:** QNX 8.0. We build with QNX SDP 8.0 (free with a QNX Everywhere licence). In the guest, `uname -a` reports QNX 8.0.0, `x86pc x86_64`.
- **Target:** QEMU, x86_64. The QNX 8.0 x86_64 QEMU quickstart image from the SDP, with our own boot image (`ifs-po.bin`), booted by `qemu-system-x86_64` under TCG with 4 vCPUs and 4 GB on a Mac. It has not been run on hardware.
- **Toolchain:**
  - C++ processes and on-target tests: `q++ -Vgcc_ntox86_64_cxx -std=c++20 -D_QNX_SOURCE` (GCC 12.2, from the SDP), driven by `Makefile.qnx`.
  - Boot image: `mkifs` and `dumpifs` from the SDP, driven by `tools/build_ifs_po.py`. It starts from the quickstart's own buildfile and adds our files (`config/ifs/po-files.txt`) and our SLM instance (`config/ifs/slm-po.xml`, `config/slm/pullover.xml`).
  - Rust gate (`gate/`): Rust `nightly-2026-12-11`, target `x86_64-pc-qnx`, built with `-Zbuild-std` and linked with `qcc`, driven by `tools/build_gate_qnx.sh` (it pins the toolchain by its rustc commit).
  - Host: Python 3 for the guest driver and the tests, CMake, Ninja and a C++20 compiler for the host tests, and Node 22.13 or later for `web/`.

QNX SDP 8.0 has Linux and Windows host tools only. On our Mac it runs in a `linux/amd64` Ubuntu 22.04 Docker container named `qnx-dev` (the version `docs/spikes/R2.md` records for the build box). Nothing from the SDP, no QNX binary and no image is in this repo (QNX licence), so install the SDP yourself first.

1. Host tests (no QNX needed):

   ```sh
   cmake -S . -B build-host -G Ninja -DCMAKE_BUILD_TYPE=Release
   cmake --build build-host
   ctest --test-dir build-host --output-on-failure
   ```

2. Build for QNX, in a Linux x86_64 shell with the SDP and this checkout:

   ```sh
   source ~/qnx800/qnxsdp-env.sh
   make -f Makefile.qnx -j8
   tools/build_gate_qnx.sh
   cp gate/target/x86_64-pc-qnx/release/pogate build-qnx/po/pogate
   ```

3. Build the boot image. Run this where `build-qnx/po/` is in the checkout and the `qnx-dev` container is up. It sends our files into the container and runs `mkifs` there, against the quickstart image in `$HOME/qnx800/images/qemu/qemu/output`, then checks that every quickstart file is still in our image:

   ```sh
   python3 -I tools/build_ifs_po.py --out <guest folder>/ifs-po.bin
   ```

4. Boot. Prepare a copy-on-write overlay backed by the QNX quickstart disk, and put it in the guest folder as `overlay.qcow2`, beside `ifs-po.bin`. Copy `tools/qemu/run-po.sh` there as `run.sh` and run it. The serial console is `serial.sock` in that folder, and the launcher forwards Mac loopback port 8090 (`127.0.0.1:8090`) to guest port 8080, where the state stream listens.

5. Run the checks on the guest. Put `QNX_GUEST_SOCK` (the path of `serial.sock`) and the guest login in `.private/guest.env` (gitignored), then:

   ```sh
   python3 -I tests/target/run.py push
   python3 -I tests/target/run.py run doctor
   python3 -I tests/target/run.py host-py wow
   ```

   `doctor` runs the harness that lists the stack and runs `pullctl doctor` after a cold boot. `wow` is the stereo-kill run. Each writes its log to `evidence/target/`. The sound clips are built by the steps in `ml/README.md`.

The phone apps are in `mobile/ios/` and `mobile/android/`, each with its own README.

Licence: Apache-2.0. QNX is a trademark of BlackBerry Limited.
