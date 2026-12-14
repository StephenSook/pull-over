# `wow` on build 3, four fresh boots (2026-12-14)

Prototype, not for real-world use. QNX 8.0 in QEMU under TCG on a Mac. Recorded sound only.

These are the four runs of `python3 -I tests/target/run.py host-py wow` I made on this day with the code of commit 749bda7 and a boot image built from it. Each run had a new overlay disk and its own boot. The logs are as the runner wrote them, failures included. **It passed on 2 of the 4 boots.**

| Log | Result | What failed |
|---|---|---|
| `boot1.log` | FAIL, 3 failed checks | The clip with the siren raised no SIREN while the stereo played, so the steps were not complete. |
| `boot2.log` | FAIL, 1 failed check | The stereo's own song raised SIREN before any siren clip was played. |
| `boot3.log` | PASS | |
| `boot4.log` | PASS | |

After the stereo was killed, the same clip raised SIREN in all four.

Two things differ from boot to boot or stay in the sound. The clip (`under-music.wav`) has music of its own mixed in, a part of our song late-drive. It does not line up with what the stereo plays, so the stereo filter cannot remove it. And the stereo has been playing since the boot, so each run starts at a different place in its songs. I did not trace which of the two caused each failure.

`../wow-green.log` is the same test on build 1 and is recorded as a pass. It is one run. The counted runs on build 3 do not use this clip. `tests/target/stereo_kill.py` is a short run of a counted case (`../../stereo-kill-20261214/README.md`).

These runs used `wow.py` as it was at 749bda7. In its step 3 it could take a LISTENING frame from the end of the clip as proof that the music was back. It now asks for a new frame with source MIXED, and it fails if the last warning does not clear. I ran the changed script once, on a fifth boot later that day with an image built from 52240bf. It passed (`../../native-20261214/wow-green.log`). That run is not one of the four. Two later runs are in `../../native2-20261214/`.
