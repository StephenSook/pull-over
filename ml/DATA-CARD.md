# Data card: Pull Over siren classifier

Written 2026-12-10, before any training. The downloaded datasets are not in this repo (`ml/data/` is gitignored); this card, `ml/heldout.sha256` and the scripts let anyone rebuild them. Our own songs' MP3s are in git under `ml/own-music/audio/` (added 2026-12-12).

The classifier is a helper. It can only make the hand-built DSP detector raise sooner. It never raises a warning alone.

## Sources

### 1. sireNNet (obtained, used)
- Title: "sireNNet-Emergency Vehicle Siren Classification Dataset For Urban Applications". Arya Shah, Amanpreet Singh. Mendeley Data, version 1, published 2023-02-14.
- Page: https://data.mendeley.com/datasets/j4ydzzv4kb/1 . DOI 10.17632/j4ydzzv4kb.1.
- Licence: **CC BY 4.0**. Read on the dataset page ("CC BY 4.0"), in the Mendeley public API record (`https://data.mendeley.com/public-api/datasets/j4ydzzv4kb`, licence `Creative Commons Attribution 4.0 International`) and in the DataCite record for the DOI (`cc-by-4.0`). Attribution: Shah, A. and Singh, A. (2023), sireNNet, Mendeley Data, V1, doi:10.17632/j4ydzzv4kb.1. Changes we made: downmix to mono, resample to 16 kHz, mixing with other audio.
- The licence text on Mendeley adds: "further permission may be required for any content within the dataset that is identified as belonging to a third party." The authors describe their own collection steps as scraping siren audio from the internet, then augmenting it, and they uploaded "the final version ONLY which includes the augmented datapoints." We have not traced any clip to its original source. Rights in the original recordings are therefore NOT VERIFIED by us.
- File: `sireNNet.zip`, 826,234,457 bytes, sha256 `a4c18b81c78d0ef26ba5bab718645b078d8fd93b0c3c6de54b4cd1bab224b8d9` (matches the hash Mendeley publishes). Downloaded 2026-12-10 by `ml/fetch_data.py`.
- Contents: 1,675 WAV files, all 44.1 kHz, 2 channels, 16-bit PCM, 3.00 to 3.02 s.

| class | files | originals `sound_N` | augmented twins `sound_N_1` |
|---|---|---|---|
| ambulance | 400 | 200 | 200 |
| firetruck | 400 | 200 | 200 |
| police | 454 | 227 | 227 |
| traffic | 421 | 421 | 0 |

We treat ambulance, firetruck and police as `siren`, and traffic as `not_siren`.

### 2. Asif et al. 2022, figshare (NOT obtained)
- "Large-Scale Audio Dataset for Emergency Vehicle Sirens and Road Noises". Usaid, Asif, Rajab, Hussain, Munaf, Wasi. figshare item 19291472, version 2, DOI 10.6084/m9.figshare.19291472.v2. Described in Scientific Data 9:599 (2022), doi 10.1038/s41597-022-01727-2.
- Licence: NOT VERIFIED on its own page. The figshare API v2 record (`/v2/articles/19291472` and both `/versions/1` and `/versions/2`) returns a licence of `null`. The DataCite record for the DOI lists `Creative Commons Zero v1.0 Universal` (`cc0-1.0`). The journal article is CC BY 4.0; that licence covers the article, not the data. Our earlier research notes called the data "CC BY 4.0"; that was the article's licence.
- Why not obtained: on 2026-12-10 the figshare article page and the download endpoint (`https://ndownloader.figshare.com/files/<id>`) answered scripted requests with HTTP 202, an empty body and the header `x-amzn-waf-action: challenge`. That is a bot challenge. We did not try to get around it.
- To add it later: download `Emergency Vehicle Sirens.zip` (1,086,241,971 bytes, md5 `c1ecd379f4733a8cce25d989f8288699`) and `Road Noises.zip` (1,208,215,622 bytes, md5 `0a31a070604c32450a2a2c497c5f8d13`) in a browser into `ml/data/raw/asif/`, then run `ml/fetch_data.py asif`, which checks size and hash. Adding it changes the held-out set, so it needs a new dated section here and new held-out pins committed before any training that uses it.
- The paper says 100 of its 900 siren files and 110 of its 900 road files came from online datasets; the rest were recorded in Karachi.

### 3. Music: our own generated songs (added 2026-12-10, after the first pin, before any training on them)
- Provenance: generated for this project on 2026-12-10 with Suno V6 through kie.ai on Stephen's account, from prompts and lyrics we wrote. No third-party music. Each song folder in `ml/data/raw/own-music/` held the generation record (`record.json`: task id, model, style prompt, both takes); the request and pins are committed as `ml/own-music/<song>.json`, and the eight MP3 takes as `ml/own-music/audio/` (2026-12-12, rights note in `ml/own-music/README.md`).
- Four songs, two takes each (8 MP3 files, 48 kHz stereo):

| song | style prompt (from record.json) | vocals | take 1 | take 2 | siren sound inside |
|---|---|---|---|---|---|
| windows-down | upbeat summer pop, female vocals, radio | yes | 26.65 s | 25.14 s | no |
| late-drive | smooth R&B slow jam, warm bass, soft keys, soulful female vocals | yes | 52.38 s | 57.85 s | no |
| city-lights-siren | hip-hop, trap, heavy 808, police siren sound effect in the hook, male rap | yes | 46.43 s | 43.21 s | yes, on purpose |
| alarm-drop | EDM festival, big room, wailing siren synth lead, big drops | instrumental | 198.71 s | 192.01 s | yes, on purpose |

- The two "siren inside" songs are hard negatives: music with a siren-like sound and no real emergency vehicle. They are labelled `not_siren`.
- These are generated songs, not commercial recordings. They are our best stand-in for car-radio music, but they are four songs from one generator, so they do not cover real music in general.
- Split by SONG, fixed by hand before any training used music: held-out = late-drive (both takes) and city-lights-siren (both takes); windows-down and alarm-drop give take 1 to train and take 2 to val. Pins (raw MP3s and decoded WAVs): `ml/heldout-music.sha256`, committed alone as 3be46a0 before mixing. `ml/heldout.sha256` was not changed.
- Decode (`ml/prepare_data.py`): `soundfile` reads the MP3, mean of the two channels, `resample_poly(x, 1, 3)` to 16 kHz, 16-bit PCM. Deterministic (two runs gave byte-identical files).
- Consequence: the only held-out song with a siren sound is city-lights-siren. alarm-drop is in train (take 1) and val (take 2), so its false-alarm count is reported but is NOT held-out evidence.

### 4. Synthetic music placeholder (kept, labelled)
- 300 clips of 3.0 s made by `ml/synth_music.py` (chords with harmonics, a bass line, drum-like noise bursts; no pitch glides except a short low kick sweep). They are **SYNTHETIC**. Every row that contains them is marked `synthetic=1`. No number measured on them is evidence about real music.
- Kept beside the songs for variety; in training they are now a minority of music examples (see `ml/train.py`).

## Processing (`ml/prepare_data.py`)
1. Read each WAV from the zip in memory with Python (`python3 -I`); nothing is extracted or executed.
2. Mono: mean of the two channels.
3. Resample 44.1 kHz to 16 kHz with `scipy.signal.resample_poly(x, 160, 441)` (scipy 1.18.1 defaults).
4. Store as 16-bit PCM: `clip(round(x * 32768), -32768, 32767)`.
5. Exact duplicates (identical decoded audio): 4 ambulance originals duplicate others (76 = 73, 77 = 74, 78 = 75, 130 = 129), and so do their 4 twins. The lowest number is kept; the 8 others are dropped.

The output is deterministic: two runs produce byte-identical files.

## Splits (by source file, never by window)
Seed 20261210. Adjacent sireNNet numbers are far more alike than random pairs (median correlation of mean log-mel fingerprints: police 0.981 adjacent vs 0.763 random; traffic 0.982 vs 0.876; ambulance 0.870 vs 0.754; firetruck 0.789 vs 0.616). So adjacent clips probably come from the same source recording, and a random file split would leak recordings across splits.

Rule, applied per class to the originals:
1. **Runs**: consecutive numbers are linked when their fingerprint correlation is above 0.9. A run is the split unit.
2. Walk the runs in number order (cyclic) from a seeded start. Held-out takes whole runs up to 15% of the class; then val takes the next whole runs up to 15%; the rest is train. Held-out and val are each one stretch of numbers whose edges fall on run boundaries.
3. A run longer than 15% of its class always goes to train. Traffic 401 to 600 is one such run.
4. **Guard band**: a train or val original within 2 numbers of a held-out original, or a train original within 2 numbers of a val original, is dropped.
5. An augmented twin follows its original. Twins of train originals are used for training. Twins of val, held-out and guard originals are dropped; evaluation uses originals only.
6. Synthetic music: seeded shuffle of the 300 indices, 45 held-out, 45 val, 210 train.
7. Our songs: by song, see Sources section 3.

| class | held-out | val | train originals | train twins | guard | dropped |
|---|---|---|---|---|---|---|
| ambulance | 27 (numbers 72 to 101) | 27 (104 to 131) | 136 | 136 | 6 | 8 duplicates, 60 twins |
| firetruck | 30 (204 to 233) | 28 (236 to 263) | 136 | 136 | 6 | 64 twins |
| police | 30 (639 to 668) | 20 (671 to 690) | 171 | 171 | 6 | 56 twins |
| traffic | 63 (650 to 712) | 58 (715 to 772) | 294 | 0 | 6 | 0 |
| synth_music (SYNTHETIC) | 45 | 45 | 210 | 0 | 0 | 0 |

Held-out total: 195 files (87 siren, 63 traffic, 45 synthetic music). Their sha256 values are pinned in `ml/heldout.sha256` (paths relative to `ml/`; check with `cd ml && shasum -a 256 -c heldout.sha256`). `ml/eval.py` refuses to report anything unless every pin matches, and `ml/tests/test_heldout_pin.py` fails if any pinned file changes.

## Mixes (`ml/mix.py`, seed 20261211)
Ratios: +10, 0, -6, -12 and -18 dB, siren (or traffic) to background.
- Foreground and background are trimmed to the shorter length. RMS is taken over the whole clip, and any noise recorded inside the foreground clip counts as foreground.
- The background is scaled so that 20 log10(rms(fg) / rms(bg)) equals the ratio, then added.
- The sum is scaled to -26 dBFS RMS, and scaled down further if its peak would pass 0.99. Stored as 16 kHz 16-bit PCM.
- For one foreground clip and one background type, the same background clip is used at all five ratios.
- `ml/data/mixes/manifest.csv` has a row per mix with the licence of each part and a combined `licence` column, a `synthetic` flag and a sha256.

Held-out items: siren alone 87; siren + traffic 87 x 5 = 435; siren + synthetic music 435 (SYNTHETIC); traffic alone 63; traffic + synthetic music 63 x 5 = 315 (SYNTHETIC); synthetic music alone 45 (SYNTHETIC). Val has the same kinds built from val clips. These 2,598 mixes are byte-identical before and after the song kinds were added.

Song kinds (added 2026-12-10, seed 20261212; songs are cut into non-overlapping 3.0 s segments from the start, segments under -50 dBFS RMS would be skipped and none were):
- siren + song: background is a segment of a song with no siren sound (held-out: late-drive), 87 x 5 = 435;
- siren + siren_song: background is a segment of a song with a siren sound (held-out: city-lights-siren), 435;
- traffic + song: background from any held-out song segment, 315;
- song alone: every held-out segment, 65 (late-drive 36, city-lights-siren 29).
Val: 375, 375, 290 and 72 (windows-down take 2: 8 segments, alarm-drop take 2: 64).

Training mixes are made on the fly from train clips only (random ratio, random gain, random offsets) and are not stored.

## Evaluation protocol (fixed before training)
- Model under test: the int8 model as exported, run by `ml/int8_ref.py`. The float model is reported beside it.
- Each item is 3.0 s. Front end per `ml/frontend.md`; 32-frame windows every 16 frames gives 4 windows per item.
- A window is positive when the int8 siren logit is greater than the not-siren logit.
- An item is called siren when **any** of its 4 windows is positive.
- Hit: a siren item called siren. Miss: a siren item not called siren. False alarm: a not-siren item called siren.
- Counts are reported per kind and per ratio, with Wilson 95% intervals (`ml/stats.py`).
- Rows built only from real clips (siren alone, siren + traffic, traffic alone) are the measured result. Rows with synthetic music are labelled SYNTHETIC and are not evidence about real music.
- Song rows (added 2026-12-10) are reported separately, plus int8 false alarms per song take for song alone and traffic + song. Val takes appear in that table labelled as not held-out.
- A first training run that used only synthetic music was stopped from use when the songs arrived; it was never scored on held-out (`ml/runs/synth-only`, val only).
- Val is used for model selection only. Held-out is scored once the model is frozen; every held-out run is reported, failures included.
- Window-level counts are reported as a secondary table.

## Amendment, 2026-12-10, after held-out run 1 (written before run 2's candidates finished training)
Held-out run 1 (`ml/runs/main`, epoch picked by pooled val window accuracy, rule "siren when logit[1] > logit[0]") was scored and is reported in full. Its misses were low but its false alarms were high (traffic alone: 30 of 63 items). Val showed the same pattern (traffic alone: 27 of 58 items called siren by the float model), so the problem was visible without held-out. Because run 1's held-out result was seen before these changes were made, run 2's held-out numbers are weaker evidence than run 1's: the held-out set influenced the decision to try again, though not any setting.
Changes for run 2, every choice made on val only:
1. Epoch selection by window ROC AUC on val items with no synthetic audio (threshold-free; pooled accuracy favoured the larger siren class).
2. Two candidates trained with the same seed: A = rule 1 only; B = rule 1 plus training siren mixes drawn from -15 to +15 dB instead of -21 to +15 dB (below about -15 dB a training "siren" window is often indistinguishable from traffic). The candidate with the higher val AUC is used.
3. Operating threshold: siren when int8 logit[1] - logit[0] > T, with T the smallest integer whose window false-alarm rate on val not-siren items with no synthetic audio is at most 5%. Exported as `kSirenMarginThreshold`. The held-out tables report T and, beside it, T = 0.
Unchanged: the calibration percentile for activation scales is 100, chosen on val agreement before held-out run 1 (see `ml/quantize.py`); it applies to both runs.
Held-out is then scored once for the chosen candidate; that run and run 1 are both reported.

Outcome of the val choices: val window AUC (no synthetic audio) A 0.8838, B 0.8903, both at epoch 49, so B is used (`ml/runs/B_auc_m15`). T = 4 (val window false alarms 0.043, val window recall 0.622; at T = 0 they were 0.094 and 0.700). Candidate A was not quantised or scored on held-out.

## Amendment 2, 2026-12-10: a sweep to cut false alarms on unseen songs (committed alone, before any sweep training)
Why: run 2's held-out table (`evidence/ml/run2-shipped-heldout.md`) shows false alarms on songs the model has never heard (song alone: 18 of 65 held-out items) and lower recall at -12 and -18 dB. That table was read before this rule was written, so the held-out set again influenced the decision to try again, though not any setting below. If a model is chosen, scoring it will be the third use of the held-out set (run 1, run 2, this one).

Rules that protect the held-out set:
- Selection uses train and val data only. No held-out audio, held-out manifest row or `eval.py` output is read until one model is chosen by this rule.
- The sweep runs from a data pack (`ml/sweep_modal.py pack`) that holds only train clips, val mixes and train-song segments. Held-out rows are dropped from `splits.csv` and `manifest.csv` before any audio file is opened.
- The held-out pin test is not run during the sweep (it reads held-out files to hash them); it is run after the choice.

Search: 24 to 48 trials, listed in `ml/sweep_modal.py` and fixed before training. Each trial is one setting of: width (8/16/32 up to 16/32/48), siren-to-background ratio floor for traffic and for music, level range, pitch shift, time stretch, share of song-only negatives, SpecAugment-style time and band masks, dropout, weight decay, label smoothing, epochs and learning rate. Trial 0 (B0) is run 2's recipe in the sweep's code. Every trial has at most 20,000 parameters and uses the same front end (64 mel bands x 32 frames), the same int8 quantisation (`ml/quantize.py`, calibration percentile 100) and the same export path (`ml/export.py`, KAT). Seed 7 for every trial. Inside each training the epoch is chosen as in run 2 (float window ROC AUC on val windows with no synthetic audio).

Each trial trains three times:
- full: all train clips;
- LOSO-wd: windows-down (its train take) removed from training, and every val item that contains windows-down removed from the epoch choice and from T;
- LOSO-ad: the same for alarm-drop.
The two songs are the only songs outside the held-out set, so leaving one out gives a song the model has never heard, as the held-out songs are.

Threshold rule (unchanged from run 2): siren when int8 logit[1] - logit[0] > T, with T the smallest integer >= 0 whose int8 window false-alarm rate on val not-siren windows with no synthetic audio is at most 5%. A LOSO training sets its own T without the left-out song's items. The full training's T is the one that would ship.

Measures (int8 model, as it would be exported):
- FA_wd: the share of windows-down song-alone items called siren by the LOSO-wd model at its own T. Items are both takes cut into non-overlapping 3.0 s segments and levelled exactly as `ml/mix.py` makes song-alone items (16 items); an item is called siren when any of its 4 windows is above T. FA_ad: the same for alarm-drop (130 items) and the LOSO-ad model. FA_loso = (FA_wd + FA_ad) / 2.
- AUC: window ROC AUC of the int8 margin logit[1] - logit[0] over all val windows with no synthetic audio, full model.
- R12: item recall at T on val siren items at -12 dB with no synthetic audio (siren+traffic, siren+song, siren+siren_song; 225 items), full model.
- AUC_ref and R12_ref: the same two measures for the shipped run-2 model (its own qparams, T = 4), computed by the same code before any sweep training.

Score, lower is better: S = FA_loso - 0.5 x (R12 - R12_ref) - 0.5 x (AUC - AUC_ref). A point of song false alarms counts twice a point of recall or AUC, because false alarms on songs are the target.
Eligible: AUC >= AUC_ref - 0.005 and R12 >= R12_ref - 0.02 (no loss of recall).
Winner: the eligible trial with the lowest S. Tie-break, in order: lower FA_loso, higher R12, higher AUC, fewer parameters, lower trial number.

Confirmation against a lucky seed: the winner and B0 are each trained again (all three trainings) with seeds 8 and 9. The winner ships only if, as means over seeds 7, 8 and 9:
1. FA_loso(winner) <= 0.75 x FA_loso(B0) and FA_loso(winner) <= FA_loso(B0) - 0.05; and
2. AUC(winner) >= AUC_ref - 0.005 and R12(winner) >= R12_ref - 0.02.
Otherwise nothing new ships, run 2 stays, and `eval.py` is not run. If the winner ships, the seed-7 full model is the one exported, and `eval.py` is run once for it; its table is published beside run 2's, and both are kept.

Budget: Modal, one L4 GPU per trial. The cost guard in `ml/sweep_modal.py` estimates cost from container seconds times Modal's published per-second prices. It stops launching sweep trials at an estimated $4.50 and launches nothing after an estimated $6.00, so confirmation has room. If the guard stops the sweep early, the rule applies to the trials that finished; if confirmation cannot run, nothing ships.

Outcome, 2026-12-10: nothing new ships. All 32 trials finished under the guard. Six were eligible (7, 14, 15, 21, 26, 30). The winner by S was trial 30 (widths 12/24/32, 9,746 parameters; ratio floors -18 dB for traffic and music, level -52 to -6 dB, pitch 100 cents, stretch 0.08, most song negatives, light masks, dropout 0.25, label smoothing 0.05, 90 epochs, learning rate 0.002). At seed 7 it had FA_loso 0.421 (windows-down 4 of 16, alarm-drop 77 of 130), AUC 0.8847, R12 0.6533, T 9 and S 0.4234, against B0's FA_loso 0.602.
The confirmation did not hold. Means over seeds 7, 8 and 9: trial 30 FA_loso 0.586, AUC 0.8834, R12 0.6237; B0 FA_loso 0.608, AUC 0.8766, R12 0.4978. Condition 1 failed (0.586 is above 0.75 x 0.608 = 0.456). Condition 2 failed on both parts (AUC 0.8834 is below 0.8841; R12 0.6237 is below 0.6333). So run 2 stays, `eval.py` was not run, and the held-out set was not used a third time: it has been used twice (run 1, run 2).
What this shows: trial 30's seed-7 result was a lucky seed. Its FA_loso went from 0.42 to 0.70 across seeds, a spread wider than most gaps between trials, so a one-seed ranking of these settings is mostly noise. B0 retrained by the sweep code reached R12 0.45 to 0.57 across seeds, against run 2's 0.6533 (run 2 was trained by the CPU code with a different sampler, and may itself be a good draw). The lowest seed-7 FA_loso of any trial was 0.387 (trial 23, not eligible: R12 0.36). False alarms on an unheard song stay the open problem; this sweep found no setting that fixes them. Full table: `evidence/ml/sweep-amendment2.md`.
Cost: the guard estimated $3.68 for both smoke runs, the sweep and the confirmation. Modal's metered cost for the same apps was $3.32.

## Known limits
- Only one real siren source. The real negatives are street traffic from the same dataset and four generated songs. There is no commercial music, speech, horn-only or in-cabin audio yet.
- The threshold T was set on val, and both val songs also have a take in training, so val false alarms on songs are optimistic for a song the model has never heard. Held-out song false alarms (unseen songs) came out higher than the val target.
- Song segments from one take are not independent, and two takes of one song share most of their material; per-take intervals are narrower than the truth.
- sireNNet clips were scraped from the internet and augmented by its authors; the original recordings, places and microphones are unknown.
- Recording leakage is reduced by runs and guard bands, not ruled out: two clips from one recording can still land in different splits if their fingerprints differ.
- Wilson intervals treat items as independent. Clips from one recording are not independent, and the same background clip is reused across ratios, so the true uncertainty is wider than the intervals shown.
- Results are about these clips, offline, in Python. They say nothing about a car, a microphone or QNX timing.

## Amendment 3, 2026-12-11: a fresh held-out set for detection under music (host only)
Why: the held-out set above has been used twice (run 1, run 2) and its scores were read; the guest's counted case 3 used one held-out song and one held-out siren, and those results were read too. Work on detection under music (the listener's residual gate and raise rule, docs/lanes/po-ml.md) needs a set that nothing has been tuned on or scored on.

What it is (`ml/fresh/`): 13 recordings of emergency-vehicle sirens and 25 songs from Wikimedia Commons, none used before in this repo. One row per file in `ml/fresh/sources.csv`; `ml/fresh/commons.json` holds, per file, what the Commons API returned on 2026-12-11 (URL, size, SHA-1, licence short name and URL, author, description) and our SHA-256 of the file. `ml/fetch_fresh.py` refuses a file unless its size and SHA-1 match Commons, and a licence outside public domain, CC0, CC BY or CC BY-SA.
- Sirens (rule: a recording whose title or description names an emergency vehicle and its siren; not a civil-defence or factory siren, not a pronunciation, not synthesised): 5 from Work With Sounds (CC BY 4.0: two German tone-sequence sirens, a 1958 fire truck, a 2015 fire engine heard from inside, a 1958 fire truck from the driver's seat), 3 from Beeld en Geluid (CC BY-SA 3.0: two ambulances passing, driving off, arriving), 2 ambulance clips (CC BY-SA 4.0), a Washington DC police siren heard from an apartment (public domain), a Whelen wail, yelp and piercer on a fire engine (CC0), a Canadian fire truck's mechanical Q siren (CC BY-SA 4.0, the audio track of a video).
- Songs (rule: music heard on a car radio, pop, rock, country, hip hop, drum and bass, house, funk, at least 60 s): 7 by United States Air Force bands (public domain, works of the US government; composers named on Commons), 5 by Kevin MacLeod (CC BY 3.0), 12 by other artists under CC0, CC BY 3.0, CC BY 4.0, CC BY-SA 3.0 or CC BY-SA 4.0 (see `commons.json`). One more piece, "Persecución con sirenas" by Luis Alvaz (CC BY-SA 4.0), is music with a siren sound inside, used as the hard negative (as city-lights-siren was).
- Licences are as Commons states them. We have not traced any file to its first publication. Several of the songs were uploaded to Commons by someone other than the artist ("Edm Mania" for two). Rights beyond what Commons states are NOT VERIFIED by us.
- Decoding (`fetch_fresh.py decode`): ffmpeg 9.0.2 decodes the first audio stream to float at its own rate, the channels are averaged, scipy `resample_poly` makes 16 kHz, then 16-bit PCM.
- Siren regions (`ml/fresh/regions.csv`): where a siren is on, labelled by eye on 2026-12-11 from 0 to 3 kHz spectrograms of the decoded audio, before anything was scored on this set. Segments of 3.0 s are cut from the start of each region in steps of 3.0 s, at most 8 per recording: 80 segments.
- Pins: `ml/fresh/fresh-heldout.sha256` (every raw file and every decoded file, 76 lines). `fetch_fresh.py check` exits 1 if any differs; `ml/sim_eval.py run fresh --final` refuses to score unless it passes.

Order of work, stated plainly: the source list was written and the downloads began before the first development run on the dev set; the pins, the regions and this text were committed after some development runs had started on the dev set. No item of this set was run through the detector or the classifier, or listened to, before the evaluation in `docs/PREREG-ML-FRESH.md`; the only look was the spectrograms used for the regions.

Development used only: sireNNet train and val originals, and the train and val takes of windows-down and alarm-drop (`ml/sim_eval.py build dev`). Never the held-out clips above, never this set.

## 5. Pass-by recordings for the siren trend (added 2026-12-12, lane PO-TREND)

Real recordings of an emergency vehicle passing a microphone that stays still, from Freesound, used only to test the siren trend (`ml/trend/README.md`). Never used to train anything. Audio is not committed; `ml/trend/fetch.py` downloads each HQ preview and checks its pinned SHA-256. Licences are as each sound's Freesound page states them on 2026-12-12; rights beyond that are NOT VERIFIED by us. Titles are the recordists' own.

| Freesound id | title | recordist | licence | split |
|---|---|---|---|---|
| [744776](https://freesound.org/people/Halbwachs/sounds/744776/) | ZH092-41 Auto police passage avec sirène proche.L | Halbwachs | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | dev |
| [616590](https://freesound.org/people/TRP/sounds/616590/) | 120616 Siren, close pass, city, street, NYC.wav | TRP | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | dev |
| [616595](https://freesound.org/people/TRP/sounds/616595/) | 120708 Siren, close pass by, Toronto.wav | TRP | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | dev |
| [717558](https://freesound.org/people/TRP/sounds/717558/) | 220330 Siren, close pass ambulence rapid, Sony M1... | TRP | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | dev |
| [262480](https://freesound.org/people/YleArkisto/sounds/262480/) | Poliisiauto, vanha, sireeni, hälytysajoneuvo, ohi... | YleArkisto | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | dev |
| [262481](https://freesound.org/people/YleArkisto/sounds/262481/) | Poliisiauto, vanha, sireeni, hälytysajoneuvo, ohi... | YleArkisto | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | dev |
| [433947](https://freesound.org/people/YleArkisto/sounds/433947/) | Two ambulances passing with sirens on  // Kaksi a... | YleArkisto | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | dev |
| [159742](https://freesound.org/people/conleec/sounds/159742/) | AMB_Siren_Police_Pass_002.wav | conleec | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | dev |
| [159744](https://freesound.org/people/conleec/sounds/159744/) | AMB_Siren_Police_Pass_004.wav | conleec | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | dev |
| [159747](https://freesound.org/people/conleec/sounds/159747/) | AMB_Siren_Police_Pass_003.wav | conleec | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | dev |
| [255094](https://freesound.org/people/theblockofsound235/sounds/255094/) | Ambulance Passing Part 1 | theblockofsound235 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | dev |
| [255095](https://freesound.org/people/theblockofsound235/sounds/255095/) | Ambulance Passing Part 3 | theblockofsound235 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | dev |
| [255096](https://freesound.org/people/theblockofsound235/sounds/255096/) | Ambulance Passing Part 2 | theblockofsound235 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | dev |
| [350949](https://freesound.org/people/theblockofsound235/sounds/350949/) | Ambulance Passing Wail And Yelp.MP3 | theblockofsound235 | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | dev |
| [350950](https://freesound.org/people/theblockofsound235/sounds/350950/) | Fire Truck Passing.MP3 | theblockofsound235 | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | dev |
| [607782](https://freesound.org/people/BennettFilmTeacher/sounds/607782/) | Emergency Ambulance Pass | BennettFilmTeacher | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | held-out |
| [581376](https://freesound.org/people/Breviceps/sounds/581376/) | German ambulance passes by | Breviceps | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | held-out |
| [504522](https://freesound.org/people/JPBILLINGSLEYJR/sounds/504522/) | Ambulance going by.wav | JPBILLINGSLEYJR | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | held-out |
| [638909](https://freesound.org/people/KandiKlover/sounds/638909/) | Ambulance Pass.wav | KandiKlover | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | held-out |
| [71712](https://freesound.org/people/Mr_Lausch/sounds/71712/) | feuerwehr-faehrt-vorbei.wav | Mr_Lausch | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | held-out |
| [835729](https://freesound.org/people/RutgerMuller/sounds/835729/) | Firetrucks With Sirens Passing By (Quasi-Isolated... | RutgerMuller | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | held-out |
| [660843](https://freesound.org/people/Tom_Kaszuba/sounds/660843/) | Fire Truck passing by. | Tom_Kaszuba | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | held-out |
| [502997](https://freesound.org/people/felix.blume/sounds/502997/) | Fire truck siren passing by in Valparaiso (Chile) | felix.blume | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | held-out |
| [200274](https://freesound.org/people/jusufa/sounds/200274/) | Krankenwagen / German Ambulances Passing by... | jusufa | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | held-out |
| [851275](https://freesound.org/people/kindofjo/sounds/851275/) | Ambulance passing by | kindofjo | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | held-out |
| [277508](https://freesound.org/people/kwahmah_02/sounds/277508/) | UK ambulance siren pass by.wav | kwahmah_02 | [CC BY 3.0](http://creativecommons.org/licenses/by/3.0/) | held-out |
| [95054](https://freesound.org/people/plamdi1/sounds/95054/) | ambulance passing.aif | plamdi1 | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | held-out |
| [634988](https://freesound.org/people/tferrino/sounds/634988/) | Distant Ambulance passing, Distant city rumble (ST) | tferrino | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | held-out |
| [829309](https://freesound.org/people/tim.kahn/sounds/829309/) | AMBSubn_some emergency vehicles pass by_Tim Kahn_... | tim.kahn | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | held-out |
| [824558](https://freesound.org/people/TicAshfield/sounds/824558/) | Cardiff - Fire Engine Drive By | TicAshfield | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | held-out |
| [342182](https://freesound.org/people/logancircle2/sounds/342182/) | FIRE ENGINE long approach and drive away.wav | logancircle2 | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | held-out |
| [737956](https://freesound.org/people/qubodup/sounds/737956/) | Very Loud Fire Truck Siren Drive By | qubodup | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | held-out |
| [565592](https://freesound.org/people/PostProdDog/sounds/565592/) | Traffic Ambience and Fire Engine with Siren Passes | PostProdDog | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | held-out |
| [15430](https://freesound.org/people/LG/sounds/15430/) | Ambulance.wav | LG | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | held-out |
| [428392](https://freesound.org/people/SoundsExciting/sounds/428392/) | Italian Ambulance | SoundsExciting | [CC BY 3.0](http://creativecommons.org/licenses/by/3.0/) | held-out |
| [87130](https://freesound.org/people/dobroide/sounds/87130/) | 20091229.ambulance.siren.wav | dobroide | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | held-out |
| [865752](https://freesound.org/people/Filmscore/sounds/865752/) | Ambulance - Siren | Filmscore | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | held-out |
| [581381](https://freesound.org/people/Breviceps/sounds/581381/) | German Police Car | Breviceps | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | held-out |
| [577312](https://freesound.org/people/TRP/sounds/577312/) | Sirens, fire, police, close pass, distant, urban, CALGARY, 2011.wav | TRP | [CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/) | dev |
