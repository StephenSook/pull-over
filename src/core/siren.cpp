#include "core/siren.hpp"

#include <algorithm>
#include <cmath>

namespace po::core {
namespace {

using namespace tuning;

struct Band {
  double peak_hz = 0;
  double peak_fraction = 0;
  double peak_energy = 0;
  double band_fraction = 0;
  double effective_bins = 0;
  bool harmonic = false;
};

template <std::size_t Size>
Band measure(const std::array<std::complex<double>, Size>& spectrum, bool check_harmonic) noexcept {
  constexpr double bin_hz = static_cast<double>(kSampleRate) / (2 * (Size - 1));
  constexpr auto low = static_cast<std::size_t>(kBandLowHz / bin_hz);
  constexpr auto high = static_cast<std::size_t>(kBandHighHz / bin_hz);
  std::array<double, Size> power;
  for (std::size_t i = 0; i < Size; ++i) {
    power[i] = std::norm(spectrum[i]);
  }
  double band = 0;
  double sum_squared = 0;
  double total = 0;
  std::size_t peak = low;
  for (std::size_t i = 0; i < Size; ++i) {
    // DC and Nyquist have no negative-frequency partner.
    total += (i == 0 || i == Size - 1) ? power[i] * 0.5 : power[i];
    if (i >= low && i <= high) {
      band += power[i];
      sum_squared += power[i] * power[i];
      if (power[i] > power[peak]) {
        peak = i;
      }
    }
  }
  if (band <= 0) {
    return {};
  }
  Band result;
  const double left = std::abs(spectrum[peak - 1]);
  const double center = std::abs(spectrum[peak]);
  const double right = std::abs(spectrum[peak + 1]);
  const double curvature = 2 * center - left - right;
  const double offset = curvature > 0 ? std::clamp(0.5 * (right - left) / curvature, -0.5, 0.5) : 0;
  result.peak_hz = (peak + offset) * bin_hz;
  for (std::size_t i = std::max(low, peak - kPeakRadiusBins);
       i <= std::min(high, peak + kPeakRadiusBins); ++i) {
    result.peak_energy += power[i];
  }
  result.peak_fraction = result.peak_energy / band;
  result.band_fraction = band / total;
  result.effective_bins = sum_squared > 0 ? band * band / sum_squared : 0;
  if (check_harmonic) {
    const auto start = static_cast<std::size_t>(std::ceil((2 * result.peak_hz - kHarmonicRadiusHz) / bin_hz));
    const auto end = static_cast<std::size_t>((2 * result.peak_hz + kHarmonicRadiusHz) / bin_hz);
    double harmonic_energy = 0;
    for (std::size_t i = start; i <= end; ++i) {
      harmonic_energy += power[i];
    }
    result.harmonic = harmonic_energy >= kMinHarmonicRatio * result.peak_energy;
  }
  return result;
}

} // namespace

const char* name(Pattern pattern) noexcept {
  switch (pattern) {
    case Pattern::NONE: return "NONE";
    case Pattern::WAIL: return "WAIL";
    case Pattern::YELP: return "YELP";
    case Pattern::HI_LO: return "HI_LO";
  }
  return "NONE";
}

SirenFeatures SirenDetector::process(const Samples& input) noexcept {
  Observation seen;
  SirenFeatures features = examine(input, seen);
  history_[next_] = seen;
  next_ = (next_ + 1) % history_.size();
  count_ = std::min(count_ + 1, history_.size());
  if (features.candidate) {
    features.pattern = pattern();
    features.steady_tone = steady_tone();
  }
  return features;
}

SirenFeatures SirenDetector::peek(const Samples& input) noexcept {
  Observation seen;
  return examine(input, seen);
}

SirenFeatures SirenDetector::examine(const Samples& input, Observation& seen) noexcept {
  SirenFeatures features;
  double energy = 0;
  for (const double sample : input) {
    energy += sample * sample;
  }
  if (energy > 0) {
    features.level_dbfs = std::max(kLevelFloorDbfs, 10 * std::log10(energy / input.size()));
  }

  bool tonal = false;
  bool split = false;
  bool fast = false;
  bool plain = false;
  if (features.level_dbfs >= kMinLevelDbfs) {
    RealFft::Spectrum spectrum;
    fft_.transform(input, spectrum);
    const auto band = measure(spectrum, true);
    features.peak_hz = band.peak_hz;
    features.peak_to_band = band.peak_fraction;
    features.harmonic = band.harmonic;
    const bool in_band = band.band_fraction >= kMinBandFraction &&
                         band.peak_hz >= kBandLowHz && band.peak_hz <= kBandHighHz;
    tonal = in_band && band.peak_fraction >= kMinPeakFraction;
    plain = tonal && !band.harmonic && band.peak_fraction >= kPlainPeakFraction &&
            band.effective_bins <= kPlainMaxBins && band.band_fraction >= kPlainBandFraction;
    double sweep_confidence = 0;
    if (in_band && band.effective_bins >= kYelpBroadBins) {
      constexpr auto size = RealFft::kSliceSamples;
      std::array<double, kSweepSlices> peaks{};
      double weakest_fraction = 1;
      for (std::size_t i = 0; i < peaks.size(); ++i) {
        RealFft::SliceSpectrum slice;
        fft_.transform_slice(std::span<const double, size>(input.data() + i * size, size), slice);
        const auto part = measure(slice, false);
        peaks[i] = part.peak_hz;
        weakest_fraction = std::min(weakest_fraction, part.peak_fraction);
        if (part.band_fraction < kMinBandFraction) {
          weakest_fraction = 0;
        }
      }
      const auto [low, high] = std::minmax_element(peaks.begin(), peaks.end());
      if (weakest_fraction >= kMinSliceFraction && *high - *low >= kYelpSpanHz) {
        std::size_t moving = 0;
        for (std::size_t i = 1; i < peaks.size(); ++i) {
          moving += std::abs(peaks[i] - peaks[i - 1]) >= kSliceStepHz;
        }
        fast = moving >= kYelpSteps;
        // One jump in a broad block can be a hi-lo boundary between two clear tones.
        split = moving == 1;
        if (fast || split) {
          sweep_confidence = weakest_fraction;
        }
      }
    }
    features.candidate = tonal || fast || split;
    if (in_band) {
      const double confidence = std::max(band.peak_fraction, sweep_confidence);
      features.score = std::clamp(confidence + (features.harmonic ? kHarmonicBonus : 0), 0.0, 1.0);
    }
  }

  seen = {features.peak_hz, tonal, fast, plain, features.candidate};
  return features;
}

void SirenDetector::reset() noexcept {
  next_ = 0;
  count_ = 0;
}

const SirenDetector::Observation& SirenDetector::recent(std::size_t age) const noexcept {
  return history_[(next_ + history_.size() - 1 - age) % history_.size()];
}

Pattern SirenDetector::pattern() const noexcept {
  if (hi_lo()) {
    return Pattern::HI_LO;
  }
  for (std::size_t age = 0; age < std::min(count_, kYelpRecentBlocks); ++age) {
    if (recent(age).fast) {
      return Pattern::YELP;
    }
  }
  return wail() ? Pattern::WAIL : Pattern::NONE;
}

bool SirenDetector::hi_lo() const noexcept {
  if (!recent(0).tonal) {
    return false;
  }
  const double current = recent(0).peak_hz;
  std::size_t age = 1;
  while (age < count_ && recent(age).tonal &&
         std::abs(recent(age).peak_hz - current) <= kHiLoToleranceHz) {
    ++age;
  }
  if (age < kHiLoConfirm || age > kHiLoMaxDwell) {
    return false;
  }
  if (age < count_ && !recent(age).tonal) {
    ++age; // Allow the mixed transition block.
  }
  if (age >= count_ || !recent(age).tonal ||
      std::abs(recent(age).peak_hz - current) < kHiLoSeparationHz) {
    return false;
  }
  const auto start = age;
  const double previous = recent(age).peak_hz;
  while (age < count_ && recent(age).tonal &&
         std::abs(recent(age).peak_hz - previous) <= kHiLoToleranceHz) {
    ++age;
  }
  return age - start >= kHiLoMinDwell && age - start <= kHiLoMaxDwell;
}

bool SirenDetector::wail() const noexcept {
  if (count_ < kWailTrendBlocks || !recent(0).tonal) {
    return false;
  }
  const double move = recent(kWailTrendBlocks - 1).peak_hz - recent(0).peak_hz;
  if (std::abs(move) < kWailTrendHz) {
    return false;
  }
  double direction = move > 0 ? 1 : -1;
  std::size_t extreme = 0;
  std::size_t latest_turn = 0;
  for (std::size_t age = 1; age < count_; ++age) {
    const double peak = recent(age).peak_hz;
    if (!recent(age).tonal || std::abs(peak - recent(age - 1).peak_hz) > kWailStepHz) {
      return age >= kWailTrendBlocks;
    }
    const double distance = direction * (peak - recent(extreme).peak_hz);
    if (distance >= 0) {
      extreme = age;
    } else if (-distance >= kWailTurnHz) {
      if (latest_turn != 0) {
        const auto half_cycle = extreme - latest_turn;
        return half_cycle >= kWailHalfMinBlocks && half_cycle <= kWailHalfMaxBlocks;
      }
      latest_turn = extreme;
      direction = -direction;
      extreme = age;
    }
  }
  return true;
}

// The blocks a raise counts (the newest tuning::kRaiseWindowBlocks) hold one steady plain
// line, as from a reversing beeper: at least kPlainRunBlocks plain blocks within
// kPlainToleranceHz of the newest plain block's pitch, and every other siren-like block among
// them (a beep's first or last block, cut by the block edge, or one under a burst of song) a
// tone within kPlainEdgeHz of that pitch. A siren that steps to its next tone, or sweeps,
// puts a block off the line and ends this at once.
bool SirenDetector::steady_tone() const noexcept {
  if (!recent(0).tonal) {
    return false;
  }
  const std::size_t window = std::min(count_, kRaiseWindowBlocks);
  double line = 0;
  bool have_line = false;
  std::size_t plain = 0;
  for (std::size_t age = 0; age < window; ++age) {
    const Observation& seen = recent(age);
    if (!seen.candidate) {
      continue;  // a gap or a dropout: no evidence either way
    }
    if (!seen.tonal || seen.fast) {
      return false;
    }
    if (seen.plain && !have_line) {
      line = seen.peak_hz;
      have_line = true;
    }
  }
  if (!have_line) {
    return false;
  }
  for (std::size_t age = 0; age < window; ++age) {
    const Observation& seen = recent(age);
    if (!seen.candidate) {
      continue;
    }
    const double off = std::abs(seen.peak_hz - line);
    if (off > (seen.plain ? kPlainToleranceHz : kPlainEdgeHz)) {
      return false;
    }
    plain += seen.plain;
  }
  return plain >= kPlainRunBlocks;
}

} // namespace po::core
