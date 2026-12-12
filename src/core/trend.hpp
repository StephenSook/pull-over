#pragma once

#include "core/siren.hpp"
#include "core/state.hpp"

#include <array>
#include <cstdint>

namespace po::core {

// Whether the siren is getting louder (closer), quieter (passing) or neither (steady) while a
// warning is up. One microphone cannot measure distance, so this never claims one: it is how
// the siren band's level changes over the last blocks, nothing more.
enum class Trend : std::uint8_t { UNKNOWN = 0, CLOSER = 1, PASSING = 2, STEADY = 3 };

// The protocol's words: "unknown", "closer", "passing", "steady".
const char* name(Trend trend) noexcept;

// The word to publish: every word when all_words (a measurement run, PO_TREND=1); otherwise only
// the words tuning::kTrendShow* allows, and unknown for the rest.
Trend publishable(Trend trend, bool all_words) noexcept;
// Whether any word may be published by default (so the listener runs the trend at all).
constexpr bool any_trend_shown() noexcept {
  return tuning::kTrendShowCloser || tuning::kTrendShowPassing || tuning::kTrendShowSteady;
}

struct TrendConfig {
  std::size_t window_blocks = tuning::kTrendWindowBlocks;  // 2..kTrendWindowBlocks
  std::size_t min_samples = tuning::kTrendMinSamples;
  std::size_t min_pairs = tuning::kTrendMinPairs;
  std::size_t min_gap_blocks = tuning::kTrendMinGapBlocks;
  double pitch_match = tuning::kTrendPitchMatch;
  double enter_db = tuning::kTrendEnterDb;
  double steady_db = tuning::kTrendSteadyDb;
  std::size_t dwell_blocks = tuning::kTrendDwellBlocks;
};

// An observer of the warning path. update() reads one block's features and the state step()
// already chose for that block; nothing step() reads comes from here, so the trend cannot
// raise, hold or clear a warning (tests/host/test_trend.cpp, docs/PREREG-AMENDMENT-2026-12-12-trend.md).
//
// How: it keeps the siren blocks of the window (level and pitch). A horn and a microphone are
// louder at some pitches than others, and a wail sweeps its pitch, so it compares the level
// only between two blocks at the same pitch (within pitch_match) and at least min_gap_blocks
// apart. The least-squares slope of those level differences against the blocks between them,
// times the window, is the change in dB: at least enter_db is closer, at most -enter_db is
// passing, inside +-steady_db is steady, between the bars the word does not change. A new word
// shows only after it was seen dwell_blocks blocks in a row.
//
// Fixed storage, no allocation; at most kTrendWindowBlocks^2 / 2 pair checks per block.
class TrendEstimator {
 public:
  explicit TrendEstimator(TrendConfig config = {}) noexcept;

  // Records the block when it is a siren candidate. While the state is SIREN or CLEARING it
  // returns the trend; otherwise UNKNOWN, and the word starts over.
  Trend update(std::uint64_t seq, const SirenFeatures& features, AlertState state) noexcept;
  Trend current() const noexcept { return shown_; }
  // Forgets every block (a new input stream).
  void reset() noexcept;

 private:
  struct Sample {
    std::uint64_t seq = 0;
    double level = 0;
    double log2_hz = 0;
  };

  // The fitted change over the window, in dB; false with too few blocks or pairs.
  bool change_db(std::uint64_t seq, double& change) const noexcept;

  TrendConfig config_;
  double log2_match_ = 0;
  std::array<Sample, tuning::kTrendWindowBlocks> samples_{};
  std::size_t next_ = 0;
  std::size_t count_ = 0;
  Trend shown_ = Trend::UNKNOWN;
  Trend pending_ = Trend::UNKNOWN;
  std::size_t pending_blocks_ = 0;
};

} // namespace po::core
