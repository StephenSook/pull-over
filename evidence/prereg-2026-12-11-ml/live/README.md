# Counted live condition on the detection lane's build (PREREG amendment of 2026-12-11, second)

Prototype, not for real-world use. One room, one Mac, QNX 8.0 in QEMU under TCG on a Mac shared with other work. Counts only. Its own labelled condition (LIVE), never pooled with the recorded software runs.

`python3 -I tests/target/live_counted.py --out evidence/prereg-2026-12-11-ml/live` at commit 0082539 (its `src/` is the second amendment's, 43f19cc), the same 10 runs as the first live batch (`evidence/prereg-2026-12-11/live/`): 20 s with no siren, then the recorded police siren 3 times from the Mac's speaker, heard by the Mac's microphone through the air and sent through the Rust gate, labelled LIVE.

The boot image still holds the earlier build, so the stack ran from the pushed build: `sh tests/target/stack.sh build` started our SLM instance on `config/slm/pullover.xml` with `/proc/boot/` rewritten to `/tmp/po/bin/` (observed: `/proc/boot/slm -v -n /dev/slm-po /tmp/po/slm.xml`; the gate `pogate --connect 10.0.2.2:7071 --forward-port 7072`), and `pullctl doctor` passed. Each log lists the SHA-256 of `/tmp/po/bin/listener` (`d6381d07...`, the build's) beside the boot image's. After the batch, `stack.sh boot` put the boot image's stack back (doctor passed).

## Results (`live-summary.txt`, per run in `live-runs.csv`), beside the earlier build

| Cabin | Valid runs | Runs with a SIREN while the siren played | SIREN raised with no siren played | Runs with such a false alarm |
|---|---|---|---|---|
| room, this build | 5 of 5 | 4 of 5 | 5 (1, 3, 0, 1, 0) | 3 of 5 |
| room, earlier build | 5 of 5 | 5 of 5 | 12 | 5 of 5 |
| music, this build | 5 of 5 | 5 of 5 | 24 (5, 5, 5, 5, 4) | 5 of 5 |
| music, earlier build | 5 of 5 | 5 of 5 | 24 | 5 of 5 |

NO_SOUND after the microphone stopped: 10 of 10. Late and dropped blocks: 0 and 0.

## What this says

- **The song through the air still raised false alarms in every music run: 24 in 5 runs, the same count as the earlier build.** So far this is no evidence that the stereo's delay finder removes the song over the air on the guest.
- The finder did find a delay: after the batch, the listener's log still held one line "reference offset now 19104 samples (18 blocks + 672 samples) beyond the default" (a count of samples; its log buffer is small, so earlier lines of this kind were overwritten and how many runs found it is not known). The song is played for more than 20 s before the siren, but false alarms are counted over the whole 20 s window from its start, as the amendment says; when in each run the delay was found is not recorded.
- Room runs: fewer false alarms than the earlier batch (5 against 12), and one miss (`room-4`: no SIREN while the siren played). With 5 runs each in a room whose sound was not controlled, this difference is not attributed to the build.
