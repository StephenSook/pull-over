# Pull Over

[![Watch the Pull Over film on YouTube. The cover shows the red dash and phone with SIREN, PULL OVER RIGHT and an arrow](docs/devpost/youtube-thumbnail.jpg)](https://www.youtube.com/watch?v=pa0gvySCfD0)

**[Watch the film](https://www.youtube.com/watch?v=pa0gvySCfD0) (2 min 43 s).** One uncut take runs from 0:44 to 1:17: a recorded siren under a song, then the stereo crashes and the warning stays up.

**The problem.** In 2021 a driver in Dayton, Ohio did not stop for a fire truck, and there was a crash. Police said he was unable to hear the sirens because he is deaf ([news report](https://www.wdtn.com/news/local-news/crash-involving-fire-truck-reported-in-dayton/)). In the US, 37.5 million adults report some trouble hearing ([NIDCD](https://www.nidcd.nih.gov/health/statistics/quick-statistics-hearing)). That counts adults, not drivers.

![The dash on one recorded siren: LISTENING, then SIREN with PULL OVER RIGHT and an arrow, then CLEARING as the siren fades](docs/devpost/inline-1-screens.png)

Pull Over shows Deaf and hard-of-hearing drivers a siren they cannot hear. When a recorded siren plays into the QNX guest, the dash turns red, says SIREN and points to the side the driver set for pulling over, and the Android and iPhone apps show the warning too. On build 3, the current detector, a siren alone raised the warning in all 20 counted replay runs on QNX. When the test crashed the car's stereo mid-warning, the warning held in 10 of 10 runs with the stereo filter on, though the stereo's song stopped too. It is a bench prototype on recorded sound, not for real-world use (see [Limits](#limits)).

![Inside the QNX 8.0 guest: mic, tunes and classifier feed the listener, which decides when to warn. pullover stores the state and bridge sends it to the dash and phones](docs/devpost/inline-3-architecture.png)

Diagram sources (Mermaid): [`docs/diagrams/architecture.mmd`](docs/diagrams/architecture.mmd) and [`docs/diagrams/loop.mmd`](docs/diagrams/loop.mmd).

Built for the QNX Global Hackathon (December 2026). See `docs/PREREG.md` for the pass rules written before any counted run, and `JUDGES.md` for a three-minute route through the evidence.

## What runs today

Each part has a log in `evidence/target/`: the warning path (`mic`, `listener`, `pullover`), the AI check (`classifier`), the stereo stand-in (`tunes`) and the state stream for the dash and phones (`bridge`) run as separate processes on QNX 8.0. With the Rust audio gate (`pogate`) that makes seven, and all seven start by themselves from our own boot image, under their own SLM instance. In the cold-boot test (`evidence/target/doctor-green.log`), the `tests/target/doctor.sh` harness listed all seven with their priorities and sampled the gate's abilities, and `pullctl doctor` checked the warning path and the bridge and reported the optional stereo and AI check as running. The image is the QNX quickstart image plus our files, built by `tools/build_ifs_po.py`. In one cold-boot run on build 1, the test killed the stereo and a recorded siren still raised the warning (`evidence/target/wow-green.log`, with the dash stream as received in `evidence/target/wow-final-stream.jsonl`). On the default image, sound comes from recorded clips in the guest or over io-sock through the gate. It is labelled REPLAY (a recording), MIXED (the stereo's song added in software) or LIVE (the Mac's own microphone, hearing the Mac's speaker through the air). Over the air, our song still raises false alarms (see "Counted QNX runs since then"). The [QNX map](docs/QNX-MAP.md) lists each feature and its test log.

## The AI check

We trained a small neural network to tell a siren from traffic and music. It is a CNN with 5,954 parameters (three convolution layers and one linear layer), trained in PyTorch on the Mac's GPU. We then converted it to int8 and wrote the C++ that runs it on QNX, in its own process. On the guest, all 32 known-answer records gave exactly the same output as the Python reference ([`ml/export/KAT.md`](ml/export/KAT.md)).

- **Data.** 443 siren recordings and 294 traffic recordings from sireNNet (CC BY 4.0), our own songs, and simple synthetic music. The test clips were set aside first and are pinned by hash ([`ml/DATA-CARD.md`](ml/DATA-CARD.md)).
- **On clips it had never heard, by itself.** It caught 86 of 87 siren clips. With traffic as loud as the siren it caught 84 of 87, and with traffic 12 dB louder, 58 of 87. It also called 9 of 63 traffic clips a siren, so it is not trusted alone ([scores](evidence/ml/run2-shipped-heldout.md)).
- **Its job.** It gives the detector a hint. When the filter is removing a song and the detector already hears something like a siren in what is left, a hint cuts the wait from six sound blocks in a row to three. The hint cannot raise a warning by itself ([`docs/CORE.md`](docs/CORE.md)).
- **Did it help?** Only a little. On 800 mixes of a siren and a song, scored once on the Mac, the detector caught 426 with the hint and 414 without it. In 52 counted mixes on QNX it caught 32 and 31, so we claim no gain from it.
- **Trying to beat it.** We trained 32 more versions on cloud GPUs. The best one did not pass the bar we wrote before the sweep, so we kept the model we had ([`evidence/ml/sweep-amendment2.md`](evidence/ml/sweep-amendment2.md)).

The steps to train it again are in [`ml/README.md`](ml/README.md).

## Limits

Prototype, not for real-world use. It has never been fitted to a vehicle. It is advisory, not a safety system: it adds a visual and haptic warning on top of the driver's own attention to the road. So far it has been tested only with recorded sirens, in a QNX 8.0 guest under QEMU on a Mac: played as files, or played from the Mac's speaker into the Mac's own microphone.

## What the counted runs showed

25 counted runs (5 conditions, 5 runs each) were scored by the rules in `docs/PREREG.md`, which was committed before any of them. The setup differed from that plan in a few places, listed in [`evidence/prereg/README.md`](evidence/prereg/README.md#where-the-runs-differ-from-preregs-text). All sound was recorded. Platform: QNX 8.0 in QEMU under TCG on a Mac. Details, failures included, are in `evidence/prereg/README.md`. Recount all sets with `python3 -B -I tools/verify_evidence.py --all` (Python 3.12). For one set, replace `--all` with `prereg`, `software`, `live`, `alarms`, `mixed`, `io-snd`, `mac`, `host` or `bench`.

- **Fault survival, with the siren alone.** In the reference-cut case, the test killed the stereo's process (`tunes`, with `-9`) during the replay's lead-in, before the labelled siren onset. The stream showed `ref=LOST` and the warning still came in 5 of 5 normal runs, and in 15 of 15 runs across the three conditions with the stereo gate on. Killing the stereo also took its song out of the mic, so in these runs the siren came with no music. In a later case a different song was mixed into the siren clip itself, so music stayed in the mic after the cut. There the warning came late, outside the 8-block window, in every valid run (see "Counted QNX runs since then"). With the stereo killed and left down (condition stereo-kill), the recorded siren raised the warning in 5 of 5 runs, also with no song.
- **A real siren under the song is the weak case.** With the song mixed in, a recorded siren met the hit rule (a warning within 8 blocks of the labelled onset) in 3 of 5 normal runs, 3 of 5 flag-only, 2 of 5 FLAT, and 1 of 5 with the stereo gate off. In the normal, flag-only and FLAT misses the warning came after the 8-block window. With the gate off, three runs raised nothing.
- **Siren alone:** a hit in 25 of 25 runs. **A song with its own siren effect:** 1 false alarm in 20 runs with the stereo gate on, and 10 in 5 runs with it off: the gate reduced the false alarms from the song's own siren, but did not stop them.
- **Scheduling: a null.** FLAT (the PREREG harness processes at priority 10, with no fixed-priority flag) had no more late or dropped blocks than normal. By the rule we wrote before the runs, we publish the null and lead with fault survival, not scheduling.
- **The AI helper.** With the AI helper stopped, the mixed-siren clip did not raise a warning in the one filmed run (`evidence/film/po-t4b-20261211T095114Z`); with the AI helper on it did, in both PO-T1 takes (`evidence/film/README.md`). In the other PO-T4 take, SLM restarted the killed AI helper, and the clip did not raise a warning then either (`evidence/film/po-t4-20261211T095012Z`). With the AI helper stopped, the siren alone still raised the warning (`evidence/target/classifier-green.log`).

These 25 runs used the detector as it was then. The detector has changed since (next section). Later counted QNX runs, under rules committed before them, cover both the earlier detector and the changed one (see "Counted QNX runs since then").

## The detector under music, scored once on the host

After the counted runs, the detector changed (`docs/lanes/po-ml.md`): the stereo filter slows or stops its adaptation while the mic holds a siren candidate that the song does not explain, a delay finder lines up a song that reaches the mic later than the filter expects once its estimate is stable, and a warning is raised on 6 cabin siren blocks among the last 8. It was then scored once on a fresh held-out set, pinned by hash before any look (`docs/PREREG-ML-FRESH.md`). This ran offline on the host (a Mac), on mixes of recorded audio. It is not a QNX run. A block is one 64 ms block of the input. Full tables: `evidence/ml/fresh-2026-12-11/README.md`.

- **Siren under a song** (800 items, stereo gate on): a warning within 8 blocks of onset in 414 of 800 with the new detector, against 216 of 800 with the earlier one (AI check off). With the AI check on: 426 against 252.
- **Songs alone** (148 items of 10 s): 1 item with a false alarm for the new detector, against 0 for the earlier one (AI check off). With the AI check on: 4 against 3.
- By the rule written before the run, the higher hit count does not allow a claim of improvement under music, because the songs-alone false alarms rose by one in each setting. What we can say is the two lines above.
- The AI check adds little on top of the new detector here: 426 against 414 hits.
- The weak point is a song that reaches the mic late, as it does through the air. In the test's fixed stand-in for that path (the song 300 ms late through a speaker stand-in), the song is not taken out before the delay is found, and the new detector raised more early false alarms than the earlier one: 32 against 12, in 160 items (AI check off).

## Counted QNX runs since then

We committed the rules before each set of runs. The amendments cover [build 1](docs/PREREG-AMENDMENT-2026-12-11.md) (82c8a2c), [build 2](docs/PREREG-AMENDMENT-2026-12-11-ml.md) (43f19cc) and [build 3](docs/PREREG-AMENDMENT-2026-12-11-ml2.md) (93d69a9), the current one. Every set ran on QNX 8.0 in QEMU under TCG on a Mac shared with other work, and every set is published, failures included. Each folder has a README. In the recorded and MIXED sets, a hit is still a warning within 8 blocks of the labelled onset, and hits come from the listener's own logged state changes, not from the sampled event lines of the first 25 runs, so the two are not compared. The LIVE set has its own rule (below).

**Recorded sound, 4 conditions, 5 runs each,** on the earlier detector (`evidence/prereg-2026-12-11/software/`) and on the changed one (`evidence/prereg-2026-12-11-ml/software/`). 20 of 20 runs valid in each set.

- **The reference lost with a song still in the mic: a miss in every valid run.** The song (`late-drive_take1`) was mixed into the siren clip itself, so it stayed in the mic after the stereo was killed. It was not the song the stereo played, so the stereo's reference did not match it even before the cut. With the stereo gate on, the warning came 10 blocks after the onset in all 10 runs on each detector, 2 blocks outside the window. With the gate off it was late in all 10 runs on the changed detector. On the earlier one those 10 runs were not counted, because the test could not find the stereo to kill. This is the nearest case to fault survival with music. The first runs' 5 of 5 and 15 of 15 were siren alone.
- **A warning already up survives the reference loss.** With the gate on, in 10 of 10 runs on each detector the warning was up before the stereo was killed, `ref=LOST` showed after, and the warning never dropped before the clip's last block. It was still SIREN after that block.
- **A siren under the song, gate on:** a hit in 10 of 10 runs on each detector. With the AI check on, the changed detector raised 2 blocks after the onset, against 5 for the earlier one.
- **The stereo gate off:** the song's own siren raised 27 false alarms on the earlier detector and 36 on the changed one. With the gate on, it raised none on either. With the gate off, a real siren under the song was a hit in none of the valid runs, and the song raised false alarms before the siren started: 1 on the earlier detector, 9 on the changed one.
- **Car alarms, recorded:** car alarm A raised nothing on either detector. Car alarm B raised false alarms with the gate on: 8 in 10 runs on the earlier detector (one in each of 8 runs), then 17 in 10 runs on the changed one (in every run). None with the gate off.

**The MIXED path on the changed detector** (`evidence/prereg-2026-12-11-ml/mixed/`): the fresh held-out siren clips (13 segments at two levels) under two songs, one pass per condition, 220 of 220 cases valid. Before it, the model's known-answer test on the guest (`po_kat`) gave 32 of 32 exact.

- With the gate on, 32 of 52 mixes raised within 8 blocks with the AI check on, and 31 of 52 with it off, a difference of one hit, so these runs show no gain from the AI check. Most misses came late, and one segment never raised.
- No raise from any song alone with the gate on (3 songs, both AI settings). With the gate off, 4 and 5 of 52 hits, and two of the songs raised false alarms on their own.
- These clips were scored once before on the host, so they are held out from tuning, not unseen.

**Live sound through the Rust gate.** In one room, the Mac's speaker played a recorded siren. The Mac sent its microphone input to QNX in QEMU, labelled LIVE. We counted these runs separately from software replays. A SIREN with no siren playing counted as a false alarm.

| Live test | [Build 1](evidence/prereg-2026-12-11/live/README.md) | [Build 2](evidence/prereg-2026-12-11-ml/live/README.md) | [Build 3](evidence/prereg-2026-12-11-ml2/live/README.md) |
|---|---:|---:|---:|
| False alarms in 5 music runs | 24 | 24 | 3 |
| Siren raised with music | 5 of 5 | 5 of 5 | 5 of 5 |
| False alarms in 5 room runs without music | 12 | 5 | 0 |
| Siren raised without music | 5 of 5 | 4 of 5 | 5 of 5 |

Build 3 raised one false alarm in each of 3 music runs. We [fixed the song playback delay](evidence/ml2-rig/README.md) in `host/sink.py` on the Mac and changed the build at the same time. These runs cannot tell us which change helped. The drop to 0 false alarms in the room runs is unexplained. The [first live tests](evidence/live/README.md) predate these sets.

**[Build 3 software replay](evidence/prereg-2026-12-11-ml2/software/README.md).** Car alarm B was a clip we had already tested. With the stereo gate on, it raised 0 false alarms on build 3 against 4 on build 1. Those counts apply separately with the AI check on and off.

**[Fresh held-out alarms](evidence/prereg-2026-12-11-ml2/heldout/README.md). FAIL.** We tested 5 car alarms and 8 other alarms. All 130 of 130 clip runs were valid. Passing required 0 false alarms. Each pass with the stereo gate on had 19 to 22 false alarms. The pass with it off had 25. Even with the gate off and no song in the recording, 4 of the 8 other alarms raised SIREN. We have not built a detector that can tell these alarms from sirens.

**[Second try at fewer alarm false alarms](docs/lanes/po-ml3.md). FAIL, so build 3 stays.** We added one rule to the detector: a steady plain tone, like a reversing beeper, cannot start a warning. Before any run we pinned 23 new alarms and 12 new sirens, all CC0 and never run through any detector, and wrote the merge rule in `docs/PREREG.md`. On the host replay of the same C++ core, both builds gave the same counts: 103 false alarms in 138 alarm cases, and a hit within 8 blocks in 60 of 144 siren cases. The rule changed nothing that counts, so it was not merged and no QNX run was counted. The same new sirens show a second limit: 5 of the 12 never raised within 8 blocks. A wind-up siren and a British two-tone raised later. A European two-tone raised just after 8 blocks, and only under a song. A distant wail and a novelty siren did not raise at all in their 3-second clips. By their titles, the 13 siren clips in the counted MIXED set include American and Dutch recordings. No set shows that the detector works on every country's sirens.

**[Siren trend: closer, passing or steady](evidence/po-trend/qnx-run-2/README.md). FAIL, so it stays off.** The trend would show one word under the arrow during a warning, from one microphone's siren level, never a distance. It never feeds the warning. We pre-registered the test in [`docs/PREREG-AMENDMENT-2026-12-12-trend.md`](docs/PREREG-AMENDMENT-2026-12-12-trend.md) with real CC0 and CC BY pass-by recordings. On QNX, `closer` and `passing` were INCONCLUSIVE: only one of the two held-out pass-bys gave a scorable side, and two controls read `passing` too often. `steady` failed. Every word stays `unknown`. With the trend on and off, the warning states were the same in 21 of 21 clips. A planted mutant that lets the trend into the warning was seen in 8 of 21. The first QNX try is published and not counted ([why](evidence/po-trend/qnx-run-1/NOT-COUNTED.md)).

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

**A harness fix found on the way:** `pullctl replay` now keeps one connection to `/dev/pullover` for the whole clip (`src/pullctl/main.cpp` `cmd_replay()`). A 46 s replay under the counted runs' load stopped with `cannot read /dev/pullover (Resource busy)` before the clip ended in 1 of 4 runs before the fix, and in 0 of 4 after (`evidence/replay-long/`). Which call failed was not traced.

## Where QNX lives

Each line names the code and a log of it running on the QNX 8.0 guest. `docs/QNX-MAP.md` has the full table, with the status of every row.

- **Message passing:** `src/listener/main.cpp` `main()` makes its channel with `ChannelCreate` (`_NTO_CHF_FIXED_PRIORITY`, `_NTO_CHF_DISCONNECT`) through `src/qnx/channel.cpp` `make_channel()`, then serves it with `MsgReceive`, `MsgReply` and `MsgError`. `src/mic/main.cpp` writes each block to the ring, then `notify_listener()` tries to send the listener a pulse with `MsgSendPulse`. The listener also checks the ring on its own timer and can skip blocks it can no longer use. `src/classifier/main.cpp` sends its hint with `MsgSend`. Logs: `evidence/target/c2_replay.log`, `evidence/target/classifier-green.log`.
- **Resource managers** `/dev/mic` and `/dev/pullover`: `resmgr_attach` and `io_devctl()` in `src/mic/main.cpp` and `src/pullover/main.cpp`. Log: `evidence/target/c3-green.log`.
- **Timer pulses and death notices:** `src/qnx/pulse_timer.cpp` `PulseTimer::arm()` (`timer_create` with `SIGEV_PULSE_INIT`) and `src/qnx/death.cpp` `watch_deaths()` (`procmgr_event_notify_add`). Log: `evidence/target/c3-green.log`.
- **Priorities:** `src/common/priorities.h` and `src/qnx/sched.cpp` `set_fifo()`. The warning path ran at 70, 69 and 68. In the tested guest, an ordinary-user probe could set 63 and was refused at 64 (`docs/spikes/S0.md`, probe 4). Log, with `pidin`: `evidence/target/prio_busy-green.log`.
- **Ability drop:** `src/qnx/ability.cpp` `drop_privileges()` and, in the Rust gate, `gate/src/qnx_flags.c` `pogate_drop_abilities()`, both with `procmgr_ability`. Logs: `evidence/target/drop-green.log`, `evidence/target/gate-green.log`.
- **Boot image and SLM:** `tools/build_ifs_po.py` (`mkifs`), `config/ifs/po-files.txt`, `config/ifs/slm-po.xml` and `config/slm/pullover.xml`. Logs: `evidence/target/doctor-green.log` (the harness lists all seven processes after a cold boot), `evidence/target/doctor-gate-boot.log`.
- **State stream over io-sock:** `src/bridge/main.cpp` `main()`, `refresh()` and `handle()`. Log: `evidence/target/c5-green.log`.
- **Sound in over io-sock, through the Rust gate:** `gate/src/main.rs` `read_frames()` checks each frame and forwards the sound to `mic` on 127.0.0.1:7072. A recording arrives as REPLAY (`evidence/target/gate-green.log`). The Mac's own microphone arrives as LIVE: `host/framed_send.py --mic` with `host/mic16k.swift` on the Mac, `pullctl source gate --live` in the guest, run by `tests/target/live.py`. A recorded siren played from the Mac's speaker raised SIREN (`evidence/live/live-room-green.log`), and 45 s of room sound with no siren raised none (`evidence/live/live-room-red.log`). With our song from the speaker, the song raised false SIRENs (`evidence/live/live-music-red.log`). Counts: "Counted QNX runs since then".
- **The stereo-kill run on the current build:** `tests/target/stereo_kill.py`. Logs: [`evidence/stereo-kill-20261214/`](evidence/stereo-kill-20261214/README.md).
- **The older stereo-kill run, recorded on build 1:** `tests/target/wow.py`. Log: `evidence/target/wow-green.log`, with the dash stream in `evidence/target/wow-final-stream.jsonl`.

The QNX depth runs below ran in a second guest (2 vCPUs, 2 GB, and a media disk on an AHCI controller). Each has a red run beside its green run, listed in `evidence/po-q2/README.md`, and the green runs passed again after merging main (`evidence/po-q2-merge/`). They report counts, states and levels of our own software only.

- **The stereo's media on its own disk and driver:** `tools/qemu/run-po.sh` (the media disk on AHCI; the system disk stays on IDE), `tools/build_media_po.py`, `config/slm/pullover.xml` `po-media` (`devb-ahci`), and `src/tunes/main.cpp` `fill_stream()`, which reads each block of a song from the disk as it plays. When the test killed `devb-ahci` with `-9`, the stereo went silent (48 of 48 blocks), the warning path kept its processes and kept counting blocks, and a recorded siren still raised SIREN. SLM then started a new driver and the music came back. Log: `evidence/po-q2/po_q2_media-boot.log` (red: a stereo that loads its songs whole kept playing).
- **The alert stack's programs and libraries are in the boot image:** `tools/build_ifs_po.py`, `config/ifs/po-sdp-files.txt` (libc++ in `/proc/boot/po-lib`), `config/ifs/slm-po.xml` (our SLM instance waits only for slogger2, with a library path inside the boot image). With the system disk's driver killed, SLM started a new listener, and a siren clip held in RAM raised SIREN while `/system` still did not answer. In that run the AI check did not show as connected to the new listener (`ai=OFFLINE`). Log: `evidence/po-q2/po_q2_noroot.log` (red: the earlier image could not load libc++ for a new listener).
- **A security policy, pushed at run time:** `config/secpol/pullover.policy`, compiled into the boot image as `/proc/boot/secpol.bin`. The test pushes it after boot and starts the listener, mic, AI check and stereo in their own types. A process in the AI check's type may connect to the listener. A process in the stereo's type is refused (EPERM), as the same user, and the kernel logs the DENY. On the default image the policy is not in force at boot. Our first try at pushing it at boot stopped the quickstart system's own components that had no type, and the guest did not finish booting. The next bullet is the fix, on an opt-in image. Log: `evidence/po-q2/po_q2_secpol.log`.
- **The security policy in force from boot, on an opt-in image:** `tools/build_ifs_po.py --secpol-boot` puts `secpolpush` in the boot script before the system's SLM starts, and gives every SLM component a type (`config/secpol/slm-types.txt`). The system's own services run in `default`. `config/secpol/pullover.policy` gives `default` what they had with no policy, plus one more right: a process in `default` that is not root may register a path, which with no policy needs root (in QNX's policy language the attach rules bring it). Login sessions run in `login_t`, which does not get that right. Allowed, in the green run after a cold boot: the serial console showed the policy load before startup completed, our listener, mic, AI check and stereo ran in their own types, the AI check's type connected to the listener, and a recorded siren raised SIREN. Refused: the stereo's type (EPERM, with a DENY in the kernel trace), and the login user (uid 1000) attaching a path (EPERM). The stereo repair, media disk, no-root and restart tests also passed on this image. Limits: it narrows only the login sessions and our own types. For the system's services in `default` it widens one thing, path registration as non-root. `pullctl doctor` needs `sudo` under it. The default image, which the other runs use, does not load it. It ran in the same guest as the QNX depth runs (po-b, 2 vCPUs, 2 GB), on its own image. Log: `evidence/po-secboot/po_q2_secboot.log` (red: `evidence/po-secboot/po_q2_secboot-red.log`, the same image built without the flag: no policy in force, 12 checks fail). All logs: `evidence/po-secboot/README.md`.
- **Our own events in the kernel trace:** `src/qnx/trace.cpp` `trace_event()`, called by the listener, pullover and the stereo when their state changes. A `tracelogger` capture held the one warning in order: listener SIREN, pullover SIREN, stereo duck on, stereo duck off. The test prints order and counts only. Log: `evidence/po-q2/po_q2_trace.log`.
- **SLM restarts a killed stereo:** `config/slm/pullover.xml` `po-tunes`. After `kill -9` of `tunes`, a recorded siren raised SIREN while no stereo ran, then SLM started a new stereo, and the warning path kept its processes. Log: `evidence/po-q2/po_q2_tunes_repair.log`.
- **The duck, measured at the stereo's output:** `tests/target/po_refmon.cpp` reads every block the stereo plays. With a steady test tone it captured 260 blocks; their median levels were -15.0 dBFS before the warning, -29.0 dBFS in the 41 blocks with the duck flag up, and -15.1 dBFS after. That is our own output level; no speaker was in the test. Log: `evidence/po-q2/po_q2_duck.log`.

## Phones

The phone apps are in `mobile/ios/` and `mobile/android/`, each with its own README. The car computer decides every warning; a phone only shows it. Advisory only. Do not handle your phone while you drive.

- **Android.** The release-signed APK is the asset of GitHub Release `android-v0.1`: `pullover-0.1-release.apk`, SHA-256 `dce1c7be020c6cbde482f17c7dae7bdebf8aa97b266d28f5942d4bb0e9475f4a` (`evidence/android/release-signed/`). That APK, downloaded from the release, ran on a Pixel 10 reading the QNX bridge over USB. With the phone locked during a drive, it woke and showed the full-screen siren alert, with an alarm vibration, each time QNX raised SIREN on a recorded siren played into the guest (labelled REPLAY). Record: `evidence/android/pixel-release/README.md`. Not done: a camera scan of the dash QR code.
- **iPhone.** With the app open, a real iPhone 17 Pro showed the SIREN screen each time a recorded siren played in the QNX guest. It read the bridge over Wi-Fi, in two takes. Record: `evidence/ios/physical-iphone/README.md`. Before that, the app read the bridge in the iOS Simulator (iPhone 17 Pro, iOS 27.2): 45 state frames and 77 heartbeats. The guest was in NO SOUND for 42 of the 45 frames and never in SIREN, so no SIREN reached the Simulator. Record: `evidence/ios/live-bridge/README.md`. Build 4 of the app passed its binary checks (`evidence/ios/app-store-build-4/`). Version 0.1.0 is waiting for App Store review, so it is not on the App Store yet, and the project site has no App Store link yet.

The website and the in-car dash screen are in `web/`. See `web/README.md` to run them and `web/DESIGN.md` for the shared design system.

## Repository map

- `src/core/`: portable C++20 signal processing, state machine and replay. Built and tested on the host too.
- `src/qnx/`: thin QNX wrappers (channels, pulses, timers, resource managers, scheduling, shared memory, slog2, abilities).
- `src/`: guest programs `po_shm_init`, `mic`, `listener`, `pullover`, `bridge`, `classifier`, `tunes` and `pullctl`. The int8 inference code is in `src/classifier/`.
- `gate/`: the Rust network audio gate.
- `config/ifs/` and `config/slm/`: boot image inputs and System Launch and Monitor configuration.
- `ml/`: data fetch, mixing, training, int8 export, evaluation (Python, host only).
- `host/`: audio senders, audio sink and mock bridge.
- `web/`: browser dash and project site. `mobile/`: iOS and Android companions.
- `tests/host/`: host tests. `tests/target/`: guest tests and programs such as `po_floodgen.cpp` and `po_kat.cpp`.
- `evidence/`: committed test records and replay data.
- `tools/`: guest driver, boot image builder and repository checks.
- `docs/`: test protocol, architecture, priorities, state protocol, security, prior art and QNX map.

Contributing: [CONTRIBUTING.md](CONTRIBUTING.md). Security reports: [SECURITY.md](SECURITY.md).

## Build and run

- **QNX version:** QNX 8.0. We build with QNX SDP 8.0 (free with a QNX Everywhere licence). In the guest, `uname -a` reports QNX 8.0.0, `x86pc x86_64`.
- **Target:** QEMU, x86_64. The QNX 8.0 x86_64 QEMU quickstart image from the SDP, with our own boot image (`ifs-po.bin`), booted by `qemu-system-x86_64` under TCG with 4 vCPUs and 4 GB on a Mac (the QNX depth runs used 2 vCPUs and 2 GB; `run-po.sh` reads `PO_SMP` and `PO_MEM`). It has not been run on hardware.
- **Toolchain:**
  - C++ processes and on-target tests: `q++ -Vgcc_ntox86_64_cxx -std=c++20 -D_QNX_SOURCE` (GCC 12.2, from the SDP), driven by `Makefile.qnx`.
  - Boot image: `mkifs` and `dumpifs` from the SDP, driven by `tools/build_ifs_po.py`. It starts from the quickstart's own buildfile and adds our files (`config/ifs/po-files.txt`, `config/ifs/po-sdp-files.txt`), our SLM instance (`config/ifs/slm-po.xml`, `config/slm/pullover.xml`) and our security policy (compiled with the SDP's `secpolcompile`).
  - Rust gate (`gate/`): Rust `nightly-2026-12-11`, target `x86_64-pc-qnx`, built with `-Zbuild-std` and linked with `qcc`, driven by `tools/build_gate_qnx.sh` (it pins the toolchain by its rustc commit).
  - Host: Python 3.12 (the version CI uses) for the guest driver and the evidence check. Host tests need CMake, Ninja and a C++20 compiler. Install pytest with `python3 -m pip install pytest`. Use Node 22.13 or later for `web/`. Install FFmpeg (`ffmpeg` on `PATH`) for live Mac audio and decoding the fresh test set.

QNX SDP 8.0 has Linux and Windows host tools only. On our Mac it runs in a `linux/amd64` Ubuntu 22.04 Docker container named `qnx-dev` (the version `docs/spikes/R2.md` records for the build box). Nothing from the SDP, no QNX binary and no image is in this repo (QNX licence), so install the SDP yourself first.

1. Host tests (no QNX needed):

   ```sh
   cmake -S . -B build-host -G Ninja -DCMAKE_BUILD_TYPE=Release
   cmake --build build-host
   ctest --test-dir build-host --output-on-failure
   python3 -m pytest -q tests/host
   ```

2. Build for QNX, in a Linux x86_64 shell with the SDP and this checkout:

   ```sh
   source ~/qnx800/qnxsdp-env.sh
   make -f Makefile.qnx -j8
   tools/build_gate_qnx.sh
   cp gate/target/x86_64-pc-qnx/release/pogate build-qnx/po/pogate
   ```

3. Build the boot image. Run this where `build-qnx/po/` is in the checkout and the `qnx-dev` container is up. It sends our files into the container and runs `mkifs` there, against the quickstart image in `$HOME/qnx800/images/qemu/qemu/output`, then checks that every quickstart file is still in our image:

   ```sh
   python3 -I tools/build_ifs_po.py --out <guest folder>/ifs-po.bin
   ```

4. Build the stereo's media disk. The stereo plays only from `/media`. We use the [MP3s in this repo](ml/own-music/README.md). The commands below use Python with `numpy`, `scipy` and `soundfile` with MP3 support. They write WAVs to `ml/data/clean/own-music/` without downloading sireNNet. The last command builds the QNX6 disk in `qnx-dev`. Replace `path/to/guest` with your guest folder.

   ```sh
   python3 -m venv ml/.venv
   ml/.venv/bin/python -m pip install numpy scipy soundfile
   python3 -I ml/install_songs.py
   ml/.venv/bin/python -I ml/prepare_data.py --songs-only
   python3 -I tools/build_media_po.py --out path/to/guest/media.img
   ```

5. Boot. Prepare a copy-on-write overlay backed by the QNX quickstart disk, and put it in the guest folder as `overlay.qcow2`, beside `ifs-po.bin` and `media.img`. Copy `tools/qemu/run-po.sh` there as `run.sh` and run it. It attaches `media.img` on an AHCI controller when the file is there. The serial console is `serial.sock` in that folder, and the launcher forwards Mac loopback port 8090 (`127.0.0.1:8090`) to guest port 8080, where the state stream listens.

6. Run the checks on the guest. Put `QNX_GUEST_SOCK` (the path of `serial.sock`), `QNX_GUEST_USER` and `QNX_GUEST_PASS` in `.private/guest.env` (gitignored). The `stereo_kill` run makes its two clips from our song and a recorded siren, so finish steps 1, 1b, 2 and 3 in `ml/README.md` first. The runner reads them from `ml/data` in this checkout. Then:

   ```sh
   python3 -I tools/guest.py wait-boot
   python3 -I tests/target/run.py push
   python3 -I tests/target/run.py run doctor
   python3 -I tests/target/run.py host-py stereo_kill
   ```

   `doctor` runs the harness that lists the stack and runs `pullctl doctor` after a cold boot. `stereo_kill` plays the stereo's song alone, then plays it again with a recorded siren under it, and kills the stereo while SIREN is up. It exits 0 only if the whole song alone raised nothing, SIREN came up, the stereo is gone, its reference reads LOST, and the clip's last block was judged SIREN. This is a case we counted on build 3, with the same clips. On 2026-12-14 it passed on 3 of 3 fresh boots of the final image ([logs](evidence/stereo-kill-20261214/README.md)). Add `--tag red --args no-siren` to play silence in place of the siren: the run must then fail. It stops the stack the boot image started, so boot again before you run another test that needs it.

   `wow` (`host-py wow`, on a fresh boot) is the older stereo-kill run. Its clip has other music mixed in that the stereo filter cannot remove. It is recorded as passing on build 1 (`evidence/target/wow-green.log`). On the code submitted as v1.0 (749bda7) it passed on 2 of 4 fresh boots ([logs](evidence/target/wow-build3-20261214/README.md)). With the stricter `wow.py` it has since passed on 2 of 3, and the one failure was my new check, not the warning ([logs](evidence/native2-20261214/README.md)).

   Each run writes its log to `evidence/target/`. The QNX depth tests run the same way, for example `python3 -I tests/target/run.py run po_q2_media --dir po-q2-rerun --tag boot --args boot` (each test's header says its arguments). Use a new `--dir`: the runner overwrites a log of the same name. `wow` also rewrites `evidence/target/wow-stream.jsonl` and `wow-stream.notes.json`, so run it in a copy of the repo if you want to keep ours.

I used Claude Code and Codex to write and review code.

Licence: Apache-2.0. QNX is a trademark of BlackBerry Limited.
