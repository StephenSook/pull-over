# A long replay under load: pullctl keeps one connection

Prototype, not for real-world use. QNX 8.0 in QEMU under TCG, on a Mac shared with other work. Counts only.

`tests/target/replay_long.sh` starts the stack from `/tmp/po/bin` with `po_floodgen` at the counted runs' load, then `pullctl replay` plays a 46 s clip (car alarm B of `docs/PREREG-AMENDMENT-2026-12-11.md`). Pass: pullctl follows the clip to its last block and prints its verdict line. The clip's last blocks are quiet, so the verdict itself is `final=NO_SOUND rc=3`; the test checks that the verdict was reached, not what it was.

| Logs | pullctl | Result |
|---|---|---|
| `replay_long-red-1.log` to `-red-4.log` | built at e31e471: a new connection to `/dev/pullover` for every 20 ms poll (pushed binary SHA-256 `39f48e1e0f19b96062f29e175ca8eb6a5dd7d9527a12756a23963b0496b54b75`) | 1 of 4 FAIL: `replay: cannot read /dev/pullover (Resource busy)` before the clip ended (`red-1`); 3 of 4 PASS |
| `replay_long-green-1.log` to `-green-4.log` | built at 45e8150: one connection for the whole clip (`src/pullctl/main.cpp` `cmd_replay()`; SHA-256 `df961a029dddf57a85a5c299bcb198dcc726dae1c431b2a7eb8b1b53bcc8e194`) | 4 of 4 PASS |

The fault was intermittent: before these logs, it also hit one replay in a smoke run of the amended counted harness and one of three uncommitted tries of this test. Four green runs make it less likely, not impossible; the counted harness still records a replay that does not reach its verdict as `err`.

The headers say "code under test dirty": at those times `tests/target/` held three new, not yet committed files of the counted harness (`prereg2.py`, `prereg2_run.sh`, `live_counted.py`), which this test does not use. `src/` was clean at both commits.

Not found: why the open failed with `Resource busy`. The cause inside pullover or the kernel was not traced. The fix removes the repeated opens; it does not explain them.
