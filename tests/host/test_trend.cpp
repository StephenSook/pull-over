// The trend (src/core/trend.hpp): closer, passing, steady or unknown, from the siren band's
// level while a warning is up. Every signal here is a SYNTHETIC unit-test fixture (a level
// ramp or a generated siren whose amplitude is ramped), never evidence of how well the trend
// reads a real vehicle: that is the counted runs of docs/PREREG-AMENDMENT-2026-12-12-trend.md.
//
// 1. words(): the protocol's four words, and which of them may be published.
// 2. ramps(): a rising level reads closer, a falling one passing, a flat one steady.
// 3. gated(): outside SIREN and CLEARING it is unknown, and a new warning starts from unknown.
// 4. thin(): with too few siren blocks in the window there is no word; non-siren blocks are
//    not read however loud.
// 5. pitch(): a wail whose level follows its pitch reads steady; on a real rise, closer.
// 6. no_flicker(): a level that wobbles around a flat line never changes the word more than
//    once per dwell.
// 7. observer(): a generated siren that gets louder then quieter, through the real gate and
//    step(). The state of every block is the same with the trend running and without it; a
//    planted leak (the trend fed back into step's input) changes it, so the comparison can
//    fail. The trend reads closer while louder and passing while quieter.
#include "check.hpp"
#include "signals.hpp"
#include "core/nlms.hpp"
#include "core/state.hpp"
#include "core/trend.hpp"

#include <cmath>
#include <cstring>
#include <random>
#include <vector>

using namespace po::core;
using namespace po::test;

namespace {

SirenFeatures siren_block(double band_dbfs, bool candidate = true, double peak_hz = 1000) {
  SirenFeatures f;
  f.candidate = candidate;
  f.band_dbfs = band_dbfs;
  f.level_dbfs = band_dbfs;
  f.peak_hz = peak_hz;
  return f;
}

// Feeds `blocks` blocks whose level moves by `db_per_block`, all in `state`; returns the words.
std::vector<Trend> feed(TrendEstimator& trend, std::uint64_t& seq, std::size_t blocks, double start_db,
                        double db_per_block, AlertState state = AlertState::SIREN) {
  std::vector<Trend> out;
  for (std::size_t i = 0; i < blocks; ++i) {
    out.push_back(trend.update(seq++, siren_block(start_db + db_per_block * static_cast<double>(i)), state));
  }
  return out;
}

void words() {
  CHECK(std::strcmp(name(Trend::UNKNOWN), "unknown") == 0);
  CHECK(std::strcmp(name(Trend::CLOSER), "closer") == 0);
  CHECK(std::strcmp(name(Trend::PASSING), "passing") == 0);
  CHECK(std::strcmp(name(Trend::STEADY), "steady") == 0);
  // A measurement run publishes every word; otherwise only the words tuning lets be shown.
  for (const Trend t : {Trend::UNKNOWN, Trend::CLOSER, Trend::PASSING, Trend::STEADY}) {
    CHECK(publishable(t, true) == t);
  }
  CHECK(publishable(Trend::UNKNOWN, false) == Trend::UNKNOWN);
  CHECK(publishable(Trend::CLOSER, false) == (tuning::kTrendShowCloser ? Trend::CLOSER : Trend::UNKNOWN));
  CHECK(publishable(Trend::PASSING, false) == (tuning::kTrendShowPassing ? Trend::PASSING : Trend::UNKNOWN));
  CHECK(publishable(Trend::STEADY, false) == (tuning::kTrendShowSteady ? Trend::STEADY : Trend::UNKNOWN));
  CHECK(any_trend_shown() ==
        (tuning::kTrendShowCloser || tuning::kTrendShowPassing || tuning::kTrendShowSteady));
}

void ramps() {
  // 0.2 dB a block is 12.6 dB over the 64-block window: well past the 3 dB bar.
  {
    TrendEstimator trend;
    std::uint64_t seq = 100;
    const auto out = feed(trend, seq, 60, -40, 0.2);
    CHECK(out.front() == Trend::UNKNOWN);
    CHECK(out.back() == Trend::CLOSER);
  }
  {
    TrendEstimator trend;
    std::uint64_t seq = 100;
    const auto out = feed(trend, seq, 60, -20, -0.2);
    CHECK(out.back() == Trend::PASSING);
  }
  {
    TrendEstimator trend;
    std::uint64_t seq = 100;
    const auto out = feed(trend, seq, 60, -25, 0.0);
    CHECK(out.back() == Trend::STEADY);
  }
  {
    // Between the bars (2 dB over the window): no word yet, so still unknown.
    TrendEstimator trend;
    std::uint64_t seq = 100;
    const auto out = feed(trend, seq, 80, -25, 2.0 / (tuning::kTrendWindowBlocks - 1));
    CHECK(out.back() == Trend::UNKNOWN);
  }
  {
    // Closer, then the vehicle passes: the word turns to passing within the window plus dwell.
    TrendEstimator trend;
    std::uint64_t seq = 100;
    feed(trend, seq, 60, -40, 0.25);
    CHECK(trend.current() == Trend::CLOSER);
    constexpr auto deadline = tuning::kTrendWindowBlocks + tuning::kTrendDwellBlocks;
    const auto out = feed(trend, seq, deadline + 1, -25, -0.25);
    CHECK(out.size() > deadline);
    std::size_t first_passing = out.size();
    for (std::size_t i = 0; i < out.size(); ++i) {
      if (out[i] == Trend::PASSING) {
        first_passing = i;
        break;
      }
    }
    CHECK(first_passing < deadline);
    CHECK(out.back() == Trend::PASSING);
  }
}

void gated() {
  TrendEstimator trend;
  std::uint64_t seq = 0;
  // A rising siren while LISTENING (before the raise): read, but no word shown.
  const auto before = feed(trend, seq, 40, -40, 0.2, AlertState::LISTENING);
  for (const Trend t : before) {
    CHECK(t == Trend::UNKNOWN);
  }
  // Raised: the blocks read before the raise count, so the word comes after the dwell.
  const auto during = feed(trend, seq, tuning::kTrendDwellBlocks, -32, 0.2);
  CHECK(during.back() == Trend::CLOSER);
  // CLEARING keeps the trend.
  CHECK(trend.update(seq++, siren_block(-30), AlertState::CLEARING) == Trend::CLOSER);
  // Back to LISTENING: unknown at once; HELD and NO_SOUND too.
  CHECK(trend.update(seq++, siren_block(-30), AlertState::LISTENING) == Trend::UNKNOWN);
  CHECK(trend.update(seq++, siren_block(-30), AlertState::HELD) == Trend::UNKNOWN);
  CHECK(trend.update(seq++, siren_block(-30), AlertState::NO_SOUND) == Trend::UNKNOWN);
  // A new warning starts from unknown and needs the dwell again.
  CHECK(trend.update(seq++, siren_block(-29), AlertState::SIREN) == Trend::UNKNOWN);
  // reset(): nothing remembered.
  trend.reset();
  CHECK(trend.current() == Trend::UNKNOWN);
  const auto after = feed(trend, seq, tuning::kTrendMinSamples - 1, -40, 0.3);
  CHECK(after.back() == Trend::UNKNOWN);
}

void thin() {
  TrendEstimator trend;
  std::uint64_t seq = 0;
  // Only every fifth block is a siren block: 13 of 64 in the window, under the 16 needed.
  for (std::size_t i = 0; i < 120; ++i) {
    const bool siren = i % 5 == 0;
    CHECK(trend.update(seq++, siren_block(-40 + 0.3 * static_cast<double>(i), siren), AlertState::SIREN) ==
          Trend::UNKNOWN);
  }
  // Loud non-siren blocks among a flat siren are not read: still steady.
  TrendEstimator steady;
  seq = 0;
  for (std::size_t i = 0; i < 120; ++i) {
    const bool siren = i % 2 == 0;
    steady.update(seq++, siren_block(siren ? -25 : -5 + 0.5 * static_cast<double>(i), siren), AlertState::SIREN);
  }
  CHECK(steady.current() == Trend::STEADY);
}

// A wail whose level follows its pitch (a horn louder at some pitches): the level swings 16 dB
// every cycle with no change in distance. Compared only at the same pitch it reads steady;
// with 0.1 dB a block more on top it reads closer.
std::vector<Trend> wail(double db_per_block) {
  TrendEstimator trend;
  std::vector<Trend> out;
  for (std::uint64_t seq = 0; seq < 400; ++seq) {
    const double phase = static_cast<double>(seq) / 70.0;
    const double sweep = 0.5 - 0.5 * std::cos(kTau * phase);
    const double hz = 650 + 850 * sweep;
    const double level = -30 + 16 * sweep + db_per_block * static_cast<double>(seq);
    out.push_back(trend.update(seq, siren_block(level, true, hz), AlertState::SIREN));
  }
  return out;
}

void pitch() {
  const auto flat = wail(0);
  std::size_t steady = 0;
  for (std::size_t i = 150; i < flat.size(); ++i) {
    CHECK(flat[i] != Trend::CLOSER);
    CHECK(flat[i] != Trend::PASSING);
    steady += flat[i] == Trend::STEADY;
  }
  CHECK(steady > 200);
  const auto rising = wail(0.1);
  CHECK(rising.back() == Trend::CLOSER);
  const auto falling = wail(-0.1);
  CHECK(falling.back() == Trend::PASSING);
}

void no_flicker() {
  TrendEstimator trend;
  std::uint64_t seq = 0;
  std::mt19937 rng(20261212);
  Trend last = Trend::UNKNOWN;
  std::size_t changes = 0;
  std::size_t since = 1000;
  bool too_soon = false;
  for (std::size_t i = 0; i < 2000; ++i) {
    // A flat level with a wobble of up to 4 dB a block and a slow swing of 3 dB.
    const double level = -25 + 4 * uniform(rng) + 3 * std::sin(static_cast<double>(i) / 40.0);
    const Trend t = trend.update(seq++, siren_block(level), AlertState::SIREN);
    ++since;
    if (t != last) {
      ++changes;
      too_soon = too_soon || (last != Trend::UNKNOWN && since < tuning::kTrendDwellBlocks);
      since = 0;
      last = t;
    }
  }
  CHECK(!too_soon);
  CHECK(changes < 2000 / tuning::kTrendDwellBlocks);
}

enum class Mode { OFF, ON, LEAK };

struct Run {
  std::vector<AlertState> states;
  std::vector<Trend> trends;
};

// A generated wail whose amplitude rises 30 dB, then falls 30 dB, through the real gate and
// step(), with the trend off, on, or leaking into step's input (the planted defect).
Run drive(Mode mode) {
  ResidualGate gate;
  AlertMemory alert;
  TrendEstimator trend;
  Siren signal{Shape::Sweep, 3.0, 650, 1500, 0.01};
  Run run;
  constexpr std::size_t kUp = 160;
  constexpr std::size_t kDown = 160;
  for (std::uint64_t seq = 0; seq < 40 + kUp + kDown; ++seq) {
    double db = -60;
    if (seq >= 40 && seq < 40 + kUp) {
      db = -40 + 30.0 * static_cast<double>(seq - 40) / kUp;
    } else if (seq >= 40 + kUp) {
      db = -10 - 30.0 * static_cast<double>(seq - 40 - kUp) / kDown;
    }
    auto block = new_block(seq);
    const double amplitude = std::pow(10.0, db / 20);
    for (std::size_t i = 0; i < kBlockSamples; ++i) {
      block.samples[i] = pcm(amplitude * signal.next() / 0.01 * 0.5);
    }
    const auto gated = gate.process(block, nullptr);
    AlertInput input{gated.features.candidate, gated.candidate_from_cabin, false, gated.judged, gated.removing};
    if (mode == Mode::LEAK && trend.current() == Trend::PASSING) {
      input.candidate = false;  // the planted defect: a passing siren stops counting
    }
    alert = step(alert, &block, block.stamp_ns, input);
    Trend t = Trend::UNKNOWN;
    if (mode != Mode::OFF) {
      t = trend.update(seq, gated.features, alert.state);
    }
    run.states.push_back(alert.state);
    run.trends.push_back(t);
  }
  return run;
}

void observer() {
  const Run off = drive(Mode::OFF);
  const Run on = drive(Mode::ON);
  const Run leak = drive(Mode::LEAK);
  CHECK(on.states == off.states);
  CHECK(leak.states != off.states);  // the comparison can fail
  // The fixture raises a warning, and while up the trend reads closer then passing.
  std::size_t closer = 0;
  std::size_t passing = 0;
  std::size_t siren = 0;
  for (std::size_t i = 0; i < on.states.size(); ++i) {
    if (on.states[i] != AlertState::SIREN) {
      continue;
    }
    ++siren;
    const bool rising = i < 40 + 160;
    closer += rising && on.trends[i] == Trend::CLOSER;
    passing += !rising && on.trends[i] == Trend::PASSING;
  }
  CHECK(siren > 100);
  CHECK(closer > 60);
  CHECK(passing > 60);
}

} // namespace

int main() {
  words();
  ramps();
  gated();
  thin();
  pitch();
  no_flicker();
  observer();
  return result();
}
