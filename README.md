# Pull Over

Deaf and hard-of-hearing drivers see when an ambulance is coming, even with the music loud or the car stereo crashed.

Prototype, not for real-world use. It has never been fitted to a vehicle. It is advisory, not a safety system: it adds a visual and haptic warning and never replaces the driver's own attention to the road.

What runs today, each with a log in `evidence/target/`: the warning path (`mic`, `listener`, `pullover`), the AI check (`classifier`), the stereo (`tunes`) and the state stream for the dash and phones (`bridge`) run as separate processes on QNX 8.0, in a QNX guest under QEMU on a Mac. All seven, with the Rust audio gate (`pogate`), start by themselves from our own boot image, under their own SLM instance, and `pullctl doctor` checks them after a cold boot (`evidence/target/doctor-green.log`, which lists all seven with their priorities); the image is the QNX quickstart image plus our files, built by `tools/build_ifs_po.py`. From a cold boot, the stereo can be killed and the warning still comes up (`evidence/target/wow-green.log`, with the dash stream as received in `evidence/target/wow-final-stream.jsonl`). Sound reaches the guest as recorded clips played inside it, or over io-sock through the gate, labelled REPLAY or MIXED. We have not installed QNX's sound packages (they need a myQNX login; `docs/spikes/S1.md`), so QNX's own sound stack is not used. `docs/QNX-MAP.md` lists each QNX feature with its status and log.

Work in progress for the QNX Global Hackathon (December 2026). See `docs/PREREG.md` for the pass rules written before any counted run.

## What the counted runs show

`docs/PREREG.md` set the pass rules before any counted run. The 25 runs (5 conditions, 5 runs each, counts only, recorded sound, in this QEMU guest on a Mac) are in `evidence/prereg/`, with the per-run rows and everything that differs from PREREG's text.

- **The warning survives faults.** With the stereo killed, a recorded siren raised the warning in every run. When the stereo's reference was cut mid-run, the screen showed it as lost and the siren still raised the warning in all 15 runs with the residual gate on. The AI check and the stereo can each die without the warning path stopping (`evidence/target/wow-green.log`, `evidence/target/classifier-green.log`).
- **Priorities made no measurable difference here: a null.** With every process at the same priority and no fixed-priority channel (FLAT), the listener had no more late or dropped blocks than with our design under the same fixed load (0 and 0, against 1 and 0). PREREG said we would publish this, and we do. In this guest, the case for QNX rests on fault survival, not on scheduling.
- **A siren alone:** raised the warning in time in all 25 runs.
- **The song's own siren sound:** 1 false alarm in the 20 runs with the residual gate on; 10 in the 5 runs with it off. The gate is what keeps the music's siren from raising the warning.
- **A real siren under the music is the weak case.** In time (within 8 blocks of its start) in 3 of 5 runs with our design, 2 of 5 with FLAT, 3 of 5 without the fixed-priority flag; the misses came late, not never. With the gate off, 1 of 5.

The website and the in-car dash screen are in `web/`. See `web/README.md` to run them and `web/DESIGN.md` for the shared design system.

## Where QNX lives

Each line names the code and a log of it running on the QNX 8.0 guest. `docs/QNX-MAP.md` has the full table, with the status of every row.

- **Message passing:** `src/listener/main.cpp` `main()` makes its channel with `ChannelCreate` (`_NTO_CHF_FIXED_PRIORITY`, `_NTO_CHF_DISCONNECT`) through `src/qnx/channel.cpp` `make_channel()`, then serves it with `MsgReceive`, `MsgReply` and `MsgError`. `src/mic/main.cpp` `notify_listener()` sends one `MsgSendPulse` per block of sound, and `src/classifier/main.cpp` sends its hint with `MsgSend`. Logs: `evidence/target/c2_replay.log`, `evidence/target/classifier-green.log`.
- **Resource managers** `/dev/mic` and `/dev/pullover`: `resmgr_attach` and `io_devctl()` in `src/mic/main.cpp` and `src/pullover/main.cpp`. Log: `evidence/target/c3-green.log`.
- **Timer pulses and death notices:** `src/qnx/pulse_timer.cpp` `PulseTimer::arm()` (`timer_create` with `SIGEV_PULSE_INIT`) and `src/qnx/death.cpp` `watch_deaths()` (`procmgr_event_notify_add`). Log: `evidence/target/c3-green.log`.
- **Priorities:** `src/common/priorities.h` and `src/qnx/sched.cpp` `set_fifo()`. The warning path runs at 70, 69 and 68, above 63, the highest priority an ordinary user may take. Log, with `pidin`: `evidence/target/prio_busy-green.log`.
- **Ability drop:** `src/qnx/ability.cpp` `drop_privileges()` and, in the Rust gate, `gate/src/qnx_flags.c` `pogate_drop_abilities()`, both with `procmgr_ability`. Logs: `evidence/target/drop-green.log`, `evidence/target/gate-green.log`.
- **Boot image and SLM:** `tools/build_ifs_po.py` (`mkifs`), `config/ifs/po-files.txt`, `config/ifs/slm-po.xml` and `config/slm/pullover.xml`. Logs: `evidence/target/doctor-green.log` (all seven processes after a cold boot), `evidence/target/doctor-gate-boot.log`.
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

QNX SDP 8.0 has Linux and Windows host tools only. On our Mac it runs in a `linux/amd64` Ubuntu 22.04 Docker container named `qnx-dev`. Nothing from the SDP, no QNX binary and no image is in this repo (QNX licence), so install the SDP yourself first.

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

4. Boot. Copy `tools/qemu/run-po.sh` into the guest folder as `run.sh`, next to `ifs-po.bin` and `overlay.qcow2` (a copy-on-write overlay over the quickstart disk image), and run it. The serial console is `serial.sock` in that folder, and the guest's state stream is forwarded to `127.0.0.1:8090`.

5. Run the checks on the guest. Put `QNX_GUEST_SOCK` (the path of `serial.sock`) and the guest login in `.private/guest.env` (gitignored), then:

   ```sh
   python3 -I tests/target/run.py push
   python3 -I tests/target/run.py run doctor
   python3 -I tests/target/run.py host-py wow
   ```

   `doctor` checks every process after a cold boot. `wow` is the stereo-kill run. Each writes its log to `evidence/target/`. The sound clips are built by the steps in `ml/README.md`.

The phone apps are in `mobile/ios/` and `mobile/android/`, each with its own README.

Licence: Apache-2.0. QNX is a trademark of BlackBerry Limited.
