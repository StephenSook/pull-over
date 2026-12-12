# How the new sirens' regions were labelled (lane PO-ML3)

Prototype, not for real-world use.

These are the pictures the siren regions in `ml/alarms-ml3/siren_regions.csv` were read from, by
eye, before any detector ran on the new clips. `ml/alarms-ml3/spectrograms.py` drew them from the
16 kHz WAVs (no detector code): 0 to 3 kHz from bottom to top, one row per 15 s, 3 pixel columns
per 64 ms block, a tick at the top every second and a longer one every 5 s. Brightness is the
log magnitude, scaled to each clip's own top 60 dB.

- `siren-<id>.png`: each of the 14 sirens.
- `siren-643047-range35dB.png` and `siren-135160-range25dB.png`: the two clips with no siren to
  see, drawn again with a smaller range (35 and 25 dB) so faint lines show. Still none, so neither
  has a region and neither is in the test.

Each siren's test segment is the first 3.0 s of its first labelled region of at least 3.0 s.
