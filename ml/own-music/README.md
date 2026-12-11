# Our four generated songs: the requests, not the audio

Prototype, not for real-world use.

The stereo's songs and the song parts of the training and test mixes are four songs generated for this project on 2026-12-10 with Suno V6 through the kie.ai API, from styles and lyrics we wrote (`../DATA-CARD.md`, section 3).

**The audio is not in this repo.** The terms of the service it came through do not say whether generated audio may be redistributed, so it waits until Stephen has confirmed the rights.

What is here instead:

- `<song>.json`: the exact generation request (model, style, title, lyrics, settings), the model and length of each of the two takes the service returned, and the SHA-256 of each take's MP3 and of the 16 kHz mono WAV made from it. No account data.
- `own-music.sha256`: the same 16 pins in `sha256sum` form (paths as under `ml/`).

Sending the same request again returns new takes, not these files: the generator is not deterministic. So the pins identify the files every result in this repo used; a new generation needs new runs.
