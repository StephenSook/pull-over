#pragma once

#include "core/audio.hpp"

#include <algorithm>
#include <cmath>
#include <numbers>
#include <random>

namespace po::test {

using namespace core;

inline constexpr double kTau = 2 * std::numbers::pi;

inline Block new_block(std::uint64_t seq) {
  return {seq, static_cast<std::int64_t>(seq) * kBlockPeriodNs, {}};
}

inline std::int16_t pcm(double sample) {
  return static_cast<std::int16_t>(std::lround(std::clamp(sample * kPcmFullScale, -32768.0, 32767.0)));
}

inline double uniform(std::mt19937& rng) {
  return 2.0 * rng() / std::mt19937::max() - 1.0;
}

enum class Shape { Sweep, HiLo };

struct Siren {
  Shape shape;
  double period;
  double low_hz;
  double high_hz;
  double amplitude;
  double start_cycles = 0;
  double harmonic = 0.22;  // the second harmonic's amplitude, relative to the fundamental
  double phase = 0;
  std::size_t tick = 0;

  double next() {
    const double position = tick++ / (period * kSampleRate) + start_cycles;
    const double fraction = shape == Shape::Sweep ? 0.5 - 0.5 * std::cos(kTau * position)
                                                  : (position - std::floor(position) >= 0.5);
    const double hz = low_hz + (high_hz - low_hz) * fraction;
    phase += kTau * hz / kSampleRate;
    return amplitude * (std::sin(phase) + harmonic * std::sin(2 * phase));
  }
};

inline double chord(std::uint64_t tick) {
  constexpr double fundamentals[] = {521.0, 657.0, 781.0, 928.0};
  const double time = static_cast<double>(tick) / kSampleRate;
  double value = 0;
  for (const double hz : fundamentals) {
    const double phase = kTau * hz * time;
    value += std::sin(phase) + 0.24 * std::sin(phase * 2);
  }
  return value / 5;
}

} // namespace po::test
