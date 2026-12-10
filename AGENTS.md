# AGENTS.md: Pull Over

Guidance for anyone (human or coding agent) building in this repo.

## What this is
Pull Over warns Deaf and hard-of-hearing drivers that an emergency vehicle is coming, even with the music loud or the car stereo crashed. It runs on QNX 8.0 (x86_64, in QEMU). It is a prototype, not for real-world use, and has never been fitted to a vehicle. It is advisory, not a safety system.

## Layout
- `src/core/`: portable C++20 (no QNX headers): DSP, int8 inference, state machine, replay. Built and tested on the host too.
- `src/qnx/`: thin QNX wrappers (channels, pulses, timers, resource managers, scheduling, shared memory, slog2, abilities).
- `src/<process>/main.cpp`: one QNX process each (mic, listener, pullover, bridge, classifier, tunes, floodgen, pullctl, kat).
- `gate/`: the network ingest gate in Rust (no external crates). `gate-cpp/`: its C++ fallback.
- `config/`: boot image buildfile snippets, SLM config, security policy.
- `ml/`: data fetch, mixing, training, int8 export, evaluation (Python, host only).
- `host/`: host streamer, sink and dev server (Python).
- `web/`: the in-car dash and the site. `mobile/`: iOS and Android companions.
- `tests/`: host unit tests, golden vectors, on-target scenarios, planted failures.
- `evidence/`: logs of real runs (text only), each with its hash.
- `tools/`: guest driver, evidence verifier, checks.
- `docs/`: PREREG, priorities, claims, architecture, safety display, prior art, QNX map.

## Build and test
Host (macOS or Linux):
```
cmake -S . -B build-host -G Ninja && cmake --build build-host && ctest --test-dir build-host --output-on-failure
python3 -m pytest -q tests/host
```
QNX target (needs the QNX SDP 8.0; never in hosted CI):
```
source ~/qnx800/qnxsdp-env.sh
make -C qnx
```
Run on the guest: `python3 -I tools/guest.py push build-qnx/<bin> /tmp/<bin> --exec` then `python3 -I tools/guest.py run -- /tmp/<bin>`. `guest.py run` exits with the guest command's own exit code.

## C++ rules
- C++20 with `q++ -Vgcc_ntox86_64_cxx -std=c++20 -D_QNX_SOURCE` (GCC 12.2). Not available there: `std::format`, `std::jthread`, `<expected>`; do not use `-std=gnu++20`.
- No heap allocation, exceptions or blocking I/O on the audio path after start-up.
- Every priority is a named constant in `src/common/priorities.h`; `docs/PRIORITIES.md` must match `pidin` output.
- Discontinued or absent on QNX 8.0, never used: APS, PPS, HAM, io-pkt, Qnet, syslogd, `InterruptAttach()`.

## Never commit
QNX SDP files, QNX binaries, boot images, disk images, `~/.qnx`, licence keys, credentials, `.env` files. `tools/check_repo.py` fails the build if one appears.

## Evidence rules
- Numbers are about this software only, on QEMU under TCG on a Mac. No timing comparisons between QNX and any other OS.
- A number appears in a README, page or film only if `python3 tools/verify_evidence.py` recomputes it from a committed log.
- Replayed, recorded or simulated inputs are labelled where they are shown.

## Commits
One logical change per commit; stage named paths only; no AI co-author trailers or "generated with" lines.
