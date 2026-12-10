#include "core/nlms.hpp"

#include <algorithm>
#include <cmath>

namespace po::core {

Nlms::Nlms(NlmsConfig config) noexcept
    : taps_(std::clamp<std::size_t>(config.taps, 1, tuning::kMaxTaps)),
      step_(std::isfinite(config.step) ? std::clamp(config.step, 0.0, tuning::kMaxStep)
                                      : tuning::kDefaultStep) {}

void Nlms::subtract(const Samples& mic, const Block& reference, Samples& residual) noexcept {
  for (std::size_t i = 0; i < mic.size(); ++i) {
    const double sample = reference.samples[i] / kPcmFullScale;
    newest_ = newest_ == 0 ? taps_ - 1 : newest_ - 1;
    const double outgoing = history_[newest_];
    energy_ = std::max(0.0, energy_ + sample * sample - outgoing * outgoing);
    // Mirror the ring so the inner loops use one contiguous range of samples.
    history_[newest_] = sample;
    history_[newest_ + taps_] = sample;
    const double* delay_line = history_.data() + newest_;
    double estimate = 0;
    for (std::size_t tap = 0; tap < taps_; ++tap) {
      estimate += weights_[tap] * delay_line[tap];
    }
    const double error = mic[i] - estimate;
    residual[i] = error;
    const double change = step_ * error / (energy_ + tuning::kNlmsFloor);
    for (std::size_t tap = 0; tap < taps_; ++tap) {
      weights_[tap] += change * delay_line[tap];
    }
  }
}

void Nlms::reset() noexcept {
  weights_.fill(0);
  history_.fill(0);
  newest_ = 0;
  energy_ = 0;
}

const char* name(RefStatus ref) noexcept {
  switch (ref) {
    case RefStatus::OK: return "OK";
    case RefStatus::LOST: return "LOST";
    case RefStatus::NONE: return "NONE";
  }
  return "NONE";
}

ResidualGate::ResidualGate(bool expect_reference, NlmsConfig config) noexcept
    : expect_reference_(expect_reference), filter_(config) {}

GateResult ResidualGate::process(const Block& mic, const Block* reference) noexcept {
  GateResult result;
  Samples input;
  for (std::size_t i = 0; i < input.size(); ++i) {
    input[i] = mic.samples[i] / kPcmFullScale;
  }
  if (have_mic_ && mic.seq != mic_seq_ + 1) {
    raw_.reset();
    residual_.reset();
    filter_.reset();
  }
  if (!have_mic_) {
    last_paired_mic_ns_ = mic.stamp_ns;
  }
  have_mic_ = true;
  mic_seq_ = mic.seq;
  result.raw = raw_.process(input);
  result.features = result.raw;
  if (!expect_reference_) {
    return result;
  }

  const bool fresh = reference &&
      elapsed_ns(mic.stamp_ns, reference->stamp_ns) < kBlockPeriodNs &&
      elapsed_ns(reference->stamp_ns, mic.stamp_ns) < kBlockPeriodNs &&
      (!have_reference_ || (reference->seq != reference_seq_ &&
                            reference->stamp_ns > reference_stamp_ns_));
  if (!fresh) {
    if (missed_ == 0) {
      filter_.reset();
      residual_.reset();
    }
    missed_ = std::min(missed_ + 1, tuning::kRefGraceBlocks + 1);
    const bool lost = missed_ > tuning::kRefGraceBlocks ||
        elapsed_ns(mic.stamp_ns, last_paired_mic_ns_) > tuning::kRefGraceBlocks * kBlockPeriodNs;
    result.ref = lost ? RefStatus::LOST : RefStatus::OK;
    return result;
  }

  missed_ = 0;
  have_reference_ = true;
  reference_seq_ = reference->seq;
  reference_stamp_ns_ = reference->stamp_ns;
  last_paired_mic_ns_ = mic.stamp_ns;
  Samples residual;
  filter_.subtract(input, *reference, residual);
  result.ref = RefStatus::OK;
  result.residual = residual_.process(residual);
  result.features = result.residual;
  result.candidate_from_cabin = result.residual.candidate;
  return result;
}

} // namespace po::core
