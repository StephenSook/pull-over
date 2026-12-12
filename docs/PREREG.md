# Pre-registration: Pull Over

Written and committed before any counted run. Changes after the first counted run are new sections with their own date; the original text stays.

Date: 2026-12-10. Platform for every count: QNX 8.0.5 (805r1 image) in QEMU 11.1.4 under TCG, 4 vCPU, 4 GB, on a MacBook Pro M5 Pro. Every published number carries that label. Counts only; no claims about real-time latency on vehicle hardware, and no comparison with any other operating system.

## Definitions
- **Block**: 64 ms of audio stamped by the `mic` process when it is written to the ring.
- **Late block**: a block handled by `listener` more than 2 block periods (128 ms) after its stamp.
- **Dropped block**: a gap in the block sequence numbers seen by `listener`.
- **Hit**: the warning state is raised within K = 8 blocks (512 ms) of the labelled siren onset.
- **Miss**: no warning within K blocks of onset, for a clip labelled siren.
- **False alarm**: a warning raised on a clip labelled no-siren, or more than K blocks before a labelled onset.
- **Lead time**: labelled onset to warning, in blocks, from the event log.

## Conditions (5 runs each, fixed seed, fixed clip order)
1. **normal**: all processes at their designed priorities, fixed-priority channel.
2. **FLAT**: `PULLOVER_FLAT=1`, all processes at priority 10, no fixed-priority flag.
3. **flag-only**: designed priorities, fixed-priority flag removed.
4. **REFGATE=0**: residual gate (stereo-signal subtraction) off.
5. **stereo kill**: `tunes` and its media disk driver killed mid-run.

`floodgen` runs at its fixed load in every condition.

## Acoustic cases (pass counts published as they come out, failures included)
- **siren alone**: siren played, no music. Pass: hit in each run.
- **song with a siren inside it**: the stereo plays a song that contains a siren sound. Pass: no warning from the song's siren while the residual gate is on.
- **song plus a real siren**: the same song plus a real recorded siren at a different pitch and a lower level. Pass: hit in each run.
- **reference cut**: the stereo's reference signal is cut mid-run. Pass: the system fails toward the alert (`ref=LOST` shown, detection continues without subtraction).

## Classifier table
Hit, miss and false-alarm counts with Wilson 95% intervals on held-out clips, at siren-to-music ratios of +10, 0, -6, -12 and -18 dB. Held-out clip hashes are pinned in `ml/heldout.sha256` before training starts; a test fails if any held-out file changes. Lead time with the classifier on versus off on the same clips.

## Fallback, stated now
If the live acoustic path misses its counts, the song is mixed into the microphone feed inside the `mic` resource manager with a known delay, labelled "mixed in software" wherever it is shown. The live acoustic path stays in the film for the cases it passes.

## What would make us change the claim
- If FLAT shows no more late or dropped blocks than normal across 5 runs, we publish the null and the QNX beat leads with fault survival (stereo kill, AI kill, restart), not scheduling.
- No direction arrow is shown unless a measured direction test at known bearings passes.

## Amendment 2026-12-12: lane PO-ML3

Prototype, not for real-world use.

Committed before any counted run of lane PO-ML3; `git log` shows the order. Every earlier text and result stays as it is. This section states the build under test, the new test clips (pinned by SHA-256), every condition, how each case is scored, the pass rule and the merge rule. Nothing in it was chosen after a detector ran on the new clips.

### The two builds

- **Build 3** (`b3`): commit `199d12a`, main when this lane started. It is the shipped build.
- **The candidate** (`ml3`): the commit this section is committed in, or a later commit on branch `lane/po-ml3` whose `src/`, `Makefile.qnx`, `ml/export` and `config/` match it. The harnesses refuse anything else (`tests/target/prereg_ml3.py` `preflight()`).

What the candidate changes, in the listener's decision rule only (`src/core/siren.cpp` `SirenDetector::steady_tone()`, `src/core/state.cpp` `step()`, constants in `src/core/tuning.hpp`): a block is a *plain* block when it is tonal, has no second harmonic, its strongest line holds at least 97% of the band's energy across at most 2.6 bins, and the band holds at least 85% of the block's energy. When the newest 8 blocks hold at least 5 plain blocks within 10 Hz of the newest plain block's pitch, every other candidate block within 31.25 Hz of it, and no candidate block that is not tonal or is fast, the block is a *steady tone*. A steady-tone block cannot start a warning, with or without the AI check's hint. It still counts as a siren block, so it holds a warning that is already up, and the first block off the line can raise. A siren sweeps or steps to its next tone; a reversing beeper stays on one clean line. The AI check is unchanged: it can still only lower the bar for a raise, never stop one.

Chosen on seen data only, before this section (`evidence/prereg-2026-12-12-ml3/dev/`): the 39 alarms of `ml/alarms-ml2` (all now seen, including the 13 held out by lane PO-ML2), the two counted car alarms, and the simulated dev and fresh sets in `ml/data/sim` (the 13 fresh sirens of `ml/fresh` are also seen). On those, build 3 raised 246 false alarms on the alarms and the candidate 236; siren hits within K were 2321 for both, with no hit lost, none gained and no first raise moved; songs alone raised 4 on both. The change fixed two clips (Freesound 878172 and 882933, both steady reversing-type beeps) in most situations. It does not fix car alarms, which imitate sirens, or a steady beeper heard with the song still in the microphone (the band then holds less than 85% of the energy). A sweep of every constant is in `sweep.txt`. The candidate's unit tests are red on build 3's rule and green on its own (`evidence/prereg-2026-12-12-ml3/unit/`).

A risk stated now: a siren made of pure steady tones (a hi-lo with no harmonics, each tone held long) can be held off until its first step to the next tone. On the seen data no hit was lost; the new sirens below test it.

### The new test clips

All from Freesound, licence CC0 1.0 alone (read on each sound's page; `ml/alarms-ml3/manifest.csv` names the sound, author, page and licence of each). How they were chosen, in this order, before any detector ran on them:

1. `ml/alarms-ml3/search.py`: 47 Freesound searches with the licence filter "Creative Commons 0", 2 result pages each, titles and ids only (`candidates.csv`, 910 results).
2. `ml/alarms-ml3/select.py`: a fixed title rule, written before the results were read: no id used before (any `ml/alarms-ml2` clip, either counted car alarm), a word of the group in the title and none of the excluded words (music, synth, siren in an alarm title, air raid in a siren title, and more), at most 2 per query, at most 10 car alarms, 20 other alarms and 14 sirens (`selection.txt`).
3. `ml/alarms-ml3/fetch.py`: each sound's page read; kept only if its licence is CC0 1.0 alone and, for an alarm, no tag names a siren, police, ambulance, emergency vehicle or fire engine; the HQ preview decoded to 16 kHz mono PCM16, the first 30 s of an alarm and the first 60 s of a siren. Kept: 5 car alarms, 18 other alarms, 14 sirens. Not kept (2, `excluded.csv`): 397787 (other: siren-like tag: siren); 874698 (other: siren-like tag: siren,sirens).
4. The sirens' on-regions were labelled by eye from 0 to 3 kHz spectrograms (`ml/alarms-ml3/spectrograms.py`, no detector code) into `ml/alarms-ml3/siren_regions.csv`. Each siren's test segment is the first 3.0 s of its first region at least 3.0 s long. 12 of the 14 sirens have such a region and are in the test; not in the test, with no on-region of 3.0 s: 643047, 135160.

No detector, host or guest, has run on any of these clips before this section is committed.

New non-siren alarms (passes 1 to 3; 32 blocks of silence, then the alarm):

| Clip | Freesound id | Kind | Title | SHA-256 |
|---|---|---|---|---|
| `alarm-396137.wav` | 396137 | car alarm | Miscjdr_ Car Alarm remote clicks locks and be... | `fedd8ca8ee344e1e65580d726baa8c1421a90629f163a6b9278e7a317bf7bf91` |
| `alarm-548471.wav` | 548471 | car alarm | car alarm shorter.wav by Dienamyte | `e2d4ce7de9e3060b4c29a5f970476f56f991eda121510cbef3e403404f83c624` |
| `alarm-406916.wav` | 406916 | car alarm | parking lot communal taxi station quiet with ... | `f993ef421780b800796e29f55ac405f45d346a68aeaa0fdcf1384adcd8f8f3ea` |
| `alarm-405074.wav` | 405074 | car alarm | traffic light intersection small town morning... | `91803293000ccd10d07c1f9f02d1dd4aaff259f4e271aef5536b06b8fe1677f9` |
| `alarm-413919.wav` | 413919 | car alarm | street corner small town medium to light traf... | `0e79a478a3ac17367547971d7a6caf1d470523c17d11ebb527af325fcd2fa726` |
| `alarm-763015.wav` | 763015 | other alarm | low beep by 6JamesIIV | `5cd9dbb99974885c2204bde587d2d62422248ff1090e181fdb4bf9b83fb53e31` |
| `alarm-883519.wav` | 883519 | other alarm | Parking Sensor Proximity Beeps by Qvantor | `aeb2f880bfe8501193804d51dcda66fe291bc2bc30ae8c676bbe051021b66e38` |
| `alarm-567294.wav` | 567294 | other alarm | 200505 Reversing truck beeps, alley, 6am.wav ... | `67345b813066f9d1dc7fb28774d98d155678410bbc63dcf1e5f48228be7b60dc` |
| `alarm-449080.wav` | 449080 | other alarm | Beeps & Brakes ~Construction Site Trucks by B... | `62ba786b04dcf245478051034f67c54b1e8990e5035a7d2e2ed4f49da445347a` |
| `alarm-406886.wav` | 406886 | other alarm | truck big diesel water tank start back up sho... | `9e6ace1a87d4c153d429c3f1c64425e750253f5c8bf7a53b75efb398c9dd3ea4` |
| `alarm-635578.wav` | 635578 | other alarm | hallway large ventilation art department scen... | `20e1e6b81a24f3a8ebc435166c7d99bc191e68eaa375c8511db080adfe82e240` |
| `alarm-530094.wav` | 530094 | other alarm | smoke detector fire alarm sound effect by Gar... | `392415dee29403baaf7ea608c854adc1d7e7559cee496cf0d774da697527c737` |
| `alarm-170944.wav` | 170944 | other alarm | smoke_alarm_piep_piep by Jan18101997 | `fb2ab52af0f28eefaa683de28877f965fc3111432e01618e0f282fd444e3075d` |
| `alarm-623746.wav` | 623746 | other alarm | 2022-03-11-nccu-fire-alarm-zoom-h5-xyh-5.wav ... | `0974c5dc227d783d2f2431bec0910e41c0c9252759eeef4dc5df53697119607b` |
| `alarm-554776.wav` | 554776 | other alarm | Old Broken Fire Alarm.wav by oddbro2020 | `d93c9183a332f43019fbf55c5d04cbf31d9dcf38f9c2a816ad60154c8c1b583e` |
| `alarm-171043.wav` | 171043 | other alarm | Mechanical alarm clock is ticking (SLAVA).wav... | `7cab719589a57e2efb82044b5bc794d1304fc53a0e121bac669e2eed47c2d3b5` |
| `alarm-210612.wav` | 210612 | other alarm | Alarm Clock by mefrancis13 | `53e26cf6e894f87c98fd23b3e2a0d4ee8305f182305c533861e1306699c1e92f` |
| `alarm-873787.wav` | 873787 | other alarm | Alarm clock beeping (digital, 20 seconds) by ... | `ee1be741c30f6c500e966aeb5f6082e91e1164c30b0af60b725b5cb9b160c966` |
| `alarm-96063.wav` | 96063 | other alarm | alarm beep electronic.wav by reecord2 | `c7eedf2bf4d602e325e6504c18b885d917f62d973f0041d62076d4051335c5f6` |
| `alarm-666272.wav` | 666272 | other alarm | Alarm.mp3 by Music_m | `b6f601f0eea5fc3a25702c026d8dd5e4e4087118127eadecf540b6ea3a61da26` |
| `alarm-806272.wav` | 806272 | other alarm | Digital alarm clock pure tone 884hz by Sadiqu... | `dcdc7898330eebc0e4b4b73d88b8b105f8d701469748853f28a1906daf20ef4f` |
| `alarm-451848.wav` | 451848 | other alarm | door wood heavy back door with metal latch op... | `0608abfb6443daaf4bad0b5ee7d34c8816349377f522de90ae4a0768234bf068` |
| `alarm-801591.wav` | 801591 | other alarm | Small Alarm SFX by MamickaBeeGames | `cc02d538dcc53b93c32e7f915f1e5f546a49c723ae880fa700dcb743c60e111d` |
| `song60.wav` | (our song) | the stereo's song | late-drive_take1, first 60 s | `91b177d34a6dc40f6cbcca7ff0f3057bfe274800ca9c3b43bc7545216706efbb` |

New sirens (passes 4 to 7) and the songs:

| Clip | Freesound id | Segment start (s) | Title | SHA-256 |
|---|---|---|---|---|
| `siren-s882918-15dBFS.wav` | 882918 | 0.0 | Ambulance Siren Passing By by Qvantor | `904d106a867a21b5f21bbdb9828d8455a89d8ab1108e41dc4c3bf6c9ab00348c` |
| `siren-s882918-21dBFS.wav` | 882918 | 0.0 | Ambulance Siren Passing By by Qvantor | `2ac0cb504155bfaadf72544043833ae635207082ffd503115e0c6f97e3a603cb` |
| `siren-s527697-15dBFS.wav` | 527697 | 6.1 | Tel Aviv Israel street ambience - traffic and... | `8755fa730a26a91481e910ff87e2da64a0aaed79b2509540514149b748758dda` |
| `siren-s527697-21dBFS.wav` | 527697 | 6.1 | Tel Aviv Israel street ambience - traffic and... | `609ecf2d81d160bf6c0825b2c07b822ab563317a636e6ad7930403d96d9aa247` |
| `siren-s746302-15dBFS.wav` | 746302 | 0.0 | Police Siren by TitanKaempfer | `1691f545b58a416f3f68ca9e6bbdf0cf96e7d755f1b169cb14a3a86a36a77a35` |
| `siren-s746302-21dBFS.wav` | 746302 | 0.0 | Police Siren by TitanKaempfer | `38183fef813a57cbc4a8c999b74f0dd638040b2445c17a9b5ac5dbd78caf0b55` |
| `siren-s819369-15dBFS.wav` | 819369 | 0.2 | Fire Truck Siren by sapperlapje | `c22478711a51635bb6348a256bdf1a3571d9185bb8864b5e12722dfea19e0164` |
| `siren-s819369-21dBFS.wav` | 819369 | 0.2 | Fire Truck Siren by sapperlapje | `1730b06a6844f43bf722ebacd0394f56604425b3b8a0fe4b6265a9c0ebd4c402` |
| `siren-s569843-15dBFS.wav` | 569843 | 0.0 | siren_of_the_fire_truck.wav by monosfera | `a4d5ae93ff33e4ff181aa391270fd92db1f244795bdabf6ef371cf13b4c05b06` |
| `siren-s569843-21dBFS.wav` | 569843 | 0.0 | siren_of_the_fire_truck.wav by monosfera | `0112e6ffcca80c69bf85a9c1ecad51ad40b44b449e813dbd39e7b4bb8972065f` |
| `siren-s706295-15dBFS.wav` | 706295 | 0.0 | Siren fire engine British by SoundingSam | `a9339120b651cc6a8b842607dee0021273922ee6625d774dde5ed6cdd2ce4c27` |
| `siren-s706295-21dBFS.wav` | 706295 | 0.0 | Siren fire engine British by SoundingSam | `d6d84ec6b707ab93b21d8f1435f7a8c98765d6806c60d17cc8e7bba7eed5990c` |
| `siren-s442986-15dBFS.wav` | 442986 | 0.0 | Fire Truck Siren.m4a by raceynovel | `b541c48c0a4dd1ce14ae8480e686dca8564e8b49229e775be28194de455189b6` |
| `siren-s442986-21dBFS.wav` | 442986 | 0.0 | Fire Truck Siren.m4a by raceynovel | `3e088ae1f3a6cb575b0df7c26fe29e694e8389260a64dda0a938898c5fbde054` |
| `siren-s802079-15dBFS.wav` | 802079 | 0.0 | Distant police siren by TuneSeeker | `1bdfc452caa1bcce4c4659e1c526d2d27e05c0427dc78e8553e28db082ae8408` |
| `siren-s802079-21dBFS.wav` | 802079 | 0.0 | Distant police siren by TuneSeeker | `77c93c7ae600cc7064e7ed82a562e6fbdba2c3de4d959ba6d904deaad85db060` |
| `siren-s171221-15dBFS.wav` | 171221 | 0.0 | Siren Dutch emergency services.mp3 by QuickSi... | `e424af01687b58d84327150a7af698b06a00a6c84141ffeee9032298fd13fbfe` |
| `siren-s171221-21dBFS.wav` | 171221 | 0.0 | Siren Dutch emergency services.mp3 by QuickSi... | `57b6eed6ca3200f71b448a9a8ea4bd42b6541d807f652951f8b95d36f60d396a` |
| `siren-s366440-15dBFS.wav` | 366440 | 0.0 | Comical Emergency Siren by Jofae | `3b0e2df60162ac1f1cb05400945304f3b4aa9b8ef1e9f21b56814408e3c16417` |
| `siren-s366440-21dBFS.wav` | 366440 | 0.0 | Comical Emergency Siren by Jofae | `d846c4fd4f5e867a04135025ecd003388ee9fc041be63019a2a98a7c9d736640` |
| `siren-s479900-15dBFS.wav` | 479900 | 0.0 | R18-45-European Siren.wav by craigsmith | `3d71a19e5abbb1bf9ab686718a116235427abe78230a315541d279fcab8f21ac` |
| `siren-s479900-21dBFS.wav` | 479900 | 0.0 | R18-45-European Siren.wav by craigsmith | `d0993b82134ee0b29e12e7b7ec831b1b4c3ee274a90d070a54295869774ffb02` |
| `siren-s438700-15dBFS.wav` | 438700 | 1.0 | G44-07-Emergency Siren.wav by craigsmith | `a0322cbfac875f249e1feff4e219433045d4fb41414108500e2badb746bf2c67` |
| `siren-s438700-21dBFS.wav` | 438700 | 1.0 | G44-07-Emergency Siren.wav by craigsmith | `f251fec70e7de0123e181803de738cd5e857476d6dca8b6b282f2b1170c52be0` |
| `song-m01-40s.wav` | (lane PO-ML's song m01) | | | `97964357577db1a90025f6a3f513766a6b85298f41859fe994c0648ae9e28e3f` |
| `song-m16-40s.wav` | (lane PO-ML's song m16) | | | `7fb9063ee8ea33d4ad3717ce731916b6e1d223863afbbd8f44c5cf2830e49dca` |
| `song-n01-40s.wav` | (lane PO-ML's song n01) | | | `88222f6f0712c44eb3a4989d3c82a63d96117e113e6aa2be3649f1b5ce944519` |

The clip files are made by `python3 -I tests/target/prereg_ml3.py make` from gitignored data and never committed. The same lists are in `tests/target/prereg_ml3_alarms.sha256` and `tests/target/prereg_ml3_sirens.sha256`; every run refuses if any clip differs. Each alarm clip is 32 blocks of silence, then the alarm at its own level. Each siren clip is 32 blocks of silence, then the 3.0 s segment scaled to -15 or -21 dBFS RMS. The songs are lane PO-ML's three 40 s songs, byte for byte the files pinned in `tests/target/prereg_ml_clips.sha256`, and `song60.wav`, the first 60 s of our song `late-drive_take1` (the same file lane PO-ML2 pinned).

### What runs, in this order

**1. Host** (`python3 -I ml/alarms-ml3/host_eval.py`, output `evidence/prereg-2026-12-12-ml3/host/`). po_sim (`tools/po_sim.cpp`), the host model of the listener's decision path on the same C++ core, built with the host compiler from `git archive` of each build's commit. No QNX. Cases, for each build:

| Set | Case | Input | Conditions |
|---|---|---|---|
| alarms | `a<id>` | the alarm clip; the song `song60` as the stereo's reference | normal (reference, AI on), AI-off, REFGATE=0 (no reference, AI on) |
| alarms | `b<id>` | the alarm clip plus the song 80 samples late (the MIXED path); same reference | same three |
| alone | `a_s<id>_<L>` | the siren clip; song m01 as the reference, not in the clip | normal, AI-off |
| sirens | `<song>_s<id>_<L>` | the siren clip plus the song (m01, n01) 80 samples late; the song as the reference | normal, AI-off |
| sirens | `watch_<song>` | the song alone (m01, m16, n01), 40 s | normal, AI-off |

The song starts 2 s before the clip. po_sim's AI model uses hop 8.

**2. Guest** (`python3 -I tests/target/prereg_ml3.py run`, output `evidence/prereg-2026-12-12-ml3/guest/`), on guest po-b: QNX 8.0 (our image on the 805r1 quickstart) in QEMU under TCG, 2 vCPU, 2 GB, on a MacBook Pro M5 Pro shared with other work. Recorded audio only (REPLAY, or MIXED when the stereo's song is added in software); no speaker or microphone. Both builds are built in the qnx-dev container from `git archive` of their commits, pushed to their own folders on the guest, and copied into `/tmp/po/bin` before each pass (the listener's SHA-256 is checked on the guest before the pass starts). `po_floodgen` runs at its fixed load for the whole of every pass. Each entry below runs once for build 3, then once for the candidate, in this order:

| # | Set | Script | Condition | Runs |
|---|---|---|---|---|
| 1 | new alarms | `prereg_ml3_run.sh ... alarms` | normal | 1 |
| 2 | new alarms | same | AI-off | 1 |
| 3 | new alarms | same | REFGATE=0 | 1 |
| 4 | new sirens under songs, and songs alone | `prereg_ml_run.sh` on the new sirens | normal | 1 |
| 5 | same | same | AI-off | 1 |
| 6 | new sirens alone (the stereo plays, the clip has no song) | `prereg_ml3_run.sh ... alone` | normal | 1 |
| 7 | same | same | AI-off | 1 |
| 8 | lane PO-ML's MIXED set (13 seen sirens under 2 songs, 2 levels; songs alone) | `prereg_ml_run.sh` on `prereg_ml_clips.sha256` | normal | 1 |
| 9 | same | same | AI-off | 1 |
| 10 | the software set (`c1` siren alone, `c2` the song's own siren, `c3` song plus a real siren, `r1`, `r2`, `ca`, `cb`) | `prereg2_run.sh` | normal | 3 |
| 11 | same | same | AI-off | 3 |

Guest cases: `a<id>` the stereo plays `song60` but the clip has no song (source REPLAY); `b<id>` the same clip with the stereo's song mixed in (`--mix`, source MIXED). `a_s<id>_<L>` the stereo plays song m01, the clip has no song (REPLAY). The MIXED set's cases and checks are lane PO-ML's (`tests/target/prereg_ml.py` `score()`), and the software set's are `tests/target/prereg2.py`'s, unchanged.

### Scoring

A raise is a transition into SIREN from any state other than CLEARING or SIREN (guest: from the listener's own log lines, at a block inside the case's replay; host: from po_sim's per-block trace, which must give the same count as po_sim's own). A hit is a raise 0 to 8 blocks (K) after the onset, block 32 of the clip. Every raise on an alarm clip or a song alone is a false alarm. A guest case is `err` (never a pass, never a count) on the same checks as lane PO-ML2's held-out negatives: started twice, its replay of its own pinned clip did not finish or has another length in blocks, replay events or listener lines inside it of another source, no listener line inside it, the stereo did not start or is not the one that started the case at its end, the AI setting is not the condition's; a whole pass is `err` when the guest run failed, the listener's settings do not match the condition, the load ended early, the block counters could not be read, listener lines were lost or unread, or the pass did not end. Every `err` is published with its reason.

### The pass rule (the product's own bar, unchanged)

No raise on any new alarm, in any condition, and a hit on every siren. Stated now: we expect both builds to fail it. Car alarms imitate sirens, and some will raise on both builds.

### The merge rule

The candidate merges only if, on these runs, every one of these holds:

1. Its false alarms on the new non-siren alarms (guest passes 1 to 3, all cases, `a` and `b`) are strictly fewer than build 3's.
2. Its siren hits are not fewer than build 3's on: the new sirens (guest passes 4 to 7: under songs and alone); the existing siren-alone software set (software set `c1`, passes 10 and 11); and the siren-under-song gate-on software set (software set `c3`, passes 10 and 11, and lane PO-ML's MIXED set, passes 8 and 9, all with the stereo gate on).
3. Songs alone raise no more than on build 3 (the `watch_` cases of passes 4, 5, 8 and 9).
4. Every planned case of both builds was scored, once, and valid.
5. The host scoring (step 1) agrees on the new clips: candidate false alarms on the new alarms strictly fewer, new siren hits not fewer, songs alone no more.

Otherwise build 3 stays the shipped build, and this lane's result is published as an honest attempt in `evidence/prereg-2026-12-12-ml3/` and `docs/lanes/po-ml3.md`. `tests/target/prereg_ml3.py` and `ml/alarms-ml3/host_eval.py` print each part and exit 0 only when their parts hold.

If a guest run is invalid for a reason outside the detector (the guest command failed, a stereo did not start, listener lines were lost), the whole guest step may be run once more, from the start, into a new empty folder; both are published and the merge rule is read on the second. Nothing else is repeated.

Fixed now, whatever the results: no constant, threshold, clip, case or condition changes after the first counted run; no clip is dropped after it was looked at; nothing is tuned on these clips. If the candidate fails, any later attempt needs new clips and a new section.

## Result note 2026-12-12: lane PO-ML3

Added after step 1 of the section above ran. Nothing above is changed.

Step 1 (host) ran in full: 288 cases per build, every one scored. The candidate and build 3 give the same counts: 103 false alarms each on the new alarms, 60 siren hits each within 8 blocks on the new sirens, and no raise on the songs alone (`evidence/prereg-2026-12-12-ml3/host/`). Part 5 of the merge rule fails, so the candidate cannot merge whatever the guest shows. Build 3 stays the shipped build.

Step 2 (guest) was not run. This departs from "What runs, in this order". The reason: no guest result can change the decision, and the lane's brief says to stop and write up when the host result does not beat build 3. The harness, the pins and the clips are unchanged, so the guest step can still be run exactly as written; its result would be published beside this note.

The new clips are now seen. Any later attempt needs new clips and a new section, as stated above.
