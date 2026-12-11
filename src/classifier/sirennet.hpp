#pragma once
// Pull Over's int8 siren classifier, in plain C++20: the log-mel front end
// (ml/frontend.md) and the int8 network (ml/int8_ref.py, the bit-for-bit reference).
// No allocation and no QNX headers, so the same code runs the known-answer test
// (ml/export/KAT.md) on the Mac and in the guest. All working memory lives inside the
// objects; make them static or members, never per call.
#include "pullover_frontend.h"
#include "pullover_model.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <complex>
#include <cstdint>
#include <numbers>

namespace po::classifier {

namespace fe = pullover::frontend;
namespace nm = pullover::model;

static_assert(fe::kMels == nm::kMels && fe::kWindowFrames == nm::kFrames);
static_assert(fe::kFft == 1024 && fe::kHop == 512 && fe::kBins == fe::kFft / 2 + 1);

using LogMelFrame = std::array<float, nm::kMels>;
using Input = std::array<std::int8_t, nm::kFrames * nm::kMels>;  // [frame][mel]
using Logits = std::array<std::int8_t, nm::kClasses>;            // [0] not_siren, [1] siren

// ---- front end -------------------------------------------------------------------------
// One frame of 1024 int16 samples -> 64 log-mel values:
//   x = s / 32768 (float32), v = x * hann (float32), power = |FFT(v)|^2 (FFT in double,
//   power rounded to float32), mel[b] = sum_k fb[b][k] * power[k], out = ln(mel + 1e-6).
// The reference uses numpy's FFT; ours differs in the last bits, so the log-mel is close,
// not exact (KAT.md item 3). Exactness starts at the int8 input (quantize below).
class FrontEnd {
 public:
  FrontEnd() noexcept {
    constexpr int n = fe::kFft;
    int bits = 0;
    while ((1 << bits) < n) ++bits;
    for (int i = 0; i < n; ++i) {
      int r = 0;
      for (int b = 0; b < bits; ++b) r |= ((i >> b) & 1) << (bits - 1 - b);
      rev_[static_cast<std::size_t>(i)] = static_cast<std::uint16_t>(r);
    }
    for (int k = 0; k < n / 2; ++k) {
      const double a = -2.0 * std::numbers::pi * k / n;
      tw_[static_cast<std::size_t>(k)] = {std::cos(a), std::sin(a)};
    }
  }

  void frame(const std::int16_t* pcm, LogMelFrame& out) noexcept {
    constexpr std::size_t n = fe::kFft;
    for (std::size_t i = 0; i < n; ++i) {
      const float x = static_cast<float>(pcm[i]) / 32768.0f;
      const float v = x * fe::kHann[i];
      work_[rev_[i]] = {static_cast<double>(v), 0.0};
    }
    for (std::size_t len = 2; len <= n; len <<= 1) {
      const std::size_t half = len / 2, step = n / len;
      for (std::size_t s = 0; s < n; s += len) {
        for (std::size_t j = 0; j < half; ++j) {
          const std::complex<double> t = tw_[j * step] * work_[s + j + half];
          work_[s + j + half] = work_[s + j] - t;
          work_[s + j] += t;
        }
      }
    }
    for (std::size_t k = 0; k < static_cast<std::size_t>(fe::kBins); ++k) {
      const double re = work_[k].real(), im = work_[k].imag();
      power_[k] = static_cast<float>(re * re + im * im);
    }
    for (std::size_t b = 0; b < static_cast<std::size_t>(fe::kMels); ++b) {
      const auto start = static_cast<std::size_t>(fe::kMelStart[b]);
      const auto len = static_cast<std::size_t>(fe::kMelLen[b]);
      const auto off = static_cast<std::size_t>(fe::kMelOffset[b]);
      double acc = 0.0;
      for (std::size_t j = 0; j < len; ++j) {
        acc += static_cast<double>(fe::kMelWeights[off + j]) * static_cast<double>(power_[start + j]);
      }
      out[b] = std::log(static_cast<float>(acc) + fe::kLogEps);
    }
  }

 private:
  std::array<std::complex<double>, fe::kFft> work_{};
  std::array<std::complex<double>, fe::kFft / 2> tw_{};
  std::array<std::uint16_t, fe::kFft> rev_{};
  std::array<float, fe::kBins> power_{};
};

// ---- input quantisation ----------------------------------------------------------------
// t = (logmel - kInMu) * kInK as two float32 operations, then round half away from zero
// (std::round) and clamp to -127..127. `frames` holds the 32 frames oldest first.
inline std::int8_t quantize_one(float logmel) noexcept {
  const float d = logmel - nm::kInMu;
  const float t = d * nm::kInK;
  const float r = std::round(t);
  return static_cast<std::int8_t>(std::clamp(r, static_cast<float>(nm::kQMin), static_cast<float>(nm::kQMax)));
}

inline void quantize(const LogMelFrame* const* frames, Input& q) noexcept {
  for (std::size_t f = 0; f < static_cast<std::size_t>(nm::kFrames); ++f) {
    for (std::size_t b = 0; b < static_cast<std::size_t>(nm::kMels); ++b) {
      q[f * nm::kMels + b] = quantize_one((*frames[f])[b]);
    }
  }
}

// ---- int8 network ----------------------------------------------------------------------
// requant(acc, m, s) = (int64(acc) * m + 2^(s-1)) >> s, an arithmetic shift (round half up).
inline std::int64_t requant(std::int64_t acc, std::int32_t mult, int shift) noexcept {
  return (acc * mult + (std::int64_t{1} << (shift - 1))) >> shift;
}

class Net {
 public:
  void forward(const Input& in, Logits& out) noexcept {
    conv_pool<1, nm::kC1, nm::kFrames, nm::kMels>(in.data(), nm::kConv1W.data(), nm::kConv1B.data(),
                                                    nm::kConv1Mult, nm::kConv1Shift, a1_.data(), y_.data());
    conv_pool<nm::kC1, nm::kC2, nm::kFrames / 2, nm::kMels / 2>(a1_.data(), nm::kConv2W.data(), nm::kConv2B.data(),
                                                                  nm::kConv2Mult, nm::kConv2Shift, a2_.data(),
                                                                  y_.data());
    conv_pool<nm::kC2, nm::kC3, nm::kFrames / 4, nm::kMels / 4>(a2_.data(), nm::kConv3W.data(), nm::kConv3B.data(),
                                                                  nm::kConv3Mult, nm::kConv3Shift, a3_.data(),
                                                                  y_.data());
    constexpr int positions = (nm::kFrames / 8) * (nm::kMels / 8);
    static_assert(positions == nm::kGapCount);
    std::array<std::int32_t, nm::kC3> sum{};
    for (int c = 0; c < nm::kC3; ++c) {
      std::int32_t s = 0;
      for (int p = 0; p < positions; ++p) s += a3_[static_cast<std::size_t>(c * positions + p)];
      sum[static_cast<std::size_t>(c)] = s;
    }
    for (int k = 0; k < nm::kClasses; ++k) {
      std::int64_t acc = nm::kFcB[static_cast<std::size_t>(k)];
      for (int c = 0; c < nm::kC3; ++c) {
        acc += static_cast<std::int64_t>(nm::kFcW[static_cast<std::size_t>(k * nm::kC3 + c)]) *
               sum[static_cast<std::size_t>(c)];
      }
      const std::int64_t v = std::clamp<std::int64_t>(requant(acc, nm::kFcMult, nm::kFcShift), nm::kQMin, nm::kQMax);
      out[static_cast<std::size_t>(k)] = static_cast<std::int8_t>(v);
    }
  }

  static int margin(const Logits& l) noexcept { return int{l[1]} - int{l[0]}; }
  static bool siren(const Logits& l) noexcept { return margin(l) > nm::kSirenMarginThreshold; }

 private:
  // 3x3 convolution with zero padding 1, requant, ReLU (clamp 0..127), then 2x2 max pool.
  // in [C][H][W], w [O][C][3][3], out [O][H/2][W/2]; y is scratch for one [H][W] plane.
  template <int C, int O, int H, int W>
  static void conv_pool(const std::int8_t* in, const std::int8_t* w, const std::int32_t* b, std::int32_t mult,
                        int shift, std::int8_t* out, std::int8_t* y) noexcept {
    for (int o = 0; o < O; ++o) {
      for (int r = 0; r < H; ++r) {
        for (int c = 0; c < W; ++c) {
          std::int32_t acc = b[o];
          for (int i = 0; i < C; ++i) {
            const std::int8_t* wk = w + ((o * C + i) * 9);
            const std::int8_t* plane = in + i * H * W;
            for (int dy = 0; dy < 3; ++dy) {
              const int rr = r + dy - 1;
              if (rr < 0 || rr >= H) continue;
              for (int dx = 0; dx < 3; ++dx) {
                const int cc = c + dx - 1;
                if (cc < 0 || cc >= W) continue;
                acc += std::int32_t{wk[dy * 3 + dx]} * plane[rr * W + cc];
              }
            }
          }
          y[r * W + c] = static_cast<std::int8_t>(std::clamp<std::int64_t>(requant(acc, mult, shift), 0, nm::kQMax));
        }
      }
      for (int r = 0; r < H / 2; ++r) {
        for (int c = 0; c < W / 2; ++c) {
          const std::int8_t* p = y + (2 * r) * W + 2 * c;
          out[(o * (H / 2) + r) * (W / 2) + c] = std::max({p[0], p[1], p[W], p[W + 1]});
        }
      }
    }
  }

  std::array<std::int8_t, nm::kC1 * (nm::kFrames / 2) * (nm::kMels / 2)> a1_{};
  std::array<std::int8_t, nm::kC2 * (nm::kFrames / 4) * (nm::kMels / 4)> a2_{};
  std::array<std::int8_t, nm::kC3 * (nm::kFrames / 8) * (nm::kMels / 8)> a3_{};
  std::array<std::int8_t, nm::kFrames * nm::kMels> y_{};
};

} // namespace po::classifier
