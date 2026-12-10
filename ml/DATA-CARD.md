# Data card: Pull Over siren classifier

Written 2026-12-10, before any training. Audio files are not in this repo (`ml/data/` is gitignored); this card, `ml/heldout.sha256` and the scripts let anyone rebuild them.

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

### 3. Music (OPEN)
- No real music is used yet. We do not download copyrighted songs. The coordinator will supply our own licensed tracks.
- Placeholder until then: 300 clips of 3.0 s made by `ml/synth_music.py` (chords with harmonics, a bass line, drum-like noise bursts; no pitch glides except a short low kick sweep). They are **SYNTHETIC**. Every row that contains them is marked `synthetic=1`. No number measured on them is evidence about real music.
- When real tracks arrive: pin their held-out files here in a new dated section before training on them.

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

Held-out items: siren alone 87; siren + traffic 87 x 5 = 435; siren + synthetic music 435 (SYNTHETIC); traffic alone 63; traffic + synthetic music 63 x 5 = 315 (SYNTHETIC); synthetic music alone 45 (SYNTHETIC). Val has the same kinds built from val clips.

Training mixes are made on the fly from train clips only (random ratio, random gain, random offsets) and are not stored.

## Evaluation protocol (fixed before training)
- Model under test: the int8 model as exported, run by `ml/int8_ref.py`. The float model is reported beside it.
- Each item is 3.0 s. Front end per `ml/frontend.md`; 32-frame windows every 16 frames gives 4 windows per item.
- A window is positive when the int8 siren logit is greater than the not-siren logit.
- An item is called siren when **any** of its 4 windows is positive.
- Hit: a siren item called siren. Miss: a siren item not called siren. False alarm: a not-siren item called siren.
- Counts are reported per kind and per ratio, with Wilson 95% intervals (`ml/stats.py`).
- Rows built only from real clips (siren alone, siren + traffic, traffic alone) are the measured result. Rows with synthetic music are labelled SYNTHETIC and are not evidence about real music.
- Val is used for model selection only. Held-out is scored once the model is frozen; every held-out run is reported, failures included.
- Window-level counts are reported as a secondary table.

## Known limits
- Only one real source. The only real negative class is street traffic from the same dataset. There is no real music, speech, horn-only or in-cabin audio yet.
- sireNNet clips were scraped from the internet and augmented by its authors; the original recordings, places and microphones are unknown.
- Recording leakage is reduced by runs and guard bands, not ruled out: two clips from one recording can still land in different splits if their fingerprints differ.
- Wilson intervals treat items as independent. Clips from one recording are not independent, and the same background clip is reused across ratios, so the true uncertainty is wider than the intervals shown.
- Results are about these clips, offline, in Python. They say nothing about a car, a microphone or QNX timing.
