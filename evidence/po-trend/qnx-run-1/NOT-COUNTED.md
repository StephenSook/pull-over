# qnx-run-1: not counted

Prototype, not for real-world use.

This is the first QNX run of the siren trend (guest po-b, commit `9c5fb52`, started 2026-12-12 15:11 EST). It is published as it ended. It does not count, whatever it shows: `docs/PREREG-AMENDMENT-2026-12-12-trend-2.md` says so, and that file was committed while this run was still going, before its result was read.

Why it cannot count: its checker was the first version, which a review found could not prove a run valid. In this run that shows in three places:

- It marked `pass-607782.wav` and `car-alarm-b.wav` invalid in every pass because `pullctl` returned verdict code 3. Code 3 is what `pullctl` returns when a clip's last block is `NO_SOUND`; the third amendment treats that as a finished replay.
- It counted 902 bridge heartbeat lines as frames with no state, so its frame check failed.
- The safety comparison therefore covered 19 of 21 clips, not all of them.

What its summary shows (`summary.txt`, counts only): with `pass-607782.wav` dropped, the one remaining held-out pass-by (`pass-71712.wav`) had no SIREN block in its scored windows, so `closer` and `passing` were INCONCLUSIVE. `steady` was FAIL. The planted mutant made 7 clips differ from the off pass. No on-pass clip differed from the off pass.

The counted run is the first valid run under the third amendment, in a new folder.
