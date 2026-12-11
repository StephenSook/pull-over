# Pull Over judge guide and evidence verifier

- [Judge guide](../../JUDGES.md) gives the host-only route and shows the verifier's output. Replace the film placeholder when the final film URL is ready.
- [Architecture](../ARCHITECTURE.md) links the QNX processes and client state readers to code and existing target logs. [Prior art](../PRIOR-ART.md) cites published sources. [Build guidance](../../AGENTS.md) uses the current layout and commands.
- [Verifier](../../tools/verify_evidence.py) uses `recount_run` to recover the first warning in each replay, the watch's warning counter, reference loss and final block counters. `verify_set` compares each run to the recorded results, rebuilds the condition summary and checks the log hashes.
- Add another counted set with this log format as a new entry in the [manifest](../../evidence/prereg-manifest.json). Set its own run order, file paths, log hashes, clip and image IDs, and scoring rules. The verifier checks every listed set.
- [Red log](../../evidence/verify-prereg/red.log) records two exit codes of 1 on copies. [Green log](../../evidence/verify-prereg/green.log) records the clean recount and the self-test's exit code of 0. The [host tests](../../tests/host/test_verify_evidence.py) also exercise mismatched events, IDs, CSV fields and totals.

The verifier checks the recorded image and clip IDs. It needs only text logs. For case 2 the harness retained a watch counter and some sample lines, so the verifier reads the counter. For blocks, late blocks and drops it checks the final cumulative snapshots against the harness results. The raw log does not retain the starting snapshots. The classifier-only table is outside this counted set. [Counted run notes](../../evidence/prereg/README.md)

This was a host-only lane. The cited QNX runs were checked through committed records. The verifier and its host tests pass on Python 3.12. The workspace denied loopback socket binds used by existing Python and Swift tests. The local Xcode differs from the workflow's pinned version, and this host has Apple Clang in place of GCC.
