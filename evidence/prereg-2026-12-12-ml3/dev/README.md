# Lane PO-ML3: development results (seen data only)

Prototype, not for real-world use.

These are the numbers the candidate rule was chosen on. Every clip here was seen before: the 39
alarms of `ml/alarms-ml2` (train, dev and the 13 that lane PO-ML2 held out, which its counted runs
used), the two counted car alarms (Freesound 733086 and 523685), and the simulated sets in
`ml/data/sim` (`dev`, and `fresh_ml`, built from the 13 fresh sirens of `ml/fresh`). None of this is
a test result. The test is on new clips, under `docs/PREREG.md`, section "Amendment 2026-12-12:
lane PO-ML3".

How it was run, on the Mac, with `tools/po_sim` (the host model of the listener's decision path on
the C++ core in `src/core`; no QNX):

- `ml/alarms-ml3/dev/mk_alarm_ab.py` makes four situations per alarm: `C` the alarm alone with no
  stereo; `a` the alarm with the song `late-drive_take1` as the stereo's reference but not in the
  microphone; `b` the alarm plus that song 80 samples late (the MIXED path), same reference; `bOff`
  the `b` microphone with no reference (the stereo gate off).
- `ml/alarms-ml3/dev/ev.py` runs po_sim on every item, with the AI check on (`ai`) and off (`dsp`).
- `ml/alarms-ml3/dev/cmp.py` compares two builds. A false alarm is any raise on an alarm or on a
  song alone; a hit is a first raise 0 to 8 blocks after the onset; early is a first raise more
  than 8 blocks before it.
- `ml/alarms-ml3/dev/variant.sh` builds one variant of the steady-tone constants and scores it.

Files:

- `b3_vs_candidate.txt`: build 3 (`199d12a`) against the candidate, both built from `git archive`
  of their commits (the candidate at `b6d3b3f`, whose code is `53af802`'s). Alarm false alarms
  246 to 236; siren hits 2321 to 2321 (none lost, none gained, no first raise moved); early raises
  11 to 11; raises on songs alone 4 to 4. The changed items are listed at the end: the two steady
  beepers 878172 and 882933 in situations `C` and `a` (and 878172 in `b`), with the AI check on
  and off.
- `sweep.txt`: every constant varied around the chosen values. The band fraction is the one that
  matters for recall: at 0.65 two siren hits are lost, at 0.55 24, at 0 96 (pure sirens over
  background noise). The candidate keeps 0.85. Below 0.85 a few more alarm raises go (234 at 0.70
  and 0.75, all in `bOff`); the margin was kept instead.

What the rule does not fix, on this data: car alarms (they imitate sirens), a steady beeper with
the song still in the microphone (`882933_b`: the band then holds 79 to 85% of the energy, not
85%), the alarm clock 434055 (it has a second harmonic, and its first beep already raises), and
the alarms 209523, 369880 and 207750.
