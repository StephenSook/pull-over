#pragma once

#include "core/fft.hpp"

namespace po::core {

enum class Pattern { NONE, WAIL, YELP, HI_LO };
const char* name(Pattern pattern) noexcept;

struct SirenFeatures {
  bool candidate = false;
  double score = 0;
  Pattern pattern = Pattern::NONE;
  double peak_hz = 0;
  double level_dbfs = tuning::kLevelFloorDbfs;
  double peak_to_band = 0;
  bool harmonic = false;
  // The blocks a raise counts hold one steady plain line, as from a reversing beeper
  // (SirenDetector::steady_tone(); set by process() only).
  bool steady_tone = false;
};

class SirenDetector {
 public:
  SirenFeatures process(const Samples& input) noexcept;
  // The same block check without recording the block (no pattern): for a look at a signal
  // that is not the one being tracked.
  SirenFeatures peek(const Samples& input) noexcept;
  void reset() noexcept;

 private:
  struct Observation {
    double peak_hz = 0;
    bool tonal = false;
    bool fast = false;
    bool plain = false;
    bool candidate = false;
  };

  SirenFeatures examine(const Samples& input, Observation& seen) noexcept;

  const Observation& recent(std::size_t age) const noexcept;
  Pattern pattern() const noexcept;
  bool hi_lo() const noexcept;
  bool wail() const noexcept;
  bool steady_tone() const noexcept;

  RealFft fft_;
  std::array<Observation, tuning::kHistoryBlocks> history_{};
  std::size_t next_ = 0;
  std::size_t count_ = 0;
};

} // namespace po::core
