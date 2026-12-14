# New test clips (lane PO-ML3)

Prototype, not for real-world use.

Clips that no detector had run on before lane PO-ML3's counted runs: non-siren alarms
(negatives: any SIREN raised on one is a false alarm) and emergency-vehicle sirens (for recall).
All from Freesound, licence CC0 1.0 alone. Audio is never committed; it lives in
`ml/data/raw/alarm-ml3/` (gitignored) and `fetch.py` rebuilds it. They are a test set only: no
part of them is used to choose anything. The protocol is `docs/PREREG.md`, section "Amendment
2026-12-12: lane PO-ML3".

Our [trend notes](../trend/README.md) list Freesound 882918 as synthesised or
processed to imitate a Doppler shift. We included it here. The
[host results](../../evidence/prereg-2026-12-12-ml3/host/README.md) also give
the count without it.

## Earlier clips needed for replay

Use the [ML setup](../README.md) and FFmpeg. Work in a separate checkout
because the fetch step writes `ml/fresh/commons.json`. From its root, run

```sh
python3 -I ml/install_songs.py
ml/.venv/bin/python -I ml/prepare_data.py --songs-only
ml/.venv/bin/python -I ml/fetch_fresh.py fetch
ml/.venv/bin/python -I ml/fetch_fresh.py decode
ml/.venv/bin/python -I ml/fetch_fresh.py check
ml/.venv/bin/python -I ml/sim_eval.py export-guest .private/prereg-ml
```

Check the WAVs against `tests/target/prereg_ml_clips.sha256`. The host needs
the three songs in that list and the decoded `late-drive_take1.wav`.

The guest also needs the earlier sirens and the clips in
`tests/target/prereg2_clips.sha256`. For the latter, run ML steps 1 through 3.
Put the two HQ MP3 previews from the
[earlier protocol](../../docs/PREREG-AMENDMENT-2026-12-11.md) in
`ml/data/raw/car-alarm/` under the names and hashes given there. Run
`python3 -I tests/target/prereg2.py make` and compare the hashes.

`tests/target/prereg_ml3.py` expects `prereg-ml` and `prereg2` under
`~/dev/pull-over/.private/` even when this checkout is elsewhere.
Its `make` step also supplies the host. Keep the pinned files unchanged.
These steps rebuild inputs only. The counted run requires the code from
the original amendment.

## How they were chosen (before any detector ran on them)

1. `search.py`: 47 Freesound searches with the licence filter "Creative Commons 0", pages 1 and 2
   each, titles and ids only (`candidates.csv`). 7 car alarm queries, 30 for other alarms
   (reversing and backup beepers, forklifts, smoke, CO and fire alarms, alarm clocks, house,
   burglar, shop and door alarms, timers, klaxons, buzzers, crossing bells) and 10 siren queries.
2. `select.py`: a fixed title rule, written before the results were read. In result order: skip an
   id used before (every `ml/alarms-ml2` clip, the counted car alarms 733086 and 523685); keep a
   title that has a word of its group and none of the excluded words; at most 2 per query; at most
   10 car alarms, 20 other alarms and 14 sirens (`selection.txt`). The rule picked 5 car alarms,
   20 other alarms and 14 sirens. Some picks are street recordings whose long titles mention a car
   alarm; the rule keeps them, and they are negatives like any other.
3. `fetch.py`: each sound's page read; kept only if its licence is CC0 1.0 alone, an HQ preview
   exists and, for an alarm, no tag names a siren, police, ambulance, emergency vehicle or fire
   engine. The preview decoded to 16 kHz mono PCM16: the first 30 s of an alarm, the first 60 s of
   a siren. `make_manifest.py` writes `manifest.csv` (id, kind, title, author, licence, page,
   SHA-256 of the preview and of the WAV, length) and `excluded.csv`.
4. `spectrograms.py` draws 0 to 3 kHz spectrograms of the sirens (no detector code). The regions
   where a siren is sounding were labelled by eye from them into `siren_regions.csv`. A siren's
   test segment is the first 3.0 s of its first region at least 3.0 s long.

## What was kept

37 of the 39 picks (`manifest.csv`): 5 car alarms, 18 other alarms and 14 sirens. Two other
alarms were dropped by `fetch.py` because a tag names a siren (`excluded.csv`). 12 of the 14
sirens have a labelled region of at least 3.0 s and are in the test. In 643047 (a night street
ambience with church bells) and 135160 (motorway traffic) no siren could be seen in the first
60 s, so they have no region and are not in the test; both were decided from the spectrograms,
before any detector ran. The clips made from these (32 blocks of silence first, the sirens at
-15 and -21 dBFS RMS) are pinned in `tests/target/prereg_ml3_alarms.sha256` (23 alarms and the
song) and `tests/target/prereg_ml3_sirens.sha256` (24 siren clips and lane PO-ML's three songs).

Credit: each clip's author is in `manifest.csv`. CC0 asks for no credit; we give it anyway.

## Other files

- `host_eval.py`: the host scoring of these clips on both builds (po_sim), part of the protocol.
- `trace_case.py`: prints po_sim's per-block trace around each raise of one host alarm case. It
  reads; it scores nothing.
- `dev/`: the development scripts, run on seen data only (`evidence/prereg-2026-12-12-ml3/dev/`).
- `snd_quiet.py`: a summary of lane PO-SND's committed third-set logs
  (`evidence/prereg-2026-12-12-ml3/snd-quiet/`).
