#include "core/nlms.hpp"

#include <algorithm>
#include <cmath>

namespace po::core {

Nlms::Nlms(NlmsConfig config) noexcept
    : taps_(std::clamp<std::size_t>(config.taps, 1, tuning::kMaxTaps)),
      step_(std::isfinite(config.step) ? std::clamp(config.step, 0.0, tuning::kMaxStep)
                                      : tuning::kDefaultStep) {}

void Nlms::subtract(const Samples& mic, const Block& reference, Samples& residual) noexcept {
  subtract(mic, reference, residual, step_);
}

void Nlms::subtract(const Samples& mic, const Block& reference, Samples& residual, double step) noexcept {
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
    if (step > 0) {
      const double change = step * error / (energy_ + tuning::kNlmsFloor);
      for (std::size_t tap = 0; tap < taps_; ++tap) {
        weights_[tap] += change * delay_line[tap];
      }
    }
  }
}

void Nlms::predict(const Samples& mic, const Block& reference, Samples& residual) const noexcept {
  // Tap t of sample i reads the block's own sample i - t, or for t > i the history from
  // before the block: history_[newest_ + (t - i - 1)] (the mirrored ring, newest first).
  for (std::size_t i = 0; i < mic.size(); ++i) {
    double estimate = 0;
    const std::size_t own = std::min(i + 1, taps_);
    for (std::size_t tap = 0; tap < own; ++tap) {
      estimate += weights_[tap] * (reference.samples[i - tap] / kPcmFullScale);
    }
    for (std::size_t tap = own; tap < taps_; ++tap) {
      estimate += weights_[tap] * history_[newest_ + tap - i - 1];
    }
    residual[i] = mic[i] - estimate;
  }
}

void Nlms::reset() noexcept {
  weights_.fill(0);
  restart();
}

void Nlms::restart() noexcept {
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
    hold_ = 0;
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
      // The reference skipped samples: its history no longer lines up, but the taps (the
      // path from the stereo to the mic) are still right, so only the history restarts.
      filter_.restart();
      residual_.reset();
    }
    missed_ = std::min(missed_ + 1, tuning::kRefGraceBlocks + 1);
    const bool lost = missed_ > tuning::kRefGraceBlocks ||
        elapsed_ns(mic.stamp_ns, last_paired_mic_ns_) > tuning::kRefGraceBlocks * kBlockPeriodNs;
    result.ref = lost ? RefStatus::LOST : RefStatus::OK;
    result.judged = lost;  // within the grace the block waits; once LOST the raw mic decides
    return result;
  }

  missed_ = 0;
  have_reference_ = true;
  reference_seq_ = reference->seq;
  reference_stamp_ns_ = reference->stamp_ns;
  last_paired_mic_ns_ = mic.stamp_ns;

  // Hold the taps while the residual shows a siren that the song does not explain: a
  // filter that keeps adapting fits part of the siren with the song's samples and puts song
  // back into the residual. A siren-like peak where the song itself has one is the song
  // leaking through, and the filter keeps learning it.
  filter_.predict(input, *reference, ahead_);
  for (std::size_t i = 0; i < song_.size(); ++i) {
    song_[i] = reference->samples[i] / kPcmFullScale;
  }
  const SirenFeatures in_song = peek_.peek(song_);
  const auto explained = [&in_song](const SirenFeatures& f) {
    return in_song.candidate && std::abs(f.peak_hz - in_song.peak_hz) <= tuning::kExplainedHz;
  };
  const SirenFeatures seen = peek_.peek(ahead_);
  const bool siren_seen = seen.candidate && !explained(seen);
  if (siren_seen) {
    hold_ = tuning::kTapHoldBlocks;
  }
  result.holding = hold_ > 0;
  Samples residual;
  filter_.subtract(input, *reference, residual, result.holding ? tuning::kHeldStep : filter_.step());
  if (!siren_seen && hold_ > 0) {
    --hold_;
  }
  result.ref = RefStatus::OK;
  result.residual = residual_.process(residual);
  result.features = result.residual;
  result.explained = result.residual.candidate && explained(result.residual);
  result.candidate_from_cabin = result.residual.candidate && !result.explained;
  return result;
}

} // namespace po::core
