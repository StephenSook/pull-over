#pragma once

#include "core/siren.hpp"
#include "core/state.hpp"

#include <array>
#include <cstdint>

namespace po::core {

// Whether the siren is getting louder (closer), quieter (passing) or neither (steady) while a
// warning is up. One microphone cannot measure distance, so this never claims one: it is the
// slope of the siren band's level over the last blocks, nothing more.
enum class Trend : std::uint8_t { UNKNOWN = 0, CLOSER = 1, PASSING = 2, STEADY = 3 };

// The protocol's words: "unknown", "closer", "passing", "steady".
const char* name(Trend trend) noexcept;

struct TrendConfig {
  std::size_t window_blocks = tuning::kTrendWindowBlocks;  // 2..kTrendWindowBlocks
  std::size_t min_samples = tuning::kTrendMinSamples;
  double enter_db = tuning::kTrendEnterDb;
  double steady_db = tuning::kTrendSteadyDb;
  std::size_t dwell_blocks = tuning::kTrendDwellBlocks;
};

// An observer of the warning path. update() reads one block's features and the state step()
// already chose for that block; nothing step() reads comes from here, so the trend cannot
// raise, hold or clear a warning (tests/host/test_trend.cpp, docs/PREREG-AMENDMENT-2026-12-12-trend.md).
// Fixed storage, no allocation, one pass over at most kTrendWindowBlocks values per block.
class TrendEstimator {
 public:
  explicit TrendEstimator(TrendConfig config = {}) noexcept;

  // Records the block's siren-band level when the block is a siren candidate. While the state
  // is SIREN or CLEARING it returns the trend; otherwise UNKNOWN, and the word starts over.
  Trend update(std::uint64_t seq, const SirenFeatures& features, AlertState state) noexcept;
  Trend current() const noexcept { return shown_; }
  // Forgets every block (a new input stream).
  void reset() noexcept;

 private:
  struct Sample {
    std::uint64_t seq = 0;
    double level = 0;
  };

  // The fitted change of the level over the window, in dB, from the samples no older than the
  // window; false with fewer than min_samples of them.
  bool change_db(std::uint64_t seq, double& change) const noexcept;

  TrendConfig config_;
  std::array<Sample, tuning::kTrendWindowBlocks> samples_{};
  std::size_t next_ = 0;
  std::size_t count_ = 0;
  Trend shown_ = Trend::UNKNOWN;
  Trend pending_ = Trend::UNKNOWN;
  std::size_t pending_blocks_ = 0;
};

} // namespace po::core
