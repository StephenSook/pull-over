# The third io-snd set's quiet-room false alarms: what the committed logs show

Prototype, not for real-world use.

Question (lane PO-ML3, secondary): what raised the 8 false alarms in the third set's quiet runs
through io-snd (`evidence/io-snd-live/`, `set3-quiet-1` 3, `set3-quiet-2` 5, `set3-quiet-3` 0)?

Method: `python3 -I ml/alarms-ml3/snd_quiet.py` reads only committed files, each third-set run's
log and its state stream. No detector ran and no recording was read; the room recordings of
those runs are private and are not on this Mac. Output: `summary.txt`.

What the logs show:

- Every third-set run is on commit `16d1bbf`, and in every LIVE state object of every run the
  stereo's reference is OK. In the quiet and siren runs the stereo was writing its song into the
  reference ring while no song played in the room (each of those 8 logs says "stereo: none in
  the cabin"); in the 3 music runs the song played in the room.
- In `set3-quiet-1` the raises were at state objects 8, 20 and 23 after the input went LIVE; in
  `set3-quiet-2` at 3, 7, 10, 14 and 18. Both runs then stayed LISTENING to the end of the 40 s.
  In the second set the quiet raises were spread over the whole window, so "early in the window"
  is not a pattern across sets.
- Most SIREN objects name no siren pattern (`none`); one per run names `wail`.
- The AI check's hint counter rose in every run: by 24 in `quiet-1`, 46 in `quiet-2`, and 52 in
  `quiet-3`, which raised nothing. The music runs, with the song in the room, rose by 34 to 101
  and raised nothing. So hints alone do not explain the raises.

What the code shows: on `16d1bbf` a block counted as a cabin block whenever the residual held a
siren-like block and the stereo's reference was OK and judged, whether or not any song was being
removed (`git show 16d1bbf:src/core/state.cpp`, the `cabin_block` line). Cabin blocks feed the 6
of 8 window and the AI hint's 3 in a row. The quiet runs are exactly that case: a song in the
reference ring and none in the microphone. Lane PO-ML2's commit `d204170` ("the raise window and
AI hint count only while the gate is removing a song") is in build 3 and in this lane's
candidate, not in `16d1bbf`. On build 3 those blocks no longer count, so in a quiet room only 6
siren blocks in a row can raise.

Conclusion, stated with its limit: the cause is NOT proven. The logs carry states, not per-block
features or which rule raised, and the room sound is not shown. The most likely path is room
sound giving short siren-like stretches that the 16d1bbf rule turned into raises through the
window or the hint, which build 3 no longer allows; a sound that holds 6 siren-like blocks in a
row would still raise on build 3 and on the candidate. Proving it needs either the private room
recordings replayed through `tools/po_sim` on both builds, or new quiet runs on build 3. Neither
was done here. Nothing in this lane's change was made for these runs.
