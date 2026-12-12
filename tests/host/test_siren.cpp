#include "check.hpp"
#include "signals.hpp"
#include "core/nlms.hpp"
#include "core/state.hpp"

using namespace po::core;
using namespace po::test;

void detect(Siren signal, Pattern expected, unsigned seed) {
  constexpr std::size_t onset = 12;
  std::mt19937 rng(seed);
  ResidualGate gate(false);
  AlertMemory alert;
  std::size_t first_alert = 0;
  bool saw_pattern = false;
  bool saw_harmonic = false;
  // Match the RMS of the sinusoid plus its second harmonic to the uniform noise RMS.
  const double noise_gain = signal.amplitude * std::sqrt(1.5 * (1 + 0.22 * 0.22));
  double siren_energy = 0;
  double noise_energy = 0;
  for (std::size_t seq = 0; seq < onset + 120; ++seq) {
    auto mic = new_block(seq);
    for (auto& sample : mic.samples) {
      const double siren = seq >= onset ? signal.next() : 0;
      const double noise = noise_gain * uniform(rng);
      sample = pcm(siren + noise);
      if (seq >= onset) {
        siren_energy += siren * siren;
        noise_energy += noise * noise;
      }
    }
    const auto result = gate.process(mic, nullptr);
    const auto features = result.features;
    alert = step(alert, &mic, mic.stamp_ns, {features.candidate});
    CHECK(features.score >= 0 && features.score <= 1);
    if (features.candidate) {
      CHECK(features.peak_hz >= tuning::kBandLowHz && features.peak_hz <= tuning::kBandHighHz);
    }
    if (alert.state == AlertState::SIREN && first_alert == 0) {
      first_alert = seq;
    }
    saw_pattern = saw_pattern || features.pattern == expected;
    saw_harmonic = saw_harmonic || (features.harmonic && features.candidate);
  }
  if (first_alert < onset || first_alert >= onset + 8 || !saw_pattern) {
    std::fprintf(stderr, "%s period=%.2f phase=%.2f first=%zu pattern=%d\n",
                 name(expected), signal.period, signal.start_cycles, first_alert, saw_pattern);
  }
  CHECK(first_alert >= onset && first_alert < onset + 8);
  CHECK(saw_pattern);
  CHECK(saw_harmonic);
  CHECK(std::abs(10 * std::log10(siren_energy / noise_energy)) <= 0.15);
}

void reject_non_sirens() {
  for (int signal = 0; signal < 3; ++signal) {
    std::mt19937 rng(1903);
    ResidualGate gate(false);
    AlertMemory alert;
    for (std::uint64_t seq = 0; seq < 150; ++seq) {
      auto mic = new_block(seq);
      for (std::size_t i = 0; i < kBlockSamples; ++i) {
        if (signal == 0) {
          mic.samples[i] = pcm(0.6 * chord(seq * kBlockSamples + i));
        } else if (signal == 1) {
          mic.samples[i] = pcm(0.24 * uniform(rng));
        }
      }
      const auto result = gate.process(mic, nullptr);
      alert = step(alert, &mic, mic.stamp_ns, {result.features.candidate});
      CHECK(alert.state != AlertState::SIREN);
      CHECK(alert.state != AlertState::CLEARING);
    }
    CHECK(alert.state == (signal == 2 ? AlertState::NO_SOUND : AlertState::LISTENING));
  }
}

int main() {
  for (const double phase : {0.0, 0.18, 0.47, 0.70}) {
    for (const double period : {3.0, 4.5, 6.0}) {
      detect({Shape::Sweep, period, 610, 1480, 0.20, phase}, Pattern::WAIL, 70);
    }
    for (const double period : {0.15, 0.25, 0.40}) {
      detect({Shape::Sweep, period, 620, 1480, 0.20, phase}, Pattern::YELP, 71);
    }
    for (const double period : {1.0, 1.5, 2.0}) {
      detect({Shape::HiLo, period, 730, 1250, 0.20, phase}, Pattern::HI_LO, 72);
    }
  }
  reject_non_sirens();
  return result();
}
