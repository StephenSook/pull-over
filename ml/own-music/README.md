# Our four generated songs

Prototype, not for real-world use.

The stereo's songs and the song parts of the training and test mixes are four songs generated for this project on 2026-12-10 with Suno V6 through the kie.ai API, from styles and lyrics we wrote (`../DATA-CARD.md`, section 3).

What is here:

- `audio/<song>/take1.mp3` and `take2.mp3`: the eight takes every result in this repo used (about 14 MB).
- `<song>.json`: the exact generation request (model, style, title, lyrics, settings), the model and length of each take the service returned, and the SHA-256 of each take's MP3 and of the 16 kHz mono WAV made from it. No account data.
- `own-music.sha256`: the same 16 pins in `sha256sum` form (paths as under `ml/`).

To use them, run `python3 -I ml/install_songs.py` from the repo root. It copies the eight takes into the gitignored `ml/data/raw/own-music/` and checks each one against `own-music.sha256` (exit 1 on any missing or changed take). For the stereo disk alone, run `ml/.venv/bin/python -I ml/prepare_data.py --songs-only` after [setup](../README.md#setup-once). For training and mixes, run the full preparation steps in that guide.

## Rights

The styles and lyrics are ours. The audio came from an AI music generator. The terms of the service it came through do not say who owns generated audio or whether it may be shared, and AI-generated audio may not be protected by copyright at all. So the Apache-2.0 licence of this repo does not cover these eight files, and we grant no licence for them. They are here so that anyone can rebuild and check this project's stereo, mixes and test results. Credit: generated with Suno.

Sending the same request again returns new takes, not these files: the generator is not deterministic. So the pins identify the files every result in this repo used; a new generation needs new runs.
