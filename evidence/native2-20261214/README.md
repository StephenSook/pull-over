# Second round of fixes to the guest programs, checked on QNX (2026-12-14)

Prototype, not for real-world use. QNX 8.0 in QEMU under TCG on a Mac. Recorded sound only. Counts and states only.

These runs follow [`../native-20261214/`](../native-20261214/README.md). The final image is built from commit 7192b21, and its SHA-256 is in each green log's header. `src/core/` did not change, and the listener program is byte for byte the same as in the first round.

A `-red` log is the test run on a program without the fix. `first_state-red.log` and `fault-red.log` ran the programs of the first round (52240bf). `classifier-red.log` ran the AI check with the two guards below taken out.

| Test | What was wrong (red log) | Now (green log) |
|---|---|---|
| `fault.sh` | When `mic` or the stereo could not make its mutex, it still locked it. The stereo kept queueing for an output that had no thread. | That mutex is never locked, and the output is switched off. |
| `first_state.sh` | While one program read `/dev/pullover` slowly, 20 quick reads by another cut its JSON off. | It gets one whole object. An entry in use is taken only when all 16 are in use. |
| `classifier.sh` | A connection-death pulse that came late could cut the live connection to the listener. | The AI check asks whether the connection it holds is dead before it lets go. |

The tests ask for more now. `fault.sh` fails unless each fault was seen to happen and `pullover` was seen stopped. `classifier.sh` logs every window the AI check judges and looks for none in the first 16 blocks after an outage and one in the next 4. `wav_cancel.sh` needs mic's own log line for each request it gave up. `side.sh` needs an answer that refuses the unknown side. I broke each of these once: the earlier script passed and this one failed. Those runs are not kept here.

`kat-green.log` is the known-answer test: 32 of 32 records and 3 of 3 constant inputs exact.

`wow.py` ran on two more fresh boots of the final image, with a stricter check that the last warning clears. `wow-boot1.log` is a FAIL. The warning had cleared, but my new check did not allow the HELD state that can come for a moment between the clip's last block and NO SOUND. I corrected the check (f6fd759), and `wow-boot2.log` is a PASS. With [`../native-20261214/wow-green.log`](../native-20261214/wow-green.log) that makes 2 passes in 3 runs since the [four on 749bda7](../target/wow-build3-20261214/README.md).

Not run on QNX after this round: `live.py` and `snd_loss.py`, which need the Mac's speaker and microphone or the sound image. I ran the part of `live.py` that stops SLM's stereo on the guest, once as it is and once with a wrong SLM name. It refused to go on in the second case.

## Every other guest test, on the final image

The final image changed `mic`, `pullover`, the stereo and the AI check, so I ran the rest of the guest tests on it too. All 24 logs in [`regress/`](regress/) pass. Two notes on how they were run:

- `stale`, `wav_big`, `wav_fifo`, `bridge_stall` and `bridge_id` need the programs the boot image starts. In my first pass they came after a test that stops those programs, so they failed with no microphone device. The logs here are from a fresh boot.
- `gate` failed in the first pass because its default path pointed at an old gate program outside this repo. It now uses the one README step 2 builds, and the log here is from that program.
