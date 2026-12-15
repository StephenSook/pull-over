# Contributing

Pull Over is a bench prototype for Deaf and hard-of-hearing drivers. It is not for real-world use
and it has never been fitted to a vehicle.

**The repository is frozen while the QNX Global Hackathon is judged, until the winners are
announced.** Pull requests wait until then. Open an issue for a bug or an idea.

## Before you open a pull request

Run what CI runs, each on its own exit code. The host checks need no QNX:

```sh
python3 tools/check_repo.py
python3 tools/check_banned_api.py
python3 tools/check_map.py
python3 tools/numbers.py --check
cmake -S . -B build-host -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build-host
ctest --test-dir build-host --output-on-failure --no-tests=error
python3 -m pytest -q tests/host
```

The site and dash, in `web/` (Node 22.13 or later):

```sh
npm ci
npm run lint
npm run test
npm run build
```

The Rust gate, in `gate/`: `cargo fmt --check`, `cargo clippy -- -D warnings` and `cargo test`.

QNX target builds and guest runs need QNX SDP 8.0. See [Build and run](README.md#build-and-run).

## What a good change looks like

- One logical change per commit, with a message that says why. Stage named paths only. No AI
  attribution lines: CI checks the history.
- Never commit QNX SDP files, QNX binaries, boot or disk images, licence keys, credentials or
  `.env` files. `tools/check_repo.py` fails the build if one appears.
- A number on any surface comes from a committed log and passes `python3 tools/numbers.py --check`.
- Label replayed, recorded or simulated inputs wherever they are shown.
- Keep the dash and both phone apps showing the same state lines
  (`tests/host/test_state_lines_parity.py`).

See [AGENTS.md](AGENTS.md) for the layout and the C++ rules.
