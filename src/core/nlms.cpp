#include "core/nlms.hpp"

#include <algorithm>
#include <cmath>

namespace po::core {

static_assert(tuning::kRefRingSamples >= tuning::kDelayLags * tuning::kDelayHop + kBlockSamples + tuning::kMaxTaps,
              "the reference ring must hold the longest delay, one block and the taps");
static_assert(kBlockSamples % tuning::kDelayHop == 0);
static_assert(tuning::kDelayLags % tuning::kDelayLagsPerBlock == 0);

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
      const double change = step * error / (energy_ + static_cast<double>(taps_) * tuning::kNlmsFloorPower);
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

// ---- DelayFinder ---------------------------------------------------------------------------

void DelayFinder::add(const Samples& mic, const Block* reference) noexcept {
  using tuning::kDelayHop;
  for (std::size_t h = 0; h < kHops; ++h) {
    double m = 0;
    double r = 0;
    for (std::size_t j = 0; j < kDelayHop; ++j) {
      const std::size_t i = h * kDelayHop + j;
      m += std::abs(mic[i] - mic_last_);
      mic_last_ = mic[i];
      if (reference) {
        const double x = reference->samples[i] / kPcmFullScale;
        r += std::abs(x - ref_last_);
        ref_last_ = x;
      }
    }
    if (!reference) {
      ref_last_ = 0;
    }
    mic_[written_ % mic_.size()] = static_cast<float>(m);
    ref_[written_ % ref_.size()] = static_cast<float>(r);
    ++written_;
  }
  if (searching_) {
    search_step();
  } else if (++since_ >= tuning::kDelaySearchBlocks && written_ >= ref_.size()) {
    since_ = 0;
    // Copy the newest kDelayWindow microphone values and the kRefKeep reference values that
    // end at the same moment; reference value j of the copy is kDelayLags values earlier
    // than microphone value j.
    const std::size_t mic_start = written_ - mic_.size();
    const std::size_t ref_start = written_ - ref_.size();
    double sum = 0;
    for (std::size_t i = 0; i < mic_.size(); ++i) {
      mic_copy_[i] = mic_[(mic_start + i) % mic_.size()];
      sum += mic_copy_[i];
    }
    mic_mean_ = sum / mic_.size();
    double norm = 0;
    for (std::size_t i = 0; i < mic_.size(); ++i) {
      mic_copy_[i] = static_cast<float>(mic_copy_[i] - mic_mean_);
      norm += static_cast<double>(mic_copy_[i]) * mic_copy_[i];
    }
    mic_norm_ = norm;
    ref_sum_[0] = 0;
    ref_sq_[0] = 0;
    for (std::size_t j = 0; j < ref_.size(); ++j) {
      ref_copy_[j] = ref_[(ref_start + j) % ref_.size()];
      ref_sum_[j + 1] = ref_sum_[j] + ref_copy_[j];
      ref_sq_[j + 1] = ref_sq_[j] + static_cast<double>(ref_copy_[j]) * ref_copy_[j];
    }
    searching_ = true;
    next_lag_ = 0;
  }
}

void DelayFinder::search_step() noexcept {
  constexpr std::size_t window = tuning::kDelayWindow;
  constexpr std::size_t lags = tuning::kDelayLags;
  for (std::size_t n = 0; n < tuning::kDelayLagsPerBlock && next_lag_ < lags; ++n, ++next_lag_) {
    // Lag l pairs microphone value i with reference value i + lags - l of the copy.
    const std::size_t start = lags - next_lag_;
    double dot = 0;
    for (std::size_t i = 0; i < window; ++i) {
      dot += static_cast<double>(mic_copy_[i]) * ref_copy_[start + i];
    }
    const double s = ref_sum_[start + window] - ref_sum_[start];
    const double ref_var = (ref_sq_[start + window] - ref_sq_[start]) - s * s / window;
    const double denom = std::sqrt(std::max(0.0, mic_norm_) * std::max(0.0, ref_var));
    score_[next_lag_] = denom > 0 ? static_cast<float>(dot / denom) : 0.0f;
  }
  if (next_lag_ >= lags) {
    searching_ = false;
    finish();
  }
}

void DelayFinder::finish() noexcept {
  ++searches_;
  std::size_t best = 0;
  for (std::size_t l = 1; l < score_.size(); ++l) {
    if (score_[l] > score_[best]) best = l;
  }
  float away = -1;
  for (std::size_t l = 0; l < score_.size(); ++l) {
    const std::size_t gap = l > best ? l - best : best - l;
    if (gap > tuning::kDelayAwayHops) away = std::max(away, score_[l]);
  }
  const bool clear = score_[best] >= tuning::kDelayMinScore && score_[best] - away >= tuning::kDelayClearScore;
  if (!clear) {
    have_candidate_ = false;
    return;
  }
  const std::size_t gap = best > candidate_ ? best - candidate_ : candidate_ - best;
  if (have_candidate_ && gap <= tuning::kDelayAgreeHops) {
    lag_ = best * tuning::kDelayHop;
    locked_ = true;
  }
  candidate_ = best;
  have_candidate_ = true;
}

void DelayFinder::reset() noexcept {
  written_ = 0;
  mic_last_ = 0;
  ref_last_ = 0;
  searching_ = false;
  next_lag_ = 0;
  since_ = 0;
  have_candidate_ = false;
}

// ---- ResidualGate --------------------------------------------------------------------------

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

void ResidualGate::store_reference(const Block* reference) noexcept {
  for (std::size_t i = 0; i < kBlockSamples; ++i) {
    ring_[(ring_written_ + i) % ring_.size()] = reference ? reference->samples[i] : std::int16_t{0};
  }
  stored_[(ring_written_ / kBlockSamples) % stored_.size()] = reference != nullptr;
  ring_written_ += kBlockSamples;
}

// The block of reference that lines up with this microphone block: bulk_ samples before the
// newest block stored. False when any of it was never stored or was a missing block (then
// the block is judged on the raw microphone, not on zeros standing in for the song).
bool ResidualGate::aligned_reference(Block& out) const noexcept {
  if (ring_written_ < bulk_ + kBlockSamples) {
    return false;
  }
  const std::uint64_t end = ring_written_ - bulk_;
  const std::uint64_t first = (end - kBlockSamples) / kBlockSamples;
  const std::uint64_t last = (end - 1) / kBlockSamples;
  for (std::uint64_t b = first; b <= last; ++b) {
    if (!stored_[b % stored_.size()]) {
      return false;
    }
  }
  for (std::size_t i = 0; i < kBlockSamples; ++i) {
    out.samples[i] = ring_[(end - kBlockSamples + i) % ring_.size()];
  }
  return true;
}

GateResult ResidualGate::process(const Block& mic, const Block* reference) noexcept {
  GateResult result;
  Samples input;
  for (std::size_t i = 0; i < input.size(); ++i) {
    input[i] = mic.samples[i] / kPcmFullScale;
  }
  // The mic numbers only the blocks it wrote, so a block it missed shows as time, not as a
  // sequence gap: each whole block period missed (rounded, so jitter is not a gap) is stored
  // as a missing reference block, which keeps the ring in time with the microphone.
  constexpr std::size_t kRingBlocks = tuning::kRefRingSamples / kBlockSamples;
  const std::uint64_t periods = have_mic_
      ? (elapsed_ns(mic.stamp_ns, last_mic_ns_) + kBlockPeriodNs / 2) / kBlockPeriodNs
      : 1;
  const bool gap = have_mic_ && (mic.seq != mic_seq_ + 1 || periods > kRingBlocks);
  if (!gap && expect_reference_ && periods > 1) {
    for (std::uint64_t p = 1; p < periods; ++p) {
      store_reference(nullptr);
    }
    filter_.restart();
    residual_.reset();
    // The delay search's traces restart rather than take silence for the missed time (an edge
    // that is not in the song); the delay found so far stays.
    delay_.reset();
    removed_db_ = 0;  // what the filter removes is measured again after any break in its history
  }
  if (gap) {
    raw_.reset();
    residual_.reset();
    filter_.reset();
    // The time line of the stored reference no longer matches the microphone. The delay found
    // (the path from the stereo to the mic) stays; the traces it was found on start again.
    ring_.fill(0);
    stored_.fill(false);
    ring_written_ = 0;
    delay_.reset();
    hold_ = 0;
    removed_db_ = 0;
  }
  if (!have_mic_) {
    last_paired_mic_ns_ = mic.stamp_ns;
  }
  have_mic_ = true;
  mic_seq_ = mic.seq;
  last_mic_ns_ = mic.stamp_ns;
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
  // The stored reference keeps time with the microphone: a missing block is stored as silence.
  store_reference(fresh ? reference : nullptr);
  delay_.add(input, fresh ? reference : nullptr);
  if (!fresh) {
    if (missed_ == 0) {
      // The reference skipped samples: its history no longer lines up, but the taps (the
      // path from the stereo to the mic) are still right, so only the history restarts.
      filter_.restart();
      residual_.reset();
      removed_db_ = 0;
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

  // A song delay beyond the taps: feed the filter the reference that much later. A change
  // smaller than half the lead stays inside the taps and is left to them.
  if (delay_.locked()) {
    const std::size_t lag = delay_.lag();
    const std::size_t target = lag > tuning::kNlmsLead ? lag - tuning::kNlmsLead : 0;
    const std::size_t change = target > bulk_ ? target - bulk_ : bulk_ - target;
    if (change > tuning::kNlmsLead / 2) {
      bulk_ = target;
      filter_.reset();
      removed_db_ = 0;  // the filter starts over: what it removes is measured again
    }
  }
  result.aligned = bulk_ > 0;
  aligned_.seq = mic.seq;
  aligned_.stamp_ns = mic.stamp_ns;
  if (!aligned_reference(aligned_)) {
    // The song for this block is not in the ring (a missing block, or not stored yet):
    // judge the raw microphone, as for a lost reference. The filter's history and the
    // residual's pattern history restart (they would join across the hole), and the hold ages.
    filter_.restart();
    residual_.reset();
    removed_db_ = 0;
    if (hold_ > 0) {
      --hold_;
    }
    result.ref = RefStatus::OK;
    return result;
  }

  // Hold the taps while the residual shows a siren that the song does not explain: a
  // filter that keeps adapting fits part of the siren with the song's samples and puts song
  // back into the residual. A siren-like peak where the song itself has one is the song
  // leaking through, and the filter keeps learning it.
  filter_.predict(input, aligned_, ahead_);
  for (std::size_t i = 0; i < song_.size(); ++i) {
    song_[i] = aligned_.samples[i] / kPcmFullScale;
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
  // While held, adapt slowly, and not at all when the song is far quieter than what is left
  // (then the only thing to fit is the siren, with the song's few samples).
  double played = 0;
  double left = 0;
  double heard = 0;      // the microphone block
  double predicted = 0;  // the song the filter predicts in it
  double shared = 0;     // the two multiplied, sample by sample
  for (std::size_t i = 0; i < song_.size(); ++i) {
    played += song_[i] * song_[i];
    left += ahead_[i] * ahead_[i];
    const double p = input[i] - ahead_[i];
    heard += input[i] * input[i];
    predicted += p * p;
    shared += input[i] * p;
  }
  const double held = played * tuning::kHeldQuieter < left ? 0.0 : std::min(tuning::kHeldStep, filter_.step());
  Samples residual;
  filter_.subtract(input, aligned_, residual, result.holding ? held : filter_.step());
  if (!siren_seen && hold_ > 0) {
    --hold_;
  }
  result.ref = RefStatus::OK;
  result.residual = residual_.process(residual);
  result.features = result.residual;
  result.explained = result.residual.candidate && explained(result.residual);
  result.candidate_from_cabin = result.residual.candidate && !result.explained;
  // How much of the song the filter removes, on blocks where a song plays and the residual
  // shows no siren (a siren is not in the reference, so it would only lower the measure). The
  // measure starts over on a block with no song playing (nothing is being removed), and on a
  // block with no siren whose microphone signal does not follow the predicted song
  // (correlation at most tuning::kSongHeardCorrelation): the microphone does not hear the
  // song, because the speaker went quiet while the stereo still writes. The correlation does
  // not depend on how loud the prediction is, so it holds even after the filter has adapted
  // its prediction down toward a microphone without the song. Each block counts at most
  // twice the bar, so a few blocks that removed a lot cannot hold the measure up for long.
  // Not covered: siren-like blocks never update the measure, so while every block between
  // them still follows the predicted song (a tone at one of the song's own pitches) the
  // measure stays as it was; main's build raised there too (it had no measure at all).
  constexpr double kPlayingPower = 1e-6;  // tuning::kSongPlayingDbfs as a mean square
  static_assert(tuning::kSongPlayingDbfs == -60);
  // A filter that predicts nothing yet (all taps zero after a reset) gives no evidence.
  // A microphone far louder than the song it last showed (song_power_, tracked on blocks that
  // follow the prediction) is no evidence either: a loud sound (before a siren, say) hides a
  // song still playing under it, and the filter, adapting on that block, predicts wrongly for
  // a while after it. Unless the block still shows the song missing: with the song in it, the
  // microphone's share of the prediction (shared) is about the whole prediction, give or take
  // sqrt(heard * predicted / samples) for a sound that does not follow the song; with the song
  // gone it is about 0. A prediction far louder than the song last shown shows nothing.
  const bool follows = shared > tuning::kSongHeardCorrelation * std::sqrt(heard * predicted);
  const double expected = song_power_ > 0 ? song_power_ : predicted;
  const bool drowned = heard > tuning::kSongDrownedRatio * expected;
  const bool credible = song_power_ <= 0 || predicted <= tuning::kSongDrownedRatio * song_power_;
  const double spread = std::sqrt(heard * predicted / static_cast<double>(song_.size()));
  const bool missing = credible && shared < predicted - tuning::kSongAbsentSigmas * spread;
  const bool song_heard = predicted <= 0 || follows || (drowned && !missing);
  if (played / static_cast<double>(song_.size()) <= kPlayingPower || (!result.residual.candidate && !song_heard)) {
    // No song playing, or the microphone does not hear it: the song's level is learned again
    // too, since the next song (or the speaker coming back) can be louder or quieter.
    removed_db_ = 0;
    song_power_ = 0;
  } else if (!result.residual.candidate) {
    const double removed = std::min(result.raw.level_dbfs - result.residual.level_dbfs, 2 * tuning::kSongRemovedDb);
    removed_db_ += tuning::kSongRemovedAlpha * (removed - removed_db_);
    if (follows && predicted > 0) {
      song_power_ = song_power_ > 0 ? song_power_ + tuning::kSongRemovedAlpha * (predicted - song_power_) : predicted;
    }
  }
  result.removed_db = removed_db_;
  result.removing = removed_db_ >= tuning::kSongRemovedDb;
  return result;
}

} // namespace po::core
