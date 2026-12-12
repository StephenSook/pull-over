# Pull Over in three minutes

Deaf and hard-of-hearing drivers can see a siren warning on the dash in this QNX bench prototype.

Prototype, not for real-world use. You need only Python 3.12 (the version CI uses) and a copy of this repo.

## 0:00 to 1:00 | Watch

[FILM]

Look for `SIREN` on the dash. The warning code ran in a QNX guest on a Mac. The siren clip is a recording with one of our generated songs already mixed in (REPLAY). Before the clip, the bench mixed the stereo's song into the microphone in software (MIXED). The browser replay plays back saved state. [Bench take notes](evidence/film/README.md)

## 1:00 to 2:00 | Recount

Run this command from the repo root.

```sh
python3 -B -I tools/verify_evidence.py
```

Expected output from the committed logs (QNX 8.0 in QEMU under TCG on a Mac).

```text
prereg: verified 25 unique runs
condition | runs | C1 hit/miss/early | C2 false alarms | C3 hit/miss/early | C4 hit/miss/early | C4 ref lost | blocks/late/dropped
normal | 5 | 5/0/0 | 1 | 3/2/0 | 5/0/0 | 5 | 4544/1/0
FLAT | 5 | 5/0/0 | 0 | 2/3/0 | 5/0/0 | 5 | 4560/0/0
flag-only | 5 | 5/0/0 | 0 | 3/2/0 | 5/0/0 | 5 | 4592/0/0
REFGATE=0 | 5 | 5/0/0 | 10 | 1/4/0 | 5/0/0 | n/a | 4665/0/0
stereo-kill | 5 | 5/0/0 | 0 | 5/0/0 | n/a | n/a | 4113/0/0
```

C1 is the siren alone. C2 is a song with a siren effect. C3 adds a recorded siren to the song. C4 kills the stereo process about 1 s into the clip's 2 s silent lead-in. This removes both its reference and its song from the software mix, so C4's siren arrives without the song. A later counted case mixed a different song into the siren clip itself, so music stayed in the microphone after the cut. There the warning came 10 blocks after the onset, 2 past the hit window, in every valid run. In `stereo-kill` the stereo is already down for C3, so C4 is skipped. [Test setup and deviations](evidence/prereg/README.md)

## 2:00 to 3:00 | Follow the warning

1. `on_tick` takes audio blocks. `notify_listener` sends a QNX pulse when a block is ready. [mic](src/mic/main.cpp)
2. `main` receives pulses on a fixed-priority channel. `publish` sends the warning state to `/dev/pullover`. [listener](src/listener/main.cpp)
3. `io_devctl` stores and serves state. The bridge reads it with `read_view` and sends it to the dash and phones with `sse_send`. [pullover](src/pullover/main.cpp) · [bridge](src/bridge/main.cpp)
4. The boot image starts the System Launch and Monitor (SLM) instance for these processes. In the restart log, the state shows `RESTARTING`, then `LISTENING` with a new listener process. [Boot and SLM](docs/ARCHITECTURE.md#boot-and-restart) · [Restart log](evidence/target/c3-green.log)
5. QNX depth, each run with a red run beside it: the stereo's media disk driver killed while the warning path kept going, the listener restarted from the boot image with the system disk gone, a security policy that refuses the stereo's type a connection to the listener (pushed after boot by the test on the default image, and in force from boot on an opt-in image), and our own state changes in the kernel trace, in order. [QNX depth record](evidence/po-q2/README.md) · [Policy from boot](evidence/po-secboot/README.md) · [QNX map](docs/QNX-MAP.md)

The mixed siren met the hit rule in 3 of 5 normal runs. FLAT had no more late or dropped blocks than normal. The stereo-kill test stopped the stereo process only. These are bench results from recorded sound in a virtual machine. Pull Over has never been fitted to a vehicle. [Counted runs and limits](evidence/prereg/README.md)

Since then the detector changed. Scored once offline on the host (not on QNX) on a fresh held-out set, it warned within 8 blocks on 414 of 800 siren-under-song items, against 216 for the earlier detector, with one more false alarm on 148 song-only items (AI check off). [Held-out results](evidence/ml/fresh-2026-12-11/README.md)

Later counted QNX runs, under rules written before them, covered both detectors. With the stereo gate on, a recorded siren under the song was a hit in 10 of 10 runs on each. On the changed detector, with the gate and the AI check on, 32 of 52 fresh clips under two songs raised in time (31 with the AI check off), and no song alone raised a warning with the gate on. With the gate off, 4 and 5 of 52 raised in time, and two songs raised false alarms on their own. Car alarm B raised false alarms. [Earlier detector](evidence/prereg-2026-12-11/software/README.md) · [Changed detector](evidence/prereg-2026-12-11-ml/software/README.md) · [Fresh clips](evidence/prereg-2026-12-11-ml/mixed/README.md)

Live sound through the Rust gate: a recorded siren played from the Mac's speaker, heard by the Mac's microphone and sent into QNX labelled LIVE, raised SIREN in 10 of 10 counted runs on the earlier detector and 9 of 10 on the changed one. Over the air, our song raised 24 false alarms in 5 runs on each, so music played over the air does not work yet. With no song, room sound alone also raised false alarms: 12 in 5 runs on the earlier detector and 5 on the changed one. One room, one Mac. [Live runs](evidence/prereg-2026-12-11/live/README.md) · [First live runs](evidence/live/README.md)

In QEMU on a Mac, the stereo plays and the microphone records through QNX's own io-snd sound stack. We used the driver from [Midknight56/qnx-virtio-snd](https://github.com/Midknight56/qnx-virtio-snd) with one local fix. The table shows the three counted live room sets side by side, never pooled. False alarms occurred with no siren playing, so we do not claim "no siren, no warning". See [Limits](evidence/io-snd-live/README.md#limits-from-the-final-review-codex-round-4).

| Live room results through io-snd | Set 1 | Set 2 | Set 3 |
|---|---:|---:|---:|
| Siren hits | 4 of 5 | 5 of 5 | 5 of 5 |
| False alarms before the siren played | 17 | 14 | 4 |
| False alarms in quiet runs | 29 | 27 | 8 |
| False alarms in music runs | 10 | 14 | 0 |
| Input loss and recovery checks passed | 11 of 11 | 11 of 11 | 11 of 11 |
| Late blocks | 0 | 0 | 0 |
| Dropped blocks | 0 | 0 | 0 |

On the phone: with the published Android app, a locked Pixel 10 woke and showed the full-screen siren alert when QNX raised SIREN on a recorded siren. The iPhone app has read the QNX stream only in the iOS Simulator. [Pixel record](evidence/android/pixel-release/README.md) · [iPhone record](evidence/ios/live-bridge/README.md)
