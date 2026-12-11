# A long replay under load: pullctl keeps one connection

Prototype, not for real-world use. QNX 8.0 in QEMU under TCG on a shared Mac. Counts only.

`tests/target/replay_long.sh` starts the stack from `/tmp/po/bin` with `po_floodgen` at the counted runs' load, then `pullctl replay` plays a 46 s clip (car alarm B of the PREREG amendment of 2026-12-11). Pass: pullctl follows the clip to its last block and prints its verdict.

- `replay_long-red-*.log`: the old `pullctl`, which opened a new connection to `/dev/pullover` for every 20 ms poll. RED_SUMMARY
- `replay_long-green-*.log`: `pullctl` with one connection for the whole clip (`src/pullctl/main.cpp` `cmd_replay()`). GREEN_SUMMARY

Each log header has the commit, the QEMU command and the boot image hash. The binary under test is the one built from that commit and pushed before the runs.

What this does not show: why the open failed with `Resource busy`. The cause in pullover or the kernel was not found; the fix removes the 2,000 or so opens a 46 s replay made.
