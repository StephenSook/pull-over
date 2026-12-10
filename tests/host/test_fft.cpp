#include "check.hpp"
#include "core/fft.hpp"

#include <algorithm>
#include <cmath>
#include <numbers>
#include <random>

using namespace po::core;

template <std::size_t Size>
void compare_with_dft(const double* input, const std::array<std::complex<double>, Size>& actual) {
  const std::size_t sample_count = (Size - 1) * 2;
  double largest_error = 0;
  for (std::size_t k = 0; k < actual.size(); ++k) {
    std::complex<double> expected{};
    for (std::size_t i = 0; i < sample_count; ++i) {
      const double angle = 2 * std::numbers::pi * static_cast<double>(i);
      const double window = 0.5 - 0.5 * std::cos(angle / (sample_count - 1));
      const double phase = -angle * k / sample_count;
      expected += input[i] * window * std::complex<double>(std::cos(phase), std::sin(phase));
    }
    const double error = std::abs(actual[k] - expected);
    REQUIRE(std::isfinite(error));
    largest_error = std::max(largest_error, error);
  }
  CHECK(largest_error < 1e-9);
}

int main() {
  RealFft fft;
  Samples input{};
  std::mt19937 rng(1024);
  for (double& sample : input) {
    sample = static_cast<double>(rng()) / std::mt19937::max() - 0.5;
  }
  RealFft::Spectrum spectrum;
  fft.transform(input, spectrum);
  compare_with_dft(input.data(), spectrum);
  RealFft::SliceSpectrum slice;
  fft.transform_slice(std::span(input).first<RealFft::kSliceSamples>(), slice);
  compare_with_dft(input.data(), slice);
  return po::test::result();
}
