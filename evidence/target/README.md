# On-target evidence

Prototype, not for real-world use.

Each `.log` here is one run of a test in `tests/target/`, written by `tests/target/run.py`. Its header names the commit, whether the code under test was committed, the QEMU command and the SHA-256 of the boot image.

`wow-stream.jsonl` is the dash stream of the run in `wow-green.log`, as the Mac received it: `tests/target/wow.py` read `GET /state` from the bridge through the QEMU forward (127.0.0.1:8090 to the guest's 8080) and wrote every state object on arrival, unchanged, plus `t_ms` (milliseconds since the first object, on the Mac's clock) and `recv_utc`. `since_ms` and `age_ms` are as the bridge sent them. It is in the dash's replay format (`web/shared/replay.ts`). `wow-stream.notes.json` holds the run's steps at the same `t_ms`, in the replay list's notes format. All sound in that run is recorded: the stereo is our own songs, and the siren is a held-out mix (an ambulance siren 6 dB under a late-drive segment), so the stream labels it `REPLAY` or `MIXED`.
