# PREREG amendment, 2026-12-11 (io-snd, third)

Prototype, not for real-world use.

Committed after the counted run `music-1` and before `music-2`; `git log` shows the order. The earlier texts stay as they are.

## What happened

The second amendment added a validity check for kind music: this run's tunes still runs at the end of the window. In `music-1` the harness asked `pidin` as the guest user, and QNX refuses that user's request for another process's details (`introspection_get_proc_info() failed: Operation not permitted`). So the check printed no process and failed whatever tunes did. Nothing else in the run depends on it.

## What changes

- The check runs `pidin` as root (`sudo -n pidin -p <pid> -f an`) and passes only on a row with that pid and a program named tunes. The check itself, what it asks and when, does not change.
- `music-1` stays invalid by the rule in the first amendment (a validity check failed). It is listed with this reason and not totalled, and `music-r1` is added at the end of the music list as its replacement. Its other results stay in its log.

Nothing else changes: kinds, order, windows, counts, pass rules and the replacement limit stay as written.
