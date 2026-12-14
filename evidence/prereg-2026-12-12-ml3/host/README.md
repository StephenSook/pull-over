# Host scoring of lane PO-ML3's new clips

Prototype, not for real-world use.

Step 1 of the protocol in `docs/PREREG.md`, section "Amendment 2026-12-12: lane PO-ML3". po_sim
(`tools/po_sim.cpp`) is the host model of the listener's decision path on the same C++ core. It
was built with the host compiler from `git archive` of build 3 (`199d12a`) and of the candidate
(`1336aeb`). Recorded audio only, no QNX. Counts only.

Run: `python3 -I ml/alarms-ml3/host_eval.py` (exit 1: the host part failed).

## Files

- `summary.txt`: totals per build, set and condition, the SHA-256 of every clip and both po_sim
  binaries, and the host part of the merge rule.
- `runs.csv`: one row per case and build (288 cases per build), with the block of every raise.
- `build.log`: the two host builds.
- `trace-806272-a-normal.txt` and `trace-406916-refgate0-song.txt`: per-block traces, made with
  `ml/alarms-ml3/trace_case.py` (it reads; it scores nothing).

## Result: the candidate changes nothing that counts

| What | Build 3 | Candidate |
|---|---|---|
| False alarms on the 23 new alarms (138 cases) | 103 | 103 |
| Hits within 8 blocks on the 12 new sirens (144 cases) | 60 | 60 |
| Raises on the songs alone, stereo gate on (6 cases) | 0 | 0 |

The merge rule's host part fails: the candidate's false alarms are not fewer. So build 3 stays
the shipped build. The guest step was not run (see `docs/lanes/po-ml3.md`).

Every case gives the same count on both builds. The only difference is in 5 cases, all `b` cases
with the reference off (REFGATE=0): b406916, b405074, b530094, b171043 and b451848. In each, one
raise comes 9 blocks later on the candidate (block 265, not 256). That raise comes from the song,
not the alarm. The song part alone raises at blocks 61, 256 and 466 on build 3, and at 61, 265
and 466 on the candidate (`trace-406916-refgate0-song.txt`). With the reference off, nothing
removes the song, so the song's own siren-like sound raises on both builds. This is the risk the
amendment stated: a steady tone is held until it steps.

## Why the rule did not help

21 of the 23 new alarms raise in at least one case, on both builds. Most raises have the song in
the microphone (`b` cases) or the reference off. The rule needs one clean line that holds at least
85% of the block's energy, so it cannot apply while the song is in the microphone.

With no song in the microphone and the gate on (`a` cases, normal), 7 alarms raise: a fire alarm
recording (623746), a street recording with a car alarm (413919), "Alarm.mp3" (666272),
construction trucks (449080), a reversing truck in an alley (567294), an old fire alarm (554776)
and a pure 884 Hz alarm clock (806272).

The alarm clock is the clean steady beeper the rule was made for, and it still raises at block 59
on both builds (`trace-806272-a-normal.txt`). Two things in the trace:

1. In the gap between two beeps (blocks 52 and 53) the microphone is silent (raw level -120
   dBFS). The stereo's echo filter still leaves a residual near 830 Hz at about -37 dBFS, and the
   residual block counts as a candidate. The filter puts a tone in, it does not take one out.
2. Blocks 52, 53 and 59 (the beep's edge, read at 940 Hz) are 49 to 57 Hz off the beep's 885 Hz
   line. The rule allows 31.25 Hz, so the newest 8 blocks are never a steady tone.

## The new sirens on build 3

These are build 3's numbers too, since both builds score the same. Hits within 8 blocks of the
onset, normal condition, out of 6 cases per siren (2 levels; alone, under song m01, under song
n01): 882918, 746302 and 569843 6 of 6; 527697 and 442986 4 of 6; 171221 and 438700 2 of 6;
819369, 706295, 802079, 366440 and 479900 0 of 6. 819369 (a mechanical siren winding up) and
706295 raise later than 8 blocks. 479900 (a European two-tone) raises only under a song, 9 or 10
blocks after the onset. 802079 (a distant wail) and 366440 (a comic siren) raise in no case
within the 3.0 s segment.

## Note added 2026-12-14

The protocol called for 40 seconds (625 blocks) per song alone. We cut the first
two seconds and scored 593 full blocks in each of the 12 watch rows across both
builds. The zero raises cover only those blocks. We corrected the host script
for future runs. We did not repeat the test or change the rows.

The description "Recorded audio only" needs a qualification. Our
[trend notes](../../../ml/trend/README.md) list Freesound 882918 as synthesised
or processed to imitate a Doppler shift. On each build it supplied 12 hits in
12 cases. Without it we count 48 hits in 132 cases, compared with 60 in 144
in the full set. The candidate failed the merge rule and did not ship.
