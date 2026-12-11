# AGENTS.md: Pull Over

Guidance for anyone (human or coding agent) building in this repo.

## What this is
Pull Over is a bench prototype for Deaf and hard-of-hearing drivers. It turns a detected siren into a warning on a dash or phone. It runs on QNX 8.0 (x86_64 in QEMU). Prototype, not for real-world use. It has never been fitted to a vehicle.

## Layout
- `src/core/`: portable C++20 signal processing, state machine and replay. Built and tested on the host too.
- `src/qnx/`: thin QNX wrappers (channels, pulses, timers, resource managers, scheduling, shared memory, slog2, abilities).
- `src/`: guest programs `po_shm_init`, `mic`, `listener`, `pullover`, `bridge`, `classifier`, `tunes` and `pullctl`. The int8 inference code is in `src/classifier/`.
- `gate/`: the Rust network audio gate.
- `config/ifs/` and `config/slm/`: boot image inputs and System Launch and Monitor configuration.
- `ml/`: data fetch, mixing, training, int8 export, evaluation (Python, host only).
- `host/`: audio senders, audio sink and mock bridge.
- `web/`: browser dash and project site. `mobile/`: iOS and Android companions.
- `tests/host/`: host tests. `tests/target/`: guest tests and programs such as `po_floodgen.cpp` and `po_kat.cpp`.
- `evidence/`: committed test records and replay data.
- `tools/`: guest driver, boot image builder and repository checks.
- `docs/`: test protocol, architecture, priorities, state protocol, security, prior art and QNX map.

## Build and test
Host (macOS or Linux):
```sh
cmake -S . -B build-host -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build-host
ctest --test-dir build-host --output-on-failure --no-tests=error
python3 -m pytest -q tests/host
```
Run the QNX target build in the QNX SDP 8.0 build environment. Hosted CI runs host checks.

```sh
make -f Makefile.qnx
```

For a configured guest, copy a binary and run it. `guest.py run` returns the guest command's exit code.

```sh
python3 -I tools/guest.py push build-qnx/po/pullctl /tmp/pullctl --exec
python3 -I tools/guest.py run -- /tmp/pullctl status
```

## C++ rules
- C++20 with `q++ -Vgcc_ntox86_64_cxx -std=c++20 -D_QNX_SOURCE` (GCC 12.2). Not available there: `std::format`, `std::jthread`, `<expected>`; do not use `-std=gnu++20`.
- No heap allocation, exceptions or blocking I/O on the audio path after start-up.
- Keep C++ thread priorities in `src/common/priorities.h`. Keep `docs/PRIORITIES.md` in step with `pidin` output.
- Run `python3 tools/check_banned_api.py` to check for unsupported APIs and public timing fields.

## Never commit
QNX SDP files, QNX binaries, boot images, disk images, `~/.qnx`, licence keys, credentials, `.env` files. `tools/check_repo.py` fails the build if one appears.

## Evidence rules
- Report counts for the recorded test setup. Keep operating-system performance figures private.
- Run `python3 -B -I tools/verify_evidence.py` to recount the PREREG results from committed logs.
- Label replayed, recorded or simulated inputs where they are shown.

## Commits
Make one logical change per commit. Stage named paths only. Use plain commit messages without AI attribution.
