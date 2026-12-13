# Pull Over in three minutes

![The dash on one recorded siren: LISTENING, then SIREN with PULL OVER RIGHT and an arrow, then CLEARING as the siren fades](docs/devpost/inline-1-screens.png)

Deaf and hard-of-hearing drivers can see a siren warning on the dash in this QNX bench prototype. When a recorded siren plays into the QNX guest, the dash says SIREN and points to the side the driver set for pulling over. On build 3, the current detector, the test crashed the stereo mid-warning. With the stereo filter on (the "stereo gate" below), the warning held in 10 of 10 counted runs: 5 with the AI check on, 5 with it off. The stereo's song stopped too.

Category: Automotive & Mobility. Also entered for Best Use of QNX-specific Technologies.

![Inside the QNX 8.0 guest: mic, tunes and classifier feed the listener, which decides when to warn. pullover stores the state and bridge sends it to the dash and phones](docs/devpost/inline-3-architecture.png)

Prototype, not for real-world use. You need only Python 3.12 (the version CI uses) and a copy of this repo.

## 0:00 to 1:00 | Watch

[![Watch the Pull Over film on YouTube](docs/devpost/youtube-thumbnail.jpg)](https://www.youtube.com/watch?v=sRpyMjfqi3Y)

**[Watch the film](https://www.youtube.com/watch?v=sRpyMjfqi3Y) (2 min 43 s).** Short on time? Watch 0:44 to 1:17, one uncut take.

Look for `SIREN` on the dash. The warning code ran in a QNX guest on a Mac. The bench mixed the stereo's song and a recorded police siren in software (MIXED). The test then crashed the stereo while the warning was up, and the warning stayed (REPLAY, because the song was gone).

The [browser replay](https://pull-over-web.vercel.app/#drive) plays back the saved state of an earlier take: an ambulance recording with a song already mixed in, and the stereo killed between two plays. [Notes on those takes](evidence/film/README.md)

## 1:00 to 2:00 | Recount

Run this command from the repo root.

```sh
python3 -B -I tools/verify_evidence.py --all  # or prereg, software, live, alarms, mixed, io-snd, mac, host, bench
```

Expected output from the committed logs (QNX 8.0 in QEMU under TCG on a Mac). This first table is the earlier detector. The current build is build 3, further down.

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

Later counted QNX runs, under rules written before them, covered both detectors. With the stereo gate on, a recorded siren under the song was a hit in 10 of 10 runs on each. On the changed detector, with the gate and the AI check on, 32 of 52 mixes of 13 held-out siren segments under two songs raised in time (31 with the AI check off), and no song alone raised a warning with the gate on. With the gate off, 4 and 5 of 52 raised in time, and two songs raised false alarms on their own. Car alarm B raised false alarms. [Earlier detector](evidence/prereg-2026-12-11/software/README.md) · [Changed detector](evidence/prereg-2026-12-11-ml/software/README.md) · [Held-out mixes](evidence/prereg-2026-12-11-ml/mixed/README.md)

Three builds were counted: build 1 is the earlier main build, build 2 has the first false-alarm changes, and build 3 is the current one.

**Live sound through the Rust gate.** In one room, the Mac's microphone picked up a recorded siren from its speaker. QNX in QEMU received the sound labelled LIVE. The siren raised SIREN in 10 of 10 runs on [build 1](evidence/prereg-2026-12-11/live/README.md) and 9 of 10 on [build 2](evidence/prereg-2026-12-11-ml/live/README.md). Each build raised 24 false alarms in 5 music runs. In 5 room runs without music, build 1 raised 12 false alarms and build 2 raised 5. [First live tests](evidence/live/README.md)

**[Build 3 live runs](evidence/prereg-2026-12-11-ml2/live/README.md).** There were 3 false alarms in 5 music runs, one in each of 3 runs. The recorded siren raised SIREN in 5 of 5 music runs and 5 of 5 room runs. The drop to 0 room false alarms is unexplained. We [fixed the song playback delay](evidence/ml2-rig/README.md) in `host/sink.py` on the Mac and changed the build at the same time. These runs cannot tell us which change helped.

**[Build 3 software replay](evidence/prereg-2026-12-11-ml2/software/README.md).** Car alarm B was a clip we had already tested. With the stereo gate on, it raised 0 false alarms on build 3 against 4 on build 1. Those counts apply separately with the AI check on and off. With the gate on, a siren under the song was a hit in 10 of 10 runs, and the warning held in all 10 when the test crashed the stereo mid-warning.

**[Fresh held-out alarms](evidence/prereg-2026-12-11-ml2/heldout/README.md). FAIL.** We tested 5 car alarms and 8 other alarms. All 130 of 130 clip runs were valid. Passing required 0 false alarms. Each pass with the stereo gate on had 19 to 22 false alarms. The pass with it off had 25. Even with the gate off and no song in the recording, 4 of the 8 other alarms raised SIREN. We have not built a detector that can tell these alarms from sirens.

In QEMU on a Mac, the stereo plays and the microphone records through QNX's own io-snd sound stack. We used the driver from [Midknight56/qnx-virtio-snd](https://github.com/Midknight56/qnx-virtio-snd) with one local fix. The table shows the three counted live room sets side by side, never pooled. False alarms occurred with no siren playing, so we do not claim "no siren, no warning". See [Limits](evidence/io-snd-live/README.md#limits-from-the-final-review).

| Live room results through io-snd | Set 1 | Set 2 | Set 3 |
|---|---:|---:|---:|
| Siren hits | 4 of 5 | 5 of 5 | 5 of 5 |
| False alarms before the siren played | 17 | 14 | 4 |
| False alarms in quiet runs | 29 | 27 | 8 |
| False alarms in music runs | 10 | 14 | 0 |
| Input loss and recovery checks passed | 11 of 11 | 11 of 11 | 11 of 11 |
| Late blocks | 0 | 0 | 0 |
| Dropped blocks | 0 | 0 | 0 |

On the phone: with the published Android app, a locked Pixel 10 woke and showed the full-screen siren alert when QNX raised SIREN on a recorded siren. With the app open, a real iPhone 17 Pro showed the SIREN screen each time a recorded siren played in the QNX guest. The iPhone app is waiting for App Store review, not on the App Store yet. [Pixel record](evidence/android/pixel-release/README.md) · [iPhone record](evidence/ios/physical-iphone/README.md)

## The four criteria

| Criterion | Where to look |
|---|---|
| Technological Implementation | Each QNX feature in the build, with its code and its log. [QNX map](docs/QNX-MAP.md) · [Evidence page](https://pull-over-web.vercel.app/evidence/) |
| Design | The dash shows one warning, and the phone shows the same one. The replay starts in silence, then the siren comes. [Dash replay](https://pull-over-web.vercel.app/dash/?replay=1) · [Phone apps](https://pull-over-web.vercel.app/app/) |
| Potential Impact | In 2021 a driver in Dayton, Ohio did not stop for a fire truck, and there was a crash. Police said he was unable to hear the sirens because he is deaf. In the US, 37.5 million adults report some trouble hearing. That counts adults, not drivers. [News report](https://www.wdtn.com/news/local-news/crash-involving-fire-truck-reported-in-dayton/) · [NIDCD](https://www.nidcd.nih.gov/health/statistics/quick-statistics-hearing) |
| Innovation & AI Creativity | The AI check can only give a hint. It cannot raise a warning by itself. I also list the earlier work, with links. I used Claude Code and Codex to write and review code. [Hint rule](docs/CORE.md) · [Prior art](docs/PRIOR-ART.md) |
