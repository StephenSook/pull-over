# PREREG amendment, 2026-12-11 (second): the detection lane's build

Prototype, not for real-world use.

This amends `docs/PREREG.md` and `docs/PREREG-AMENDMENT-2026-12-11.md` for counted runs on the build that includes the detection lane's change (lane PO-ML, PR #43, merged into main at 7353f43 and into this branch at 4077a20). It is committed before any of those runs. Every earlier text and result stays as it is; the results of the first amendment's runs on the earlier build are kept and published beside these.

## The build

The commit this file is committed in, or a later commit on this branch whose `src/` matches it. Only `listener` (the stereo gate, the warning rule, a log line when the stereo's delay is found) and `classifier` (a window every 8 frames) behave differently from the earlier build (`docs/lanes/po-ml.md`). Before any counted run: the model's known-answer test on the guest (`po_kat`) must give 32 of 32 exact, logged in `evidence/prereg-2026-12-11-ml/`.

## What runs, in this order

1. **The first amendment's software set again**, unchanged: `tests/target/prereg2.py run --out evidence/prereg-2026-12-11-ml/software`. Same 4 conditions, 5 runs each, same pinned clips (`tests/target/prereg2_clips.sha256`), same cases and scoring.
2. **The MIXED-path set on the detection lane's fresh held-out clips** (new): `tests/target/prereg_ml.py run --out evidence/prereg-2026-12-11-ml/mixed`, one pass per condition (`normal`, `AI-off`, `REFGATE=0`, `AI-off+REFGATE=0`), paired.
3. **The live condition again**, unchanged in its cases and checks: `tests/target/live_counted.py --out evidence/prereg-2026-12-11-ml/live`, with the stack started under our SLM instance from the pushed build (`/tmp/po/bin`, the same `config/slm/pullover.xml`), not from the boot image, which still holds the earlier build. Each log names the listener and classifier binaries and their SHA-256.

## The MIXED-path set

Clips: made by `ml/.venv/bin/python -I ml/sim_eval.py export-guest <dir>` from the detection lane's fresh held-out set (`ml/fresh/`, `docs/PREREG-ML-FRESH.md`), pinned in `tests/target/prereg_ml_clips.sha256` (29 files):
- 13 siren segments, one per recording (`s01` to `s13`), each the first 3.0 s of its segment after 32 blocks of silence, at -15 dBFS RMS (0 dB against the songs) and at -21 dBFS RMS (-6 dB): 26 clips.
- 3 songs, 40 s from the middle, at -15 dBFS RMS: `m01` (vocal rock), `m16` (trap) and `n01` (a piece made of siren-like sounds, a hard negative).

These clips come from the fresh set, which the detection lane's host run (`evidence/ml/fresh-2026-12-11/`, `docs/lanes/po-ml.md`) has already scored once, on the host, with a host model of the listener. They are held out from tuning, but they are not unseen.

Per condition, in this order (`tests/target/prereg_ml_run.sh`): for the song `m01`, then `n01`, for each of the 26 siren clips in name order, the stereo restarts on the song and the clip is replayed with the song mixed in (`--mix`); then each song alone (`m01`, `m16`, `n01`) is mixed in and watched for 40 s. `po_floodgen` runs at the same fixed load for the whole pass.

Scoring is the first amendment's: a raise is a listener transition into SIREN not from CLEARING; hit at offset 0 to 8 blocks from the onset (the clip's first block plus 32), near at -8 to -1, early before -8; raises while a song plays alone are false alarms. The listener's own lines are read after every case (its log buffer is smaller than a pass); a gap in them (`TR_GAP`), wrong listener settings, or a load that ended early makes every case of that pass invalid. A clip whose song was not mixed in, or whose replay did not finish, is invalid. Invalid cases are published with the reason, never counted as hits, misses or false alarms.

What passes, stated now: a hit for every siren clip under both songs, and no raise while a song plays alone. We expect misses at -21 dBFS and some raises on `n01`; they are published as they come.

## The live condition on this build

As in the first amendment. The detection lane's note says the stereo's delay over the air is found after about 8 s of song, and that before that the song can still raise a warning. Each music run plays the song for more than 20 s before the first siren, but false alarms are counted over the whole 20 s listening window, as before, so the two builds are compared on the same rule.

## What would change the claims

- Software set: if `r1` (the song still in the microphone after the reference is lost) now hits where the earlier build missed, the fault-survival line with music uses this build's count, and says which build.
- MIXED-path set: the hit counts under `m01` and `n01` at both levels, AI on and off, are the numbers for "a siren under music" on this build; a null difference between AI on and off is published as a null.
- Live music runs: fewer false alarms than the earlier build's 24 in 5 runs would be the first evidence that the delay finder works over the air on the guest; the same or more is published as it is.
