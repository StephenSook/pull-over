# Lane PO-Q1: live sound and counted re-runs

Prototype, not for real-world use. Branch `lane/po-live`. Facts for the docs lane to fold into README, JUDGES and QNX-MAP. Counts and states only.

## 1. Live Mac microphone through the Rust gate, labelled LIVE

**What is new**
- `host/macaudio.py`: picks a Mac microphone or speaker by its exact name (`input_spec()`, `output_index()`), and reads or sets a CoreAudio output's mute flag (`coreaudio_device()`, `output_mute()`). This Mac's default input and output were a headset, and ffmpeg's device 0 was a USB headset microphone, so nothing is taken by default or by index.
- `host/mic16k.swift`: the named microphone as 16 kHz mono PCM through AVAudioEngine. ffmpeg's avfoundation input delivered 0.888 of the Mac's wall time over a 10 s capture here, with no warning; mic16k delivered 0.997 in the same check.
- `host/framed_send.py --mic <name>` (`send_mic()`, `live_frames()`): frames with source byte 1 (LIVE) to the gate. With `--serve` it needs `--peer-pid`: it keeps only a connection whose other end that process holds (`open_upstream()`, `parse_owners()`, lsof), prints who receives the audio, and starts the capture only after that connection is accepted. Every Pull Over guest's gate dials the same Mac port (10.0.2.2:7071), and a second guest's gate took the microphone stream twice before this guard.
- `host/sink.py --device <name>`: plays the guest's stereo through a named speaker; a stop still writes its WAV.
- `host/stream.py --mic <name>`: the TCP path takes the microphone by name too.
- `tests/target/live.py`: one live run on the po guest as its boot image started it (stack and gate under our SLM instance).

**How the LIVE label is set:** `framed_send` stamps source byte 1 on each frame; `pogate` checks the byte is 1 or 2 and forwards only the PCM (`docs/GATE.md`); the stream's `source` LIVE comes from `pullctl source gate --live`. The dash shows no chip for LIVE (`web/shared/view.ts` `labelsOf()` labels only REPLAY, MIXED and no input); the state stream carries `source: LIVE`.

**Evidence:** `evidence/live/` (README there).

| Log | Cabin | Result |
|---|---|---|
| `live-room-red.log` | no music, no siren, 45 s | PASS: 0 SIREN raised, source LIVE, NO_SOUND after the microphone stopped |
| `live-room-green.log` | no music, siren 3 times from the speaker | PASS: SIREN with source LIVE while the siren played, 0 SIREN in the 20 s before |
| `live-music-red.log` | our song from the speaker, no siren, 30 s | FAIL: the song raised SIREN 9 times |
| `live-music-green.log` | our song from the speaker, then the siren | FAIL: SIREN came while the siren played, but the song raised SIREN 5 times in the 20 s before |

**Not done, and why (FORCED by the detector, not changed in this lane):** over the air, the song is not removed. On the earlier build the listener reads the stereo's reference 128 ms back (`src/listener/main.cpp` `kRefDelayNs`) with 16 ms of filter taps (`src/core/tuning.hpp` `kDefaultTaps`), and the song reaches the microphone later than that. The detection lane's delay finder (PR #43) was re-run over the air in the counted live condition: it logged an offset ("reference offset now 19104 samples (18 blocks + 672 samples)"), but the song still raised 24 false SIRENs in 5 music runs, the same as before (`evidence/prereg-2026-12-11-ml/live/`). Offline, on the host, a reference lined up by hand removed the song's false alarms in one recording (4 to 0) and most in another (4 to 1, siren still raised); that was sent to the detection lane as a lead. For comparison: PO-Q2 saw a looped song with no siren raise SIREN about once per 45 s in development; over the air here it was about one per 4 s of listening with music, and 5 to 12 per 100 s in the room runs.

## 2. io-snd through virtio-snd

NOT DONE, FORCED: it waits on Stephen running `qnx-env/install-sound.sh` (his myQNX password; the SDP's sound and virtio packages need it, `docs/spikes/S1.md`). `qnx-env/logs/sound-latest.status` did not exist at any check through 2026-12-11 17:55 ET. Once it says the packages installed: build the Apache-2.0 driver github.com/Midknight56/qnx-virtio-snd (the recipe of codelab PR qnx/codelabs #120, credit both), add the sound packages to the image, boot with `-audiodev coreaudio,id=snd0 -device virtio-sound-pci,audiodev=snd0` (`run.sh` takes `QEMU_EXTRA`; S1 found coreaudio needs `OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES` with `-daemonize`), play a tone, capture the Mac microphone in QNX, then feed `mic` from io-snd. Note for whoever does it: this Mac's default output and input change (a headset was the default earlier today), so name the CoreAudio devices.

## 3. PREREG amendments and counted re-runs

- `docs/PREREG-AMENDMENT-2026-12-11.md` (82c8a2c, committed before its runs): `r1` (reference lost, the song still in the microphone), `r2` (reference lost while SIREN is up), paired AI on/off and stereo gate on/off conditions on the same pinned clips, the car alarms, the live condition, and the scoring rules (raises from the listener's own logged transitions). Harness: `tests/target/prereg2.py` (`score()`, `audit`), `prereg2_run.sh`, `prereg2_cut.py`, `live_counted.py`; scorer tests `tests/host/test_prereg2_score.py`, `test_live_counted_parse.py`.
- `docs/PREREG-AMENDMENT-2026-12-11-ml.md` (43f19cc, committed before its runs): the same sets on the detection lane's build, plus the MIXED-path set on its fresh held-out clips (`tests/target/prereg_ml.py`, `prereg_ml_run.sh`, tests `test_prereg_ml_score.py`). `po_kat` on the guest with that build: 32 of 32 exact (`evidence/prereg-2026-12-11-ml/kat.log`).

Results (each folder has a README):

| Set | Folder | Headline |
|---|---|---|
| Software, build before the detection lane (2e6a68a) | `evidence/prereg-2026-12-11/software/` | Gate on: siren alone 10 of 10, song plus siren 10 of 10, the song's own siren 0 false alarms, a warning up survives the reference loss 10 of 10. Reference lost with the song still in the microphone: raised 10 blocks after the onset in all 10, a miss under K = 8. Gate off: 27 false alarms on the song's own siren, 0 hits on song plus siren. Car alarm B: 1 false alarm in 8 of 10 gate-on runs. Gate-off `r1` is err (cut helper, fixed in 8d2cffb). |
| Live, boot image build | `evidence/prereg-2026-12-11/live/` | Siren through the air: SIREN in 10 of 10. False alarms in every run: room 12 (5 runs), music 24 (5 runs). |
| Software, detection lane's build (f83d99c, `src/` = 43f19cc) | `evidence/prereg-2026-12-11-ml/software/` | Song plus siren: lead 2 blocks with the AI check on (5 before). Reference lost with the song still in the microphone: still raised 10 blocks after the onset in every run, a miss. A warning up survives the reference loss 10 of 10. Car alarm B: 17 false alarms in 10 gate-on runs (8 before). |
| MIXED-path set on the detection lane's fresh clips (f1f2c92) | `evidence/prereg-2026-12-11-ml/mixed/` | Gate and AI on: 32 of 52 siren clips raised within 8 blocks under two songs (AI off 31; gate off 4 and 5). No raise from any song alone with the gate on. Most misses late, one segment never raised. `po_kat` 32 of 32 first. |
| Live, detection lane's build (0082539, stack from `/tmp/po/bin`) | `evidence/prereg-2026-12-11-ml/live/` | Siren through the air: 9 of 10. Room 5 false alarms (3 of 5 runs); music 24 (5 of 5), unchanged. |

## 4. Car-alarm negatives

DONE. Two real car-alarm recordings, CC0 (Freesound 733086 and 523685), pinned by SHA-256 in the first amendment, in every software run as cases `ca` and `cb`. Car alarm A raised nothing on either build. Car alarm B raised false alarms with the gate on: 8 in 10 runs on the earlier build, 17 in 10 on the detection lane's build; none with the gate off.

## Other fixes found on the way

- `pullctl replay` keeps one connection to `/dev/pullover` for the whole clip instead of a new open every 20 ms (`src/pullctl/main.cpp` `cmd_replay()`). A 46 s replay under the counted runs' load lost `/dev/pullover` ("Resource busy") in 1 of 4 runs before, 0 of 4 after: `evidence/replay-long/` (`tests/target/replay_long.sh`). The cause inside pullover or the kernel was not traced.
- Every Pull Over guest's gate dials the same Mac port (10.0.2.2:7071). `framed_send --peer-pid` keeps only the connection from one guest's QEMU, matched on both ends with lsof; the room's audio goes nowhere else.

## Reviews

Three Codex passes (read-only): the host tools and the live harness (base c7c35fe); the counted protocol and its harness before any counted run; the MIXED-path harness before its runs. Every finding was checked against the code; the fixes are separate commits that name the review. Found during the runs and fixed for the next set, with the earlier rows kept as err: the cut helper could not find the stereo with the gate off (8d2cffb); the stereo's start could take longer than 3 s on a loaded Mac (f83d99c); the live batch parser's pattern did not match `live.py`'s line (2e6a68a, the batch rescored from its unchanged logs).

## Guest `po` state

No reboot: QEMU pid 54391 and `ifs-po.bin` (SHA-256 6795d121...) are unchanged. The counted software sets stopped our SLM instance and ran the stack from `/tmp/po/bin`; the live set on the new build ran it under our SLM instance from `/tmp/po/bin` (`tests/target/stack.sh build`). After the last run `stack.sh boot` started the boot image's stack again under `/dev/slm-po`, and `pullctl doctor` passed. `/tmp/po/bin` now holds the detection lane's build.

## For the docs lane (facts to fold in, not done here)

- QNX-MAP row "io-sock: sound in from the host" can add: a live Mac microphone through the gate, labelled LIVE, raised SIREN from a siren played through the air (`evidence/live/live-room-green.log`), red `live-room-red.log` (no siren, no SIREN). With music from the speaker the song raised false SIRENs (`live-music-*.log`).
- `docs/spikes/S1.md` "a Mac microphone code path, which no committed test has run" is no longer true for the gate path.
- The dash shows no word for LIVE input; only the stream's `source` says LIVE (for the web lane).
- The fault-survival line with music: with the song still in the microphone after the reference is lost, the warning came 10 blocks after the onset in every counted run on both builds, a miss under K = 8. The first runs' "5 of 5" and "15 of 15" for the reference cut are siren alone (`docs/PREREG-AMENDMENT-2026-12-11.md`).
- Counted live results are their own condition (one room, one Mac), never pooled with the recorded runs.
