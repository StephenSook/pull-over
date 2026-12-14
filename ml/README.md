# ml/: siren classifier (host only)

A small CNN that helps the hand-built DSP siren detector. It can only make the DSP raise a warning sooner; it never raises one alone. This folder holds the data pipeline, training, int8 quantisation, the integer reference and the export for the C++ on QNX.

Read first: `DATA-CARD.md` (sources, licences, splits, evaluation protocol) and `frontend.md` (front end).

## Setup (once)
```
/opt/homebrew/bin/python3.13 -m venv ml/.venv
ml/.venv/bin/pip install torch numpy scipy soundfile pytest
```
Tested with Python 3.13.16, torch 2.15.0 (MPS), numpy 2.5.5, scipy 1.18.1, soundfile 0.14.0.

For the stereo disk alone, install just `numpy scipy soundfile` in the virtual environment.
Run `python3 -I ml/install_songs.py`, then `ml/.venv/bin/python -I ml/prepare_data.py --songs-only`.
This writes the eight WAVs to `ml/data/clean/own-music/` without downloading sireNNet or changing any splits or pins.

## Steps (run from the repo root; one command each)
| step | command | output |
|---|---|---|
| 1. download | `python3 -I ml/fetch_data.py sirennet` | `ml/data/raw/sirennet/sireNNet.zip` (sha256 checked) |
| 1b. our songs | `python3 -I ml/install_songs.py` (copies the 8 takes in `ml/own-music/audio/` into `ml/data/raw/own-music/`; rights note in `ml/own-music/README.md`) | each take checked against `ml/own-music/own-music.sha256`; held-out songs also against `ml/heldout-music.sha256` |
| 2. decode, resample, split | `ml/.venv/bin/python -I ml/prepare_data.py` | `ml/data/clean/`, `ml/data/splits.csv`, `ml/heldout.sha256` (must match the committed one) |
| 3. mixes | `ml/.venv/bin/python -I ml/mix.py` | `ml/data/mixes/` and `manifest.csv` |
| 4. train | `ml/.venv/bin/python -I ml/train.py --epochs 60 --out ml/runs/B_auc_m15 --select auc --min-ratio-db -15` | `best.pt`, `config.json`, `log.json` in the run folder |
| 5. quantise | `ml/.venv/bin/python -I ml/quantize.py --run ml/runs/B_auc_m15` | `qparams.npz`, `qparams.json` (includes the val-chosen threshold T) |
| 6. export | `ml/.venv/bin/python -I ml/export.py --run ml/runs/B_auc_m15` | `ml/export/pullover_model.h`, `pullover_frontend.h`, `mel_fb.f32`, `kat.bin`, `KAT.md` |
| 7. evaluate | `ml/.venv/bin/python -I ml/eval.py --run ml/runs/B_auc_m15` | `heldout_eval.md`, `heldout_eval.json` in the run folder |

The shipped model is run 2, candidate B. Run 1 (`--select acc`, default ratio floor -21 dB, out `ml/runs/main`) and candidate A (`--select auc`, out `ml/runs/A_auc`) are kept for the record; see the amendment in `DATA-CARD.md`.
| tests | `ml/.venv/bin/python -I -m pytest -q ml/tests` | |

After step 2, `git diff --exit-code ml/heldout.sha256 ml/heldout-music.sha256` must be clean: the held-out sets are pinned and `eval.py` refuses to run if any pin differs.

`python3 -I` everywhere: no script ever imports from the data folders, and nothing downloaded is executed.

## What is and is not in git
In git: scripts, `DATA-CARD.md`, `heldout.sha256`, `heldout-music.sha256`, `frontend.md`, `export/`.
Not in git (gitignored): `ml/data/`, `ml/runs/`, `ml/.venv/`.

## Labels on results
- Numbers from rows built only from real clips (sireNNet) are measured, offline, in Python, on these clips.
- Song rows use our own generated songs (4 songs, Suno V6, `DATA-CARD.md` section 3), split by song. They show behaviour on these songs, not on music in general.
- Rows with `synth_music` use SYNTHETIC placeholder music (`synth_music.py`). They are labelled SYNTHETIC and are not evidence about real music.
