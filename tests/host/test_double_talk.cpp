// A siren in the cabin while the stereo plays (double talk). A filter that keeps adapting
// while the siren plays fits part of the siren with the song's samples and puts song back
// into the residual, so the residual loses the siren's shape; the louder the siren, the
// more song comes back. The gate must hold its taps while the residual shows a siren that
// the song does not explain, so the siren raises a warning within K = 8 blocks at every
// level, and the song alone raises none.
#include "check.hpp"
#include "signals.hpp"
#include "core/nlms.hpp"
#include "core/state.hpp"

#include <vector>

using namespace po::core;
using namespace po::test;

namespace {

constexpr std::size_t kOnset = 48;
constexpr std::size_t kBlocks = 110;

// A song: chords that change at random times and drum-like noise hits at random times.
std::vector<double> make_song(unsigned seed) {
  std::mt19937 rng(seed);
  std::vector<double> s(kBlocks * kBlockSamples);
  constexpr double roots[] = {196.0, 220.0, 247.0, 262.0, 294.0, 330.0};
  double root = roots[0];
  std::size_t next_change = 0;
  double hit = 0;
  double phases[4] = {0, 0, 0, 0};
  for (std::size_t n = 0; n < s.size(); ++n) {
    if (n >= next_change) {
      root = roots[rng() % 6];
      next_change = n + 3000 + rng() % 6000;
    }
    if (rng() % 2400 == 0) hit = 0.4;
    const double ratios[] = {1.0, 1.26, 1.5, 2.0};
    double v = 0;
    for (int k = 0; k < 4; ++k) {
      phases[k] += kTau * root * ratios[k] / kSampleRate;
      v += 0.05 * std::sin(phases[k]);
    }
    s[n] = v + hit * uniform(rng);
    hit *= 0.9985;
  }
  return s;
}

double rms(const std::vector<double>& x, std::size_t from, std::size_t to) {
  double e = 0;
  for (std::size_t n = from; n < to; ++n) e += x[n] * x[n];
  return std::sqrt(e / static_cast<double>(to - from));
}

// Blocks in which the gate held its taps (only a gate that has GateResult::holding counts).
[[maybe_unused]] std::size_t held_blocks = 0;
[[maybe_unused]] std::size_t cases_held = 0;  // siren cases in which the taps were held at all

template <typename R = GateResult>
constexpr bool gate_can_hold() {
  return requires(R r) { r.holding; };
}

template <typename G>
void count_hold(const G& g) {
  if constexpr (requires { g.holding; }) {
    held_blocks += g.holding;
  }
}

// First SIREN block, or -1. siren_db: siren to song, RMS over the siren's span; none: no siren.
long run(const std::vector<double>& song, Shape shape, double siren_db, bool siren) {
  constexpr std::size_t delay = 80;  // the MIXED path's 5 ms
  const std::size_t from = kOnset * kBlockSamples;
  std::vector<double> heard(song.size()), tone(song.size());
  for (std::size_t n = delay; n < song.size(); ++n) heard[n] = 0.8 * song[n - delay];
  if (siren) {
    Siren outside{shape, shape == Shape::HiLo ? 1.4 : 4.2, 650, 1450, 1.0};
    for (std::size_t n = from; n < song.size(); ++n) tone[n] = outside.next();
    const double song_rms = rms(heard, from, song.size());
    const double gain = song_rms * std::pow(10.0, siren_db / 20) / rms(tone, from, song.size());
    for (std::size_t n = from; n < song.size(); ++n) {
      tone[n] *= gain;
      CHECK(std::abs(heard[n] + tone[n]) < 1.0);
    }
    const double measured = 20 * std::log10(rms(tone, from, song.size()) / song_rms);
    CHECK(std::abs(measured - siren_db) < 0.001);
  }
  static ResidualGate gate;
  gate = ResidualGate{};
  AlertMemory alert;
  for (std::size_t k = 0; k < kBlocks; ++k) {
    auto mic = new_block(k);
    auto reference = new_block(k);
    for (std::size_t i = 0; i < kBlockSamples; ++i) {
      const std::size_t n = k * kBlockSamples + i;
      reference.samples[i] = pcm(song[n]);
      mic.samples[i] = pcm(heard[n] + tone[n]);
    }
    const auto g = gate.process(mic, &reference);
    if (siren && k >= kOnset) count_hold(g);
    alert = step(alert, &mic, mic.stamp_ns, {g.features.candidate, g.candidate_from_cabin, false, g.judged, g.removing});
    if (alert.state == AlertState::SIREN) return static_cast<long>(k);
  }
  return -1;
}

} // namespace

int main() {
  std::size_t misses = 0;
  for (const unsigned seed : {3u, 5u, 9u}) {
    const auto song = make_song(seed);
    CHECK(run(song, Shape::Sweep, 0, false) < 0);  // the song alone: no warning
    for (const Shape shape : {Shape::Sweep, Shape::HiLo}) {
      for (const double db : {10.0, 0.0, -6.0}) {
        const std::size_t held_before = held_blocks;
        const long first = run(song, shape, db, true);
        cases_held += held_blocks > held_before;
        const bool hit = first >= static_cast<long>(kOnset) && first <= static_cast<long>(kOnset + 8);
        std::printf("seed=%u shape=%s siren_db=%+.0f first_siren=%ld hit=%d\n", seed,
                    shape == Shape::Sweep ? "wail" : "hi-lo", db, first, hit);
        misses += !hit;
      }
    }
  }
  CHECK(misses == 0);
  if constexpr (gate_can_hold()) {
    std::printf("blocks with the taps held while a siren played: %zu, in %zu of 18 cases\n", held_blocks,
                cases_held);
    CHECK(cases_held == 18);  // every hit comes with the hold engaged, not by luck
  }
  return result();
}
