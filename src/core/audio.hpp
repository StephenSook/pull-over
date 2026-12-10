#pragma once

#include <array>
#include <cstddef>
#include <cstdint>

namespace po::core {

inline constexpr std::size_t kSampleRate = 16000;  // Mono PCM input rate in Hz.
inline constexpr std::size_t kBlockSamples = 1024; // 64 ms; a power of two for the FFT.
inline constexpr std::int64_t kNanosecondsPerSecond = 1'000'000'000;
inline constexpr std::int64_t kNanosecondsPerMillisecond = 1'000'000;
inline constexpr std::int64_t kBlockPeriodNs = kNanosecondsPerSecond * kBlockSamples / kSampleRate;
inline constexpr double kPcmFullScale = 32768.0; // Magnitude of the most negative int16 sample.

struct Block {
  std::uint64_t seq;
  std::int64_t stamp_ns;
  std::int16_t samples[kBlockSamples];
};

using Samples = std::array<double, kBlockSamples>;

// Unsigned subtraction handles the full signed timestamp range without overflow.
constexpr std::uint64_t elapsed_ns(std::int64_t newer, std::int64_t older) noexcept {
  return newer > older ? static_cast<std::uint64_t>(newer) - static_cast<std::uint64_t>(older) : 0;
}

} // namespace po::core
