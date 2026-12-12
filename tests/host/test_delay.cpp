// The song can reach the microphone later than the filter's taps reach: played through the
// air from a laptop or phone, after its own buffering. The residual gate must find that
// delay, feed the filter the reference that much later, and then remove the song, its own
// siren-like synth included, while a siren that is not in the song still raises a warning.
//
// Each case plays a synthetic song (chords that change at random times, drum-like noise
// hits, and from block 150 to 259 a siren-like synth), delays it by D samples and passes it
// through a stand-in for a small speaker and a room (a high-pass and two reflections, the
// same as ml/sim_eval.py speaker()). A real siren starts at block 300.
#include "check.hpp"
#include "signals.hpp"
#include "core/nlms.hpp"
#include "core/state.hpp"

#include <vector>

using namespace po::core;
using namespace po::test;

namespace {

constexpr std::size_t kBlocks = 340;
constexpr std::size_t kSongSirenFrom = 150;
constexpr std::size_t kSongSirenTo = 260;
constexpr std::size_t kSirenAt = 300;

std::vector<double> make_song(unsigned seed) {
  std::mt19937 rng(seed);
  std::vector<double> s(kBlocks * kBlockSamples);
  constexpr double roots[] = {196.0, 220.0, 247.0, 262.0, 294.0, 330.0};
  double root = roots[0];
  std::size_t next_change = 0;
  double hit = 0;
  double phases[3] = {0, 0, 0};
  Siren synth{Shape::Sweep, 1.1, 820, 1320, 0.16};
  for (std::size_t n = 0; n < s.size(); ++n) {
    if (n >= next_change) {
      root = roots[rng() % 6];
      next_change = n + 3000 + rng() % 6000;  // a chord change every 0.19 to 0.56 s
    }
    if (rng() % 2400 == 0) hit = 0.5;  // a drum-like hit about every 0.15 s, at random times
    double v = 0;
    const double ratios[] = {1.0, 1.26, 1.5};
    for (int k = 0; k < 3; ++k) {
      phases[k] += kTau * root * ratios[k] / kSampleRate;
      v += 0.06 * std::sin(phases[k]);
    }
    v += hit * uniform(rng);
    hit *= 0.9985;
    const std::size_t block = n / kBlockSamples;
    if (block >= kSongSirenFrom && block < kSongSirenTo) v += synth.next();
    s[n] = v;
  }
  return s;
}

std::vector<double> speaker(const std::vector<double>& x) {
  std::vector<double> y(x.size()), z(x.size());
  double last_x = 0, last_y = 0;
  for (std::size_t n = 0; n < x.size(); ++n) {
    last_y = x[n] - last_x + 0.92 * last_y;
    last_x = x[n];
    y[n] = last_y;
  }
  for (std::size_t n = 0; n < x.size(); ++n) {
    z[n] = y[n] + (n >= 37 ? 0.35 * y[n - 37] : 0) + (n >= 113 ? 0.2 * y[n - 113] : 0);
  }
  return z;
}

struct Outcome {
  std::size_t bulk = 0;
  bool aligned = false;
  std::size_t song_warnings = 0;  // warnings raised by the song once its delay is applied
  std::size_t before_found = 0;   // warnings raised by the song before that (a known limit)
  std::size_t active_after = 0;   // blocks with a warning showing, from 24 blocks after the delay
                                  // was applied (time for one started before it to clear) to the siren
  long applied_at = -1;
  double removed_db = 0;          // mean of raw minus residual level, blocks 262 to 299 (song alone)
  long first_siren = -1;          // first SIREN at or after kSirenAt
};

// missed: a block the mic never wrote (its sequence number is then given to the next block,
// as src/mic does; only the time stamps show the gap).
Outcome run(std::size_t delay, bool siren, unsigned seed, std::size_t missed = kBlocks) {
  const auto song = make_song(seed);
  const auto heard = speaker(song);
  static ResidualGate gate;
  gate = ResidualGate{};
  AlertMemory alert;
  Siren outside{Shape::HiLo, 1.4, 690, 960, 0.12};
  Outcome out;
  std::uint64_t seq = 0;
  for (std::size_t k = 0; k < kBlocks; ++k) {
    if (k == missed) continue;
    auto mic = new_block(seq++);
    mic.stamp_ns = static_cast<std::int64_t>(k) * kBlockPeriodNs;
    auto reference = mic;
    for (std::size_t i = 0; i < kBlockSamples; ++i) {
      const std::size_t n = k * kBlockSamples + i;
      reference.samples[i] = pcm(song[n]);
      const double in_cabin = n >= delay ? heard[n - delay] : 0;
      mic.samples[i] = pcm(in_cabin + (siren && k >= kSirenAt ? outside.next() : 0));
    }
    const auto g = gate.process(mic, &reference);
    const auto before = alert.state;
    alert = step(alert, &mic, mic.stamp_ns, {g.features.candidate, g.candidate_from_cabin, false, g.judged, g.removing});
    const bool raised = alert.state == AlertState::SIREN && before != AlertState::SIREN &&
                        before != AlertState::CLEARING;
    if (raised && k < kSirenAt) ++(g.aligned || delay <= tuning::kNlmsLead ? out.song_warnings : out.before_found);
    if (out.applied_at < 0 && (g.aligned || (delay <= tuning::kNlmsLead && k >= 64))) out.applied_at = static_cast<long>(k);
    const bool showing = alert.state == AlertState::SIREN || alert.state == AlertState::CLEARING;
    if (showing && out.applied_at >= 0 && static_cast<long>(k) >= out.applied_at + 24 && k < kSirenAt) ++out.active_after;
    if (alert.state == AlertState::SIREN && k >= kSirenAt && out.first_siren < 0) out.first_siren = static_cast<long>(k);
    if (k >= kSongSirenTo + 2 && k < kSirenAt) {
      out.removed_db += (g.raw.level_dbfs - g.residual.level_dbfs) / static_cast<double>(kSirenAt - kSongSirenTo - 2);
    }
    if (k == kSirenAt - 1) {
      out.bulk = gate.bulk_delay();
      out.aligned = g.aligned;
    }
  }
  return out;
}

} // namespace

int main() {
  // 80 samples is the MIXED path's 5 ms: the taps reach it, so nothing is shifted.
  for (const std::size_t delay : {0, 80, 800, 2048, 4800, 11200, 24000}) {
    const auto quiet = run(delay, false, 7);
    const auto loud = run(delay, true, 7);
    const std::size_t want = delay > tuning::kNlmsLead ? delay - tuning::kNlmsLead : 0;
    const std::size_t off = quiet.bulk > want ? quiet.bulk - want : want - quiet.bulk;
    const bool near = want <= tuning::kNlmsLead / 2 ? quiet.bulk == 0 : off <= tuning::kNlmsLead / 2;
    std::printf("delay=%zu bulk=%zu aligned=%d song_warnings_after=%zu song_warnings_before=%zu siren_first=%ld\n",
                delay, quiet.bulk, quiet.aligned, quiet.song_warnings, quiet.before_found, loud.first_siren);
    CHECK(near);
    CHECK(quiet.aligned == (quiet.bulk > 0));
    CHECK(quiet.song_warnings == 0);  // once the delay is applied the song's siren-like synth raises nothing
    CHECK(quiet.active_after == 0);   // and a warning started before that does not stay up
    CHECK(quiet.first_siren < 0);
    CHECK(loud.first_siren >= static_cast<long>(kSirenAt) && loud.first_siren <= static_cast<long>(kSirenAt + 8));
  }
  // One block the mic never wrote, after the delay was found: the ring keeps time and the song
  // still raises nothing.
  const auto skipped = run(4800, false, 7, 250);
  const auto unbroken = run(4800, false, 7);
  std::printf("delay=4800 missed block 250: bulk=%zu song_warnings_after=%zu active_after=%zu removed=%.1f dB "
              "(%.1f dB with no block missed)\n",
              skipped.bulk, skipped.song_warnings, skipped.active_after, skipped.removed_db, unbroken.removed_db);
  CHECK(skipped.removed_db > unbroken.removed_db - 10);  // the song is still removed after the hole
  CHECK(skipped.bulk == 4800 - tuning::kNlmsLead);
  CHECK(skipped.song_warnings == 0);
  CHECK(skipped.active_after == 0);
  return result();
}
