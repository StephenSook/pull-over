#pragma once

#include "core/audio.hpp"

#include <complex>
#include <span>

namespace po::core {

inline constexpr std::size_t kSweepSlices = 4; // Four 16 ms views of a fast sweep.

class RealFft {
 public:
  static constexpr std::size_t kSliceSamples = kBlockSamples / kSweepSlices;
  using Spectrum = std::array<std::complex<double>, kBlockSamples / 2 + 1>;
  using SliceSpectrum = std::array<std::complex<double>, kSliceSamples / 2 + 1>;

  RealFft() noexcept;
  void transform(const Samples& input, Spectrum& output) noexcept;
  void transform_slice(std::span<const double, kSliceSamples> input,
                       SliceSpectrum& output) noexcept;

 private:
  void transform(std::span<const double> input, std::span<const double> window,
                 std::span<std::complex<double>> output) noexcept;

  Samples window_{};
  std::array<double, kSliceSamples> slice_window_{};
  std::array<std::size_t, kBlockSamples> reversed_{};
  std::array<std::complex<double>, kBlockSamples / 2> twiddles_{};
  std::array<std::complex<double>, kBlockSamples> work_{};
};

} // namespace po::core
