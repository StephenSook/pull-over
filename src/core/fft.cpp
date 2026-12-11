#include "core/fft.hpp"

#include <algorithm>
#include <cmath>
#include <numbers>

namespace po::core {
namespace {

void hann(std::span<double> window) noexcept {
  for (std::size_t i = 0; i < window.size(); ++i) {
    const double angle = 2 * std::numbers::pi * static_cast<double>(i) / (window.size() - 1);
    window[i] = 0.5 * (1.0 - std::cos(angle));
  }
}

} // namespace

RealFft::RealFft() noexcept {
  hann(window_);
  hann(slice_window_);
  for (std::size_t i = 1; i < reversed_.size(); ++i) {
    reversed_[i] = (reversed_[i / 2] / 2) + (i % 2) * (kBlockSamples / 2);
  }
  for (std::size_t i = 0; i < twiddles_.size(); ++i) {
    const double angle = -2 * std::numbers::pi * static_cast<double>(i) / kBlockSamples;
    twiddles_[i] = {std::cos(angle), std::sin(angle)};
  }
}

void RealFft::transform(const Samples& input, Spectrum& output) noexcept {
  transform(input, window_, output);
}

void RealFft::transform_slice(std::span<const double, kSliceSamples> input,
                              SliceSpectrum& output) noexcept {
  transform(input, slice_window_, output);
}

void RealFft::transform(std::span<const double> input, std::span<const double> window,
                        std::span<std::complex<double>> output) noexcept {
  const std::size_t size = input.size();
  const std::size_t stride = kBlockSamples / size;
  for (std::size_t i = 0; i < size; ++i) {
    work_[reversed_[i] / stride] = input[i] * window[i];
  }
  for (std::size_t width = 2; width <= size; width *= 2) {
    const std::size_t half = width / 2;
    for (std::size_t base = 0; base < size; base += width) {
      for (std::size_t offset = 0; offset < half; ++offset) {
        const auto even = work_[base + offset];
        const auto odd = work_[base + offset + half] * twiddles_[offset * (kBlockSamples / width)];
        work_[base + offset] = even + odd;
        work_[base + offset + half] = even - odd;
      }
    }
  }
  std::copy_n(work_.begin(), output.size(), output.begin());
}

} // namespace po::core
