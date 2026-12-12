# The stereo stand-in played the song 4.2 s late (lane PO-ML2)

Rig only: the Mac, its speaker and its microphone. No guest and no QNX part ran.

## What was wrong

In the over-the-air runs the guest's stereo (tunes) sends its song to `host/sink.py`, which
plays it from the Mac speaker. sink.py wrote to the player's input pipe through Python's
buffered writer. On this Mac (Python 3.14) that buffer is 128 KiB, which is 4.1 s of this
audio, and nothing was passed to the player until it filled. So the song left the speaker more
than 4 s after the guest's own copy of it (the reference the listener removes from the
microphone). The listener looks for the stereo's delay only within about 2 s, so it never
found the song and could not remove it.

## The fix

`host/sink.py` opens the player's pipe unbuffered (`bufsize=0`, both players) and writes
each block in full (an unbuffered write can take part of a block).

## The check

`tests/target/sink_latency.py` sends 10 clicks at uneven times (on no common grid) through a
sink at real time, records the microphone, and finds the delay at which a click starts within
20 ms of every click sent. It fails when more than one delay fits, and passes when all 10 fit
one delay of at most 1 s. Its scorer is checked on made-up recordings first (`--selftest`:
clicks delayed 0.25, 0.99, 1.02 and 4.2 s, and 1 kHz bursts every 100 ms that are not clicks;
`sink-latency-selftest.log`, every verdict as expected).

| Log | sink.py | Delay (median of matched clicks) | Clicks at it | Result |
|---|---|---|---|---|
| `sink-latency-red.log` | origin/main 8bf2913 | 4.26 s | 10 of 10 | FAIL (exit 1) |
| `sink-latency-green.log` | this branch | 0.20 s | 10 of 10 | PASS (exit 0) |

Both runs held the shared Mac audio lock; the speaker was muted again after each.

A second-model review then found two scorer faults on made-up recordings: extra click starts
40 ms before six clicks moved the reported delay from 1.02 s to 0.98 s (a false pass), and the
median of an even count took the upper middle value. The scorer now matches every click at
the middle of the delays that fit, fails when a second start lies within 20 ms of it, and
averages the two middle values. `sink-latency-selftest-r2.log` adds both cases (every verdict
as expected). The two logs above came from the earlier scorer; the room measurement was
repeated with this one, under the same lock:

| Log | sink.py | Delay (median of matched clicks) | Clicks at it | Result |
|---|---|---|---|---|
| `sink-latency-red-r2.log` | origin/main 8bf2913 | 4.265 s | 10 of 10 | FAIL (exit 1) |
| `sink-latency-green-r2.log` | this branch | 0.160 s | 10 of 10 | PASS (exit 0) |

The recordings of the r2 runs were not kept, so they cannot be scored again. The room check
was repeated once more with the final scorer, keeping each recording (`--save`, in the
gitignored `.private/`) so `--rescore` can read it again:

| Log | sink.py | Click starts found | Clicks at one delay | Result |
|---|---|---|---|---|
| `sink-latency-red-r3.log` | origin/main 8bf2913 | 10 | 10 of 10 at 4.260 s | FAIL (exit 1), as expected |
| `sink-latency-green-r3.log` | this branch | 8 | 8 of 10; 0.17 to 0.20 s fit | FAIL (exit 1) |
| `sink-latency-green-r3b.log` | this branch | 4 | 3 of 10; 0.17 to 0.20 s fit | FAIL (exit 1) |
| `sink-latency-green-r3c.log` | this branch | 11 | 10 of 10 at 0.170 s | PASS (exit 0) |

The two failed green runs failed because the check did not find every click start in the
recording: the room was louder then (its 1 kHz floor about 3 to 5 times that of the red run),
and the check needs a click 30 times above the floor. The threshold was not changed. All three
green runs put the clicks they found at 0.17 to 0.20 s, and none near 4 s. The third run passed.
`sink-latency-selftest-r3.log` is the scorer's self-test at that commit (every verdict as
expected). `--rescore` now refuses a kept `sent.txt` that is not the 10 clicks' own spacing.

## What it means for the earlier counted runs

Every earlier over-the-air run with music (`evidence/live/`,
`evidence/prereg-2026-12-11/live/`, `evidence/prereg-2026-12-11-ml/live/`) used the buffered
sink on this Mac, so the song should have reached the microphone about 4 s after its
reference, outside the listener's delay search. That is an inference from this measurement:
those runs did not log the delay. Their results stand as published; the new counted runs
(lane PO-ML2) use the fixed sink.

## The microphone path

`host/mic16k.swift` takes the raw microphone through AVAudioEngine's input node. Apple's voice
processing (echo cancellation, noise suppression, gain control) is off unless asked for; mic16k
now refuses to run if it is on and prints its state at start. A trial run on this branch
printed: `mic16k: MacBook Pro Microphone at 48000.0 Hz -> 16000 Hz mono s16le; voice processing
off (isVoiceProcessingEnabled=false)`.
