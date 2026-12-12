#include "core/trend.hpp"

#include <algorithm>
#include <cmath>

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

Trend publishable(Trend trend, bool all_words) noexcept {
  if (all_words) return trend;
  switch (trend) {
    case Trend::CLOSER: return tuning::kTrendShowCloser ? trend : Trend::UNKNOWN;
    case Trend::PASSING: return tuning::kTrendShowPassing ? trend : Trend::UNKNOWN;
    case Trend::STEADY: return tuning::kTrendShowSteady ? trend : Trend::UNKNOWN;
    case Trend::UNKNOWN: return Trend::UNKNOWN;
  }
  return Trend::UNKNOWN;
}

TrendEstimator::TrendEstimator(TrendConfig config) noexcept : config_(config) {
  config_.window_blocks = std::clamp<std::size_t>(config_.window_blocks, 2, tuning::kTrendWindowBlocks);
  config_.min_samples = std::clamp<std::size_t>(config_.min_samples, 2, config_.window_blocks);
  config_.min_pairs = std::max<std::size_t>(config_.min_pairs, 1);
  config_.min_gap_blocks = std::max<std::size_t>(config_.min_gap_blocks, 1);
  log2_match_ = std::log2(1 + std::max(0.0, config_.pitch_match));
}

void TrendEstimator::reset() noexcept {
  next_ = 0;
  count_ = 0;
  shown_ = Trend::UNKNOWN;
  pending_ = Trend::UNKNOWN;
  pending_blocks_ = 0;
}

bool TrendEstimator::change_db(std::uint64_t seq, double& change) const noexcept {
  const auto inside = [&](const Sample& s) { return s.seq <= seq && seq - s.seq < config_.window_blocks; };
  std::size_t samples = 0;
  std::size_t pairs = 0;
  double sum_dl_dt = 0;
  double sum_dt_dt = 0;
  for (std::size_t i = 0; i < count_; ++i) {
    const Sample& a = samples_[i];
    if (!inside(a)) {
      continue;
    }
    ++samples;
    for (std::size_t j = i + 1; j < count_; ++j) {
      const Sample& b = samples_[j];
      if (!inside(b) || std::abs(a.log2_hz - b.log2_hz) > log2_match_) {
        continue;
      }
      const Sample& early = a.seq < b.seq ? a : b;
      const Sample& late = a.seq < b.seq ? b : a;
      const auto gap = late.seq - early.seq;
      if (gap < config_.min_gap_blocks) {
        continue;
      }
      const double dt = static_cast<double>(gap);
      sum_dl_dt += (late.level - early.level) * dt;
      sum_dt_dt += dt * dt;
      ++pairs;
    }
  }
  if (samples < config_.min_samples || pairs < config_.min_pairs || sum_dt_dt <= 0) {
    return false;
  }
  change = sum_dl_dt / sum_dt_dt * static_cast<double>(config_.window_blocks - 1);
  return true;
}

Trend TrendEstimator::update(std::uint64_t seq, const SirenFeatures& features, AlertState state) noexcept {
  if (features.candidate && features.band_dbfs > tuning::kLevelFloorDbfs && features.peak_hz > 0) {
    samples_[next_] = {seq, features.band_dbfs, std::log2(features.peak_hz)};
    next_ = (next_ + 1) % samples_.size();
    count_ = std::min(count_ + 1, samples_.size());
  }
  if (state != AlertState::SIREN && state != AlertState::CLEARING) {
    shown_ = Trend::UNKNOWN;
    pending_ = Trend::UNKNOWN;
    pending_blocks_ = 0;
    return shown_;
  }
  double change = 0;
  if (!change_db(seq, change)) {
    pending_blocks_ = 0;  // too few siren blocks: no new word, the last one stays
    return shown_;
  }
  Trend seen;
  if (change >= config_.enter_db) {
    seen = Trend::CLOSER;
  } else if (change <= -config_.enter_db) {
    seen = Trend::PASSING;
  } else if (change > -config_.steady_db && change < config_.steady_db) {
    seen = Trend::STEADY;
  } else {
    pending_blocks_ = 0;  // between the two bars: keep the word shown
    return shown_;
  }
  if (seen == shown_) {
    pending_blocks_ = 0;
    return shown_;
  }
  if (seen != pending_) {
    pending_ = seen;
    pending_blocks_ = 0;
  }
  if (++pending_blocks_ >= config_.dwell_blocks) {
    shown_ = seen;
    pending_blocks_ = 0;
  }
  return shown_;
}

} // namespace po::core
