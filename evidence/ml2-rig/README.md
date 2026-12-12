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

`host/sink.py` opens the player's pipe unbuffered (`bufsize=0`, both players).

## The check

`tests/target/sink_latency.py` sends 10 clicks at uneven times through a sink at real time,
records the microphone, and finds the one delay at which all 10 clicks line up. It passes when
all 10 are heard at one delay of at most 1 s.

| Log | sink.py | Delay found | Clicks at it | Result |
|---|---|---|---|---|
| `sink-latency-red.log` | origin/main 8bf2913 | 4.22 s | 10 of 10 | FAIL (exit 1) |
| `sink-latency-green.log` | this branch | 0.16 s | 10 of 10 | PASS (exit 0) |

Both runs held the shared Mac audio lock; the speaker was muted again after each.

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
