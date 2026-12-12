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

// The alert for one signal through the gate (no stereo) and the state rule. `veto` false drops
// the steady-tone flag, as the rule before it did: the control that the signal is siren-like.
struct Run {
  std::size_t first_alert = 0;  // 0: never raised
  std::size_t candidates = 0;
  std::size_t steady = 0;
};

template <typename Signal>
Run run_alert(Signal&& next, std::size_t blocks, bool veto) {
  ResidualGate gate(false);
  AlertMemory alert;
  Run out;
  for (std::size_t seq = 0; seq < blocks; ++seq) {
    auto mic = new_block(seq);
    for (std::size_t i = 0; i < kBlockSamples; ++i) {
      mic.samples[i] = pcm(next(seq * kBlockSamples + i));
    }
    const auto f = gate.process(mic, nullptr).features;
    AlertInput in{f.candidate};
    in.steady_tone = veto && f.steady_tone;
    alert = step(alert, &mic, mic.stamp_ns, in);
    out.candidates += f.candidate;
    out.steady += f.steady_tone;
    if (alert.state == AlertState::SIREN && out.first_alert == 0) {
      out.first_alert = seq;
    }
  }
  return out;
}

// A reversing beeper: one clean 1046.5 Hz line with no harmonics, on for about 9.3 blocks and
// off for about 6.6, its edges inside blocks (as a real one's are), and a continuous one. The
// rule before this one raised on both; now neither raises, while the line stays a candidate.
void reject_steady_beeper() {
  for (const bool continuous : {false, true}) {
    std::mt19937 rng(77);
    const auto beeper = [&](std::size_t tick) {
      const double t = static_cast<double>(tick) / kSampleRate;
      const double cycle = 0.6 + 0.425;  // seconds on, plus seconds off
      const bool on = t >= 0.3 && (continuous || std::fmod(t - 0.3, cycle) < 0.6);
      return (on ? 0.25 * std::sin(kTau * 1046.5 * t) : 0.0) + 0.0005 * uniform(rng);
    };
    const Run with = run_alert(beeper, 200, true);
    CHECK(with.candidates > 100);
    CHECK(with.steady > 0);
    CHECK(with.first_alert == 0);
    rng.seed(77);
    const Run without = run_alert(beeper, 200, false);
    CHECK(without.first_alert > 0);
  }
}

// Sirens with no harmonics at all, in silence (the hardest case for the rule): a wail and a
// yelp sweep, so the rule never holds them; a pure hi-lo dwells on one clean tone, so the rule
// holds it until its first step, and it is raised on that step. The rule costs that wait, and
// only for a siren that is one clean line with nothing else in the band.
void pure_sirens_still_raise() {
  constexpr std::size_t onset = 12;
  const auto pure = [](Siren signal) {
    signal.harmonic = 0;
    return [signal, start = onset * kBlockSamples](std::size_t tick) mutable {
      return tick >= start ? signal.next() : 0.0;
    };
  };
  for (const double phase : {0.0, 0.18, 0.47, 0.70}) {
    for (const Siren& s : {Siren{Shape::Sweep, 4.5, 610, 1480, 0.20, phase},
                          Siren{Shape::Sweep, 0.25, 620, 1480, 0.20, phase}}) {
      const Run with = run_alert(pure(s), onset + 60, true);
      const Run without = run_alert(pure(s), onset + 60, false);
      CHECK(with.first_alert >= onset && with.first_alert < onset + 8);
      CHECK(with.first_alert == without.first_alert);
    }
    const Siren hilo{Shape::HiLo, 1.0, 730, 1250, 0.20, phase};
    const Run with = run_alert(pure(hilo), onset + 60, true);
    const Run without = run_alert(pure(hilo), onset + 60, false);
    // The tone steps every half period; the first step at or after the old rule's raise is
    // where the held raise must come (one block of slack for a step near a block edge).
    const double frac = hilo.start_cycles - std::floor(hilo.start_cycles);
    double step_s = ((frac < 0.5 ? 0.5 : 1.0) - frac) * hilo.period;
    auto block_of = [](double s) { return onset + static_cast<std::size_t>(s * kSampleRate / kBlockSamples); };
    while (block_of(step_s) < without.first_alert) {
      step_s += hilo.period / 2;
    }
    CHECK(without.first_alert >= onset && without.first_alert < onset + 8);
    CHECK(with.first_alert >= without.first_alert);
    CHECK(with.first_alert <= block_of(step_s) + 1);
    if (with.first_alert > block_of(step_s) + 1) {
      std::fprintf(stderr, "pure hi-lo phase=%.2f with=%zu without=%zu step=%zu\n", phase, with.first_alert,
                   without.first_alert, block_of(step_s));
    }
  }
}

int main() {
  reject_steady_beeper();
  pure_sirens_still_raise();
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
