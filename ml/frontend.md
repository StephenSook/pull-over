# Front end: log-mel features for the siren classifier

Fixed on 2026-12-10, before training. Reference code: `ml/frontend.py`. Generated tables: `ml/export/pullover_frontend.h` and `ml/export/mel_fb.f32`. The C++ classifier front end in `src/classifier/sirennet.hpp` multiplies each sample by the exported periodic Hann table. The DSP path in `src/core/fft.cpp` uses a symmetric Hann window.

## Parameters

| item | value |
|---|---|
| sample rate | 16,000 Hz, mono |
| input samples | int16 PCM, converted as `x = s / 32768.0f` |
| frame length (n_fft) | 1,024 samples (64 ms) |
| hop | 512 samples (32 ms) |
| framing | no padding, no centring: frame i = samples [512 i, 512 i + 1024) |
| window | periodic Hann, `w[i] = 0.5 - 0.5 cos(2 pi i / 1024)`, i = 0..1023 (computed in double, stored as float32) |
| spectrum | real FFT of `frame * w`, 513 bins, `power[k] = re^2 + im^2`, no 1/N scaling |
| bin frequency | `f_k = k * 16000 / 1024` Hz, k = 0..512 |
| mel scale | HTK: `mel(f) = 2595 log10(1 + f / 700)` |
| bands | 64 triangular filters, 50 Hz to 8,000 Hz |
| band edges | 66 points equally spaced in mel from mel(50) to mel(8000), converted back to Hz; the first and last are set to exactly 50 and 8000 |
| filter weight | band b has corners lo = e[b], centre = e[b+1], hi = e[b+2]; weight at bin k = max(0, min((f_k - lo)/(centre - lo), (hi - f_k)/(hi - centre))), computed in double, stored as float32; no area normalisation; peak at most 1 |
| mel energy | `mel[b] = sum_k fb[b][k] * power[k]` |
| compression | `logmel[b] = ln(mel[b] + 1e-6)` (natural log) |
| window for the network | 32 consecutive frames x 64 bands = (31 x 512 + 1024) = 16,896 samples (1.056 s; frame starts span 1.024 s) |
| window hop in evaluation | 16 frames (0.512 s); a 3.0 s clip gives 4 windows |

The dense filterbank is in `ml/export/mel_fb.f32`: 64 x 513 float32, little-endian, row-major (band, bin). `pullover_frontend.h` holds the same weights in sparse form (start bin, length, offset) as exact hex float literals, plus the Hann table.

## Network input
The network sees the log-mel window after normalisation and int8 quantisation, in float32:

```
t = (logmel - kInMu) * kInK        // kInMu = training mean of logmel; kInK = 1 / (sigma * s_in)
q = clamp(round_half_away(t), -127, 127)
```

`kInMu` and `kInK` are in `ml/export/pullover_model.h` as exact hex float literals. From `q` onward everything is integer and must match `ml/int8_ref.py` bit for bit.

## Parity targets
- Log-mel: close, not exact. Different FFT code gives different round-off. Expect agreement to about 1e-3 on the known-answer windows in `ml/export/KAT.md`.
- int8 input from a given log-mel: exact (std::round in float32 matches the reference).
- int8 network: exact.
