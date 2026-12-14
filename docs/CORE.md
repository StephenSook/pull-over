# Portable audio core

Pull Over looks for emergency siren sounds in the PCM it reads from the `mic` process (recorded or software-mixed in every test so far). It can subtract the stereo's reference signal before it makes an alert decision.

```mermaid
flowchart LR
    Mic[Input block from mic] --> Raw[Raw siren detector]
    Mic --> Filter[Adaptive filter]
    Ref[Stereo reference] --> Filter
    Filter --> Residual[Residual siren detector]
    Raw --> Select[Choose detector result]
    Residual --> Select
    Select --> State[Alert state]
    Hint[Classifier hint] --> State
```

## Detect a siren

1. Call `ResidualGate::process` once for each new mic block. Give it the matching reference block if the stereo has one.
2. The detector applies a Hann window so the ends of each block contribute less spectral leakage. A radix-2 FFT measures energy at each frequency. All window values and FFT weights are ready when the detector starts.
3. The detector finds the strongest peak from 500 to 1800 Hz. It interpolates between bins for a finer pitch reading. It divides energy near that peak by energy in the full band. Energy near twice the pitch adds to the score. The score is a heuristic in `[0, 1]`.
4. The tracker keeps about six seconds of peak history. `WAIL` follows slow sweeps, roughly 600 to 1500 Hz over 3 to 6 seconds. It checks time between turns once it sees enough of them. `HI_LO` looks for a steady tone, a jump, and the start of a different steady tone.
5. `YELP` needs a wide full-block spectrum plus coherent movement between short slices. It uses the breadth and motion inside each block, since a 64 ms block can cover much of a 0.15 to 0.4 second sweep. It can carry the label through a narrow part of the sweep. The detector does not estimate a yelp period from these slices.

A steady tone can qualify before the tracker has enough history to name a pattern. This lets a hi-lo siren qualify during its first tone. `NONE` means that the current block has no named pattern. Blocks below the level floor report a peak of zero.

## Gate stereo audio

The reference and mic blocks must cover the same sample interval. Give both sources timestamps from the same monotonic clock. The filter uses an adjustable set of recent reference samples to predict the stereo sound in the mic. Normalized least mean squares, or NLMS, adjusts the prediction from the measured error. The residual is the mic signal minus the prediction.

A fresh reference selects the residual detector. A residual candidate sets `candidate_from_cabin` only if the song does not explain its peak. If the raw mic has a candidate and the residual has none, the gate suppresses that candidate.

A missing or stale reference selects the raw result immediately. The gate drops its old filter history and clears `candidate_from_cabin`. The status becomes `LOST` after more than two missed block periods. `OK` can therefore cover the first two missed blocks. `NONE` means reference input was disabled. A fresh reference restores `OK` and lets the filter learn again.

## Raise and clear an alert

Pass the gate's effective candidate, `candidate_from_cabin`, `judged` and `removing` flags to `step` with the classifier hint. Pass the current mic block and the current time. Pass a null block to check for timeout. `step` returns new state and does not read a clock.

- `INCONCLUSIVE` lasts until eight on-time blocks have been seen, unless input is unavailable.
- `LISTENING` raises a warning on six consecutive candidate blocks. A raw mic candidate counts even when the reference is late. Without a candidate, an unjudged block breaks the streak but does not count toward clearing a warning.
- A judged cabin candidate qualifies for two more rules while the filter removes a song. On a qualifying block, the detector can warn if six of the last eight blocks qualify. With a classifier hint on the current block, three consecutive qualifying blocks suffice. A hint alone cannot start a warning.
- `SIREN` is the warning. It holds through up to seven non-candidates in a row. The eighth moves it to `CLEARING`, where the warning stays active. A new candidate returns it to `SIREN` only after `CLEARING` has shown for eight blocks; before that it stays `CLEARING` and the count of non-candidates starts again. Sixteen consecutive non-candidates clear the warning. The default hold uses eight blocks for transitions between `SIREN` and `CLEARING`, and the hold changes only which of the two active states shows, not whether the warning is active. Loss of input can bypass that hold: if blocks stop during a warning, `NO_SOUND` shows as soon as the input is unavailable (the replay clip ending in `evidence/target/wow-green.log` is an example). These are detector rules, counted in blocks.
- `HELD` marks a repeated sequence number. A duplicate does not refresh the time of the last real input.
- `NO_SOUND` marks a gap of three block periods or sixteen exact-zero blocks in a row. A timeout takes priority over `HELD`.

Every state includes `age_ms`. It is the time since the last real block's timestamp, or since the first call if no block has arrived. Faults reset alert streaks. Sequence gaps break streaks. The hint only changes the threshold on an effective candidate. Both paths use the same clearing rule, so a warning raised by DSP alone is also raised with hints enabled.

## Constants

- Audio format and units are in [audio.hpp](../src/core/audio.hpp).
- Detection and alert settings are in [tuning.hpp](../src/core/tuning.hpp).

| Setting | Value | Reason |
|---|---|---|
| Sample rate and block size | 16,000 Hz, 1,024 mono signed 16-bit samples | A 64 ms block fits a power-of-two FFT. |
| Timestamp units | 1,000,000,000 ns per second, 1,000,000 ns per ms | Convert block stamps and state age with integer arithmetic. |
| PCM full scale | 32,768 | Normalize by the magnitude of the smallest signed sample. |
| Peak search band | 500 to 1,800 Hz | Cover the expected frequencies with room on both sides. |
| Minimum level | -42 dBFS RMS | Reject quiet residual tones and very weak input. |
| Level reporting floor | -120 dBFS | Give silence a finite reading. |
| Minimum energy in search band | 10% of total energy | Reject sounds dominated by other bands. |
| Peak energy and width | 60% of band energy within 2 bins on either side of the peak | Include Hann spread and small changes in pitch. Reject energy split over several notes. |
| Second harmonic | Within 90 Hz of twice the peak, at least 3% of peak energy | Allow the harmonic to move during a sweep. |
| Harmonic score bonus | 0.08 | Raise confidence without making a harmonic required. |
| Yelp slices | 4 slices of 256 samples, 64% peak energy per slice | Resolve motion in 16 ms views with enough room for a wider chirp. |
| Yelp breadth | At least 4 effective bins | A single stationary Hann peak occupies about two effective bins. The measure uses squared total band power divided by the sum of squared bin powers. |
| Yelp movement | At least 145 Hz overall and 2 slice steps of at least 65 Hz | Require movement within the block. One large step can be a hi-lo boundary. |
| Yelp lookback | 3 blocks, including the current block | Preserve the label for narrow blocks around a turn. |
| Sweep history | 94 blocks | Keep about six seconds in fixed storage. |
| Wail trend | 4 blocks, at least 24 Hz of movement, at most 95 Hz between adjacent peaks | Look for slow motion before a full cycle has passed. |
| Wail turn | 125 Hz of reverse motion, 22 to 49 blocks between turns | Ignore small changes and accept roughly 1.5 to 3 seconds per half cycle. |
| Hi-lo pitches | 55 Hz tolerance per tone and at least 145 Hz between tones | Allow pitch drift and require two distinct tones. |
| Hi-lo timing | 7 to 17 blocks on the old tone and 3 blocks to confirm the new tone | Allow about 0.5 to 1 second per tone and one mixed block at the switch. |
| NLMS taps | 256 by default, clamped to 1 through 1,024 | Cover a short delay with a fixed limit on work and storage. |
| NLMS step | 0.60 by default, clamped to 0 through 1 | Adapt quickly and limit each update. Zero freezes the weights. |
| NLMS denominator floor | `taps * 1e-6` (0.000256 for 256 taps) | Limit changes to the filter when the reference is quiet. |
| Reference freshness | Timestamp skew less than one block period and a new sequence with a later timestamp | Reject duplicate or misaligned blocks before subtracting. |
| Reference status grace | 2 missing block periods | Report a sustained loss while using raw input from the first miss. |
| Warm-up | 8 real blocks | Collect initial history before the first warning decision. |
| Raise and fast raise | 6 consecutive candidates, or 6 of 8 qualifying cabin blocks | A current hint reduces the cabin requirement to 3 qualifying blocks in a row. |
| Hold | 8 blocks | Transitions between `SIREN` and `CLEARING` wait for eight blocks. Loss of input can bypass the hold (`NO_SOUND` is not held). |
| Clear | 16 consecutive non-candidates | Keep the warning through a short dropout, and show `CLEARING` for 8 blocks after the hold before it ends. |
| No input | 3 block periods or 16 exact-zero blocks | Detect missing blocks or about a second of digital silence. |

## Run the host build and replay

```sh
cmake -S . -B build-host -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build-host
ctest --test-dir build-host --output-on-failure

cmake --preset sanitizers
cmake --build --preset sanitizers
ctest --preset sanitizers

build-host/po_replay mic.wav --ref stereo.wav --expect SIREN
```

Replay takes 16-bit PCM WAV at 16,000 Hz. It averages the left and right channels of stereo input. Use a reference with the same starting time as the mic file. A partial last mic block is padded with zeroes. A reference block that ends before its matching mic data is treated as missing.

Replay prints one JSON line on the first block and one each time the alert state changes. Each line includes the reference status at that point. With `--expect`, it checks the final state. `SIREN` and `CLEARING` count as an active warning. `LISTENING` counts as clear.

| Exit code | Meaning with `--expect` |
|---|---|
| 0 | Final verdict matches. |
| 1 | Final verdict differs, or a file, argument, or output error occurred. |
| 2 | Final verdict is inconclusive. |
| 3 | The input has no audio frames or the final state is `NO_SOUND`. |

Without `--expect`, a valid replay exits 0. File, argument, or output errors still exit 1.

## Limits

This is a prototype. Generated host tests exercise the signal shapes, stereo cancellation, and state rules. A sustained musical note, whistle, or synth sweep in the search band can look like a siren. The filter needs an aligned reference and a delay it can learn within its tap window. A separate tone that overlaps the stereo in pitch can also be partly removed. Gentle yelps may look like wails. Stereo averaging can cancel sounds that have opposite phases in the two channels. The score and labels have no on-road calibration.
