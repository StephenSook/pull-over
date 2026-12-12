#include "core/trend.hpp"

#include <algorithm>

namespace po::core {

const char* name(Trend trend) noexcept {
  switch (trend) {
    case Trend::UNKNOWN: return "unknown";
    case Trend::CLOSER: return "closer";
    case Trend::PASSING: return "passing";
    case Trend::STEADY: return "steady";
  }
  return "unknown";
}

TrendEstimator::TrendEstimator(TrendConfig config) noexcept : config_(config) {
  config_.window_blocks = std::clamp<std::size_t>(config_.window_blocks, 2, tuning::kTrendWindowBlocks);
  config_.min_samples = std::clamp<std::size_t>(config_.min_samples, 2, config_.window_blocks);
}

void TrendEstimator::reset() noexcept {
  next_ = 0;
  count_ = 0;
  shown_ = Trend::UNKNOWN;
  pending_ = Trend::UNKNOWN;
  pending_blocks_ = 0;
}

bool TrendEstimator::change_db(std::uint64_t seq, double& change) const noexcept {
  // Least squares of level against age in blocks, over the samples inside the window.
  double n = 0;
  double sx = 0;
  double sy = 0;
  double sxx = 0;
  double sxy = 0;
  for (std::size_t i = 0; i < count_; ++i) {
    const Sample& s = samples_[i];
    if (s.seq > seq || seq - s.seq >= config_.window_blocks) {
      continue;
    }
    const double x = -static_cast<double>(seq - s.seq);
    n += 1;
    sx += x;
    sy += s.level;
    sxx += x * x;
    sxy += x * s.level;
  }
  const double spread = n * sxx - sx * sx;
  if (n < static_cast<double>(config_.min_samples) || spread <= 0) {
    return false;
  }
  const double slope = (n * sxy - sx * sy) / spread;  // dB per block
  change = slope * static_cast<double>(config_.window_blocks - 1);
  return true;
}

Trend TrendEstimator::update(std::uint64_t seq, const SirenFeatures& features, AlertState state) noexcept {
  // RED STUB: the tests are written first; this reads nothing yet.
  (void)seq;
  (void)features;
  (void)state;
  return shown_;
}

} // namespace po::core
