# Live room runs through io-snd

Prototype, not for real-world use. Protocol: `docs/PREREG-AMENDMENT-2026-12-11-snd.md`, changed
before the counted runs by `docs/PREREG-AMENDMENT-2026-12-11-snd-2.md` and, after `music-1`, by
`docs/PREREG-AMENDMENT-2026-12-11-snd-3.md`. The second set was run again on fixed code under
`docs/PREREG-AMENDMENT-2026-12-11-snd-4.md`, committed after the first set and before the second.
The third set was run on the round 4 fixes under `docs/PREREG-AMENDMENT-2026-12-12-snd-5.md`,
committed after the second set and before the third. Harness: `tests/target/live_snd.py`. Counts and
states of our own software only. The three sets are reported side by side and never pooled.

## Limits (from the final review, Codex round 4)

- Bench prototype in QEMU on a Mac. Never fitted to a vehicle.
- The recorded replay after the Mac side was killed kept a 480-frame period with no overrun.
  It is not bit-exact: 115 of 228,084 compared samples differ by 1
  (`evidence/io-snd/loss-replay-capture-r4b.log`). The detector found that loop at every read
  size tried.
- The replay check needs exact repeated 32-sample windows. A loop that skips samples without a
  reported overrun, or that changes in most windows, can get past it (host cases 11, 12, 19).
- A reported overrun drops held samples, but samples already queued stay. One block can span the
  gap and carry some replay before the loop is found.
- A working input can read as NO SOUND: exact silence, a constant or clipped signal, or audio that
  repeats sample for sample.
- The 256 ms age check looks at the oldest queued sample. Two reads close together can let a block
  carry a few samples older than 256 ms.
- The table of repeated windows keeps at most 6,144 keys.

## First set (history)

Its program sources are the same as at `fc2a4f1`, the commit the second review read and the red
images of round 2 were built from (`git diff f539d03 fc2a4f1 -- src gate config` is empty).

All on guest `po-snd`, boot image sha256 `0e3372192ac3...` (in each log), code at `f539d03`
(siren, quiet, `music-1`) and `a9f6633` (the rest; only the music liveness check changed), clean
tree. Every run used the operator override `--allow-audio-pid 694` with the reason "Chrome tab
muted by the operator, Stephen, 2026-12-11": Google Chrome (pid 694) held a macOS "Playing audio"
assertion and Stephen said the tab was muted. Each log records the override. The sampled assertion
checks (at the start and every 2 s) reported no other app playing audio in any run; they are
samples, so they say what was seen at those moments.

| Run | Valid? | False alarms | Siren hit | Input loss (NO_SOUND, back LIVE, held 10 s, SLM ACTIVE) | Blocks late / dropped |
|---|---|---|---|---|---|
| `siren-1` | yes | 6 | yes | pass | 0 / 0 |
| `siren-2` | yes | 2 | yes | pass | 0 / 0 |
| `siren-3` | yes | 5 | yes | pass | 0 / 0 |
| `siren-4` | yes | 3 | no (see below) | pass | 0 / 0 |
| `siren-5` | yes | 1 | yes | pass | 0 / 0 |
| `quiet-1` | yes | 9 | | pass | 0 / 0 |
| `quiet-2` | yes | 14 | | pass | 0 / 0 |
| `quiet-3` | yes | 6 | | pass | 0 / 0 |
| `music-1` | no: the check that this run's tunes still ran could not pass (the guest user may not read another process with `pidin`); third amendment | (6, not totalled) | | | |
| `music-2` | yes | 0 | | pass | 0 / 0 |
| `music-3` | no: the Mac audio lock was held by another lane, so nothing ran (no speaker, no source change) | | | | |
| `music-r1` | yes | 7 | | pass | 0 / 0 |
| `music-r2` | yes | 3 | | pass | 0 / 0 |

Totals over valid runs:

- **Siren** (5 runs): hits 4 of 5; false alarms in the 20 s windows with no siren 17; runs that
  pass (a hit and no false alarm) 0 of 5.
- **Quiet** (3 runs): false alarms 29; runs that pass 0 of 3.
- **Music** (3 runs): false alarms 10 (0, 7, 3). No pass was expected.
- **Input loss**: 11 of 11 valid runs showed NO_SOUND once io-snd was killed, came back LIVE after
  SLM restarted it, stayed LIVE for 10 s, and SLM listed po-io-snd ACTIVE.

`siren-4`: the last object of its quiet window raised SIREN (seq 1876, counted as a false alarm), and
the state stayed SIREN through all three plays (22 SIREN objects). The hit rule counts a new raise
during the plays, so this run has no hit.

So through io-snd, in this room, a siren played from the speaker coincided with a SIREN raise in 4 of
5 runs (`siren-4` was already SIREN when the plays began), and room sound
with no siren played raised SIREN in every quiet run and in every siren run's quiet window. The line
"no siren raises nothing" does not hold here. During the quiet runs QNX played nothing through the
card (the private copy of the card's output is empty); the room recordings held sound from outside
the system. What that sound was is not shown: the recordings stay private.

## Second set (code at `cbb37a5`)

Run after a second review found faults on the first set's live path (the repeat check judged each
read alone, queued samples could still become blocks, the checked device was opened twice). All on
guest `po-snd`, boot image sha256 `665a2ad6dcda...` (in each log; build record
`evidence/io-snd/round2-build.md`), harness commit `9669ae5`, clean tree. Every run used
`--allow-audio-pid 694 --allow-audio-app "Google Chrome"` with the same reason; at each start `ps`
showed pid 694 running Google Chrome. Chrome was playing audio at the start of 10 of the 11 runs;
at the start of `set2-music-3` it was not (its log says so). The sampled assertion checks (at the
start and every 2 s) reported no other app playing audio in any run. The same pass rules as the
first set. (Correction, round 4: this paragraph first said Chrome was playing audio at every start.)

| Run | Valid? | False alarms | Siren hit | Input loss (NO_SOUND, back LIVE, held 10 s, SLM ACTIVE) | Blocks late / dropped |
|---|---|---|---|---|---|
| `set2-siren-1` | yes | 2 | yes | pass | 0 / 0 |
| `set2-siren-2` | yes | 4 | yes | pass | 0 / 0 |
| `set2-siren-3` | yes | 2 | yes | pass | 0 / 0 |
| `set2-siren-4` | yes | 0 | yes | pass | 0 / 0 |
| `set2-siren-5` | yes | 6 | yes | pass | 0 / 0 |
| `set2-quiet-1` | yes | 4 | | pass | 0 / 0 |
| `set2-quiet-2` | yes | 10 | | pass | 0 / 0 |
| `set2-quiet-3` | yes | 13 | | pass | 0 / 0 |
| `set2-music-1` | yes | 14 | | pass | 0 / 0 |
| `set2-music-2` | yes | 0 | | pass | 0 / 0 |
| `set2-music-3` | yes | 0 | | pass | 0 / 0 |

Totals over valid runs (11 of 11; no replacement runs):

- **Siren** (5 runs): hits 5 of 5; false alarms in the 20 s windows with no siren 14; runs that
  pass (a hit and no false alarm) 1 of 5 (`set2-siren-4`).
- **Quiet** (3 runs): false alarms 27; runs that pass 0 of 3.
- **Music** (3 runs): false alarms 14 (14, 0, 0).
- **Input loss**: 11 of 11 valid runs showed NO_SOUND once io-snd was killed, came back LIVE after
  SLM restarted it, stayed LIVE for 10 s with new stream objects, and SLM listed po-io-snd ACTIVE.

Side by side (first set / second set): siren hits 4 of 5 / 5 of 5; false alarms in siren quiet
windows 17 / 14; quiet runs 29 / 27; music runs 10 / 14; input loss 11 of 11 / 11 of 11. Room sound
with no siren played still raised SIREN in every quiet run and in four of five siren quiet windows,
so "no siren raises nothing" does not hold through io-snd in this room in either set. QNX played
nothing through the card during the quiet and siren runs (the private copy of the card's output is
an empty WAV, 44 bytes). The sets differ in code, image and time of day, so the difference between
them is not a measured effect of the fixes.

## Third set (code at `4ce1a14`)

Run after a third review found faults on the live path (the repeat check missed a loop that skips
samples; held samples were stamped when released; the open state and the label were not published
together). All on guest `po-snd`, boot image sha256 `5f7021ea3fbd...` (in each log; build record
`evidence/io-snd/round4-build.md`), built from a clean archive of `4ce1a14`; harness and amendment
commit `16d1bbf`, clean tree. Every run used `--allow-audio-pid 694 --allow-audio-app "Google
Chrome"` with the same reason; at each start `ps` showed pid 694 running Google Chrome, not playing
audio at the start of any of the 11 runs, and the sampled assertion checks (at the start and every
2 s) reported no other app playing audio in any run. The same pass rules as the first set.

| Run | Valid? | False alarms | Siren hit | Input loss (NO_SOUND, back LIVE, held 10 s, SLM ACTIVE) | Blocks late / dropped |
|---|---|---|---|---|---|
| `set3-siren-1` | yes | 2 | yes | pass | 0 / 0 |
| `set3-siren-2` | yes | 2 | yes | pass | 0 / 0 |
| `set3-siren-3` | yes | 0 | yes | pass | 0 / 0 |
| `set3-siren-4` | yes | 0 | yes | pass | 0 / 0 |
| `set3-siren-5` | yes | 0 | yes | pass | 0 / 0 |
| `set3-quiet-1` | yes | 3 | | pass | 0 / 0 |
| `set3-quiet-2` | yes | 5 | | pass | 0 / 0 |
| `set3-quiet-3` | yes | 0 | | pass | 0 / 0 |
| `set3-music-1` | yes | 0 | | pass | 0 / 0 |
| `set3-music-2` | yes | 0 | | pass | 0 / 0 |
| `set3-music-3` | yes | 0 | | pass | 0 / 0 |

Totals over valid runs (11 of 11; no replacement runs):

- **Siren** (5 runs): hits 5 of 5; false alarms in the 20 s windows with no siren 4; runs that pass
  (a hit and no false alarm) 3 of 5 (`set3-siren-3`, `-4`, `-5`).
- **Quiet** (3 runs): false alarms 8 (3, 5, 0); runs that pass 1 of 3 (`set3-quiet-3`).
- **Music** (3 runs): false alarms 0 (0, 0, 0).
- **Input loss**: 11 of 11 valid runs showed NO_SOUND once io-snd was killed, came back LIVE after
  SLM restarted it, stayed LIVE for 10 s with new stream objects, and SLM listed po-io-snd ACTIVE.

Side by side (first / second / third set): siren hits 4 of 5 / 5 of 5 / 5 of 5; false alarms in
siren quiet windows 17 / 14 / 4; quiet runs 29 / 27 / 8; music runs 10 / 14 / 0; input loss 11 of 11
in each. Room sound with no siren played still raised SIREN in two of three quiet runs and in two of
five siren quiet windows, so "no siren raises nothing" does not hold through io-snd in this room in
the third set either. QNX played nothing through the card during the quiet and siren runs (the
private copy of the card's output is an empty WAV, 44 bytes). The sets differ in code, image, time
of day and room (Chrome was playing audio at most second-set starts and at no third-set start), so
the difference between them is not a measured effect of the fixes: the round 4 fixes change what
happens at a capture overrun, a stall or a source change, and the logs do not show how often any of
those occurred during these runs.

## Planted tests for the loss paths

`evidence/io-snd/loss-*.log`, from `tests/target/snd_loss.py`: red on images built before the fix,
green after it. Round 1 is listed in the second amendment, rounds 2 and 4 in `docs/lanes/po-snd.md`.
One round 2 test (`loss-peer-loss-live-r2green.log`) opened the Mac's microphone; none used the
speaker. Round 4 adds `loss-replay-capture-r4b.log`: what the guest records of QEMU's replay when the
Mac side is killed (the 480-sample period holds to the end, not bit-exact). The repeat check's known
limits: a loop that skips samples is not detected unless each skip comes with a capture overrun, and
a loop whose samples change in every 32-sample window is not detected (host test cases 11, 12, 19).

## Trial runs (not counted), `trials/`

| Trial | Valid? | False alarms in the quiet window | Siren hit | Input loss | Verdict |
|---|---|---|---|---|---|
| `live-trial-siren` | yes | 1 (seq 1861) | yes, seq 1880 | old step (stop the Mac side): no NO_SOUND within 15 s, QEMU replayed its old input buffer | FAIL, 2 checks |
| `live-trial-siren-2` | no: the Mac side never connected (a process left from a manual check held QEMU's QMP socket), so the card's input was silence | 0 | no | slay killed one process (`slay_rc=1`, and SLM's io-snd wrapper came back under a new pid), but the harness of that version read exit 1 as a failure | FAIL, 5 checks |
| `live-trial-siren-3` | yes | 4 (seq 2202, 2205, 2207, 2211) | yes, seq 2217 | NO_SOUND once io-snd was gone (seq 2243), LIVE again after SLM restarted it (seq 2263) | FAIL, 1 check |

Correction: this table first said io-snd "was not killed by the run" in `trial-siren-2`. Its log
shows `slay_rc=1`; slay exits with the number of processes it killed, so one was killed.

After `trial-siren-3`, macOS showed Google Chrome "Playing audio"; the unmuted speaker could have
played it into the room during the quiet window. That is why the harness refuses to start, and
checks every 2 s during a run, while another app plays audio.

## Harness changes

- `aca52a5`, before any counted run: the Mac side writes its two recordings (`--out-wav`,
  `--in-copy`) as new private files (mode 0600, no symlinks).
- The second amendment's changes, before any counted run (listed there).
- `21b584c`, after `music-1`: the music liveness check runs `pidin` as root (third amendment,
  `a9f6633`; the later runs' logs name `a9f6633` as their commit).

## Private files

The recordings of room audio (`live-<tag>-card-out.wav`, `live-<tag>-mic-in.wav`) stay in the
gitignored `.private/snd/`. The counted runs' logs print their SHA-256 and size; the trial logs do
not (`trial-siren` has none, `trial-siren-2` names only an empty microphone copy).
