# Fixes to the guest programs, checked on QNX (2026-12-14)

This is the first round, on an image built from 52240bf. The final image is built from 7192b21. Its runs are in [`../native2-20261214/`](../native2-20261214/README.md).

Prototype, not for real-world use. QNX 8.0 in QEMU under TCG on a Mac. Recorded sound only. Counts and states only.

The detector (`src/core/`) and the way the listener judges a block did not change, so the build 3 counts still describe it. These fixes act at a start, at a restart, after an input outage, when a call fails, or on a settings request.

Each `.log` is one run of `tests/target/<test>`, written by `tests/target/run.py`. A `-red` log is the same test run on the programs of commit 749bda7, from before the fixes. Its header names the commit of the test script, not of those programs. `side-red.log` and `source_none-red.log` booted the image built from 749bda7. The other three red runs started the older programs from `/tmp/po/bin`. The `-green` logs ran on one boot of an image built from 52240bf. The guest programs are the same at every commit those logs name.

| Test | What was wrong (red log) | Now (green log) |
|---|---|---|
| `first_state.sh` | Before the bridge had read one state, it said the AI check was on and the stereo reference was good. | It says `ai` OFFLINE and `ref` NONE, and its age grows. |
| `first_state.sh` | Two programs that read `/dev/pullover` in short reads could cut each other's JSON off. | Each gets one whole object. |
| `side.sh` | A side that is neither right nor left was answered as accepted. A new side did not raise the state's `seq`. | It is refused. `seq` goes up when the side changes. |
| `classifier.sh` | After an input outage, the AI check judged old and new sound in one window. After a listener restart it stayed OFFLINE until it heard a siren. | It starts a new window after an outage. It connects to the new listener by itself. |
| `fault.sh` | Without its network thread or its mutex, `mic` still took a network source and stopped the clip that played. With no time limit on its call, the listener waited on a stopped `pullover`. | `mic` refuses that source and the clip goes on. The listener does not make a call it cannot limit. |
| `source_none.sh` | The ring still named the last replay after it was over. | It is cleared. |

In `classifier-red.log`, part 3 fails too. With the older program the first AI check had not connected again after part 6, so the second one was let in.

The other green logs are tests whose script or program changed, and `kat`, the known-answer test (32 of 32 records and 3 of 3 constant inputs exact). I made these scripts stricter because they could pass when their input, their load or their reading was missing: `stale`, `net_backlog`, `wav_cancel`, `wav_trunc`, `ref_death` and `prio_busy`. I broke each input once: the old script passed and the new one failed. Those runs are not kept here.

`wow-green.log` is one pass on a later boot of the same image, after I changed `wow.py`. That test does not pass on every boot ([four earlier runs](../target/wow-build3-20261214/README.md)).

Not run on QNX after their change, because they need the Mac's speaker and microphone, the sound image or the dash browser: `live.py`, `live_snd.py`, `snd_check.py`, the other modes of `snd_loss.py` (I ran `refuse`) and `film_take_po.py`.
