// Review round 3, finding 5, on synthetic sound (no recorded clip): a chord song in the microphone,
// 0 to 2 blocks of loud noise, then a siren, at 4 song levels, 4 siren levels, 4 start phases and
// 2 siren shapes (384 cases). Prints each case whose measure starts over before the raise, and a
// case raised after onset + 8 as MISS; the last line counts the misses. From the repo root:
//   c++ -std=c++20 -O2 -Isrc -Itests/host ml/alarms-ml2/eval/loud_before_siren.cpp \
//     src/core/nlms.cpp src/core/siren.cpp src/core/state.cpp src/core/fft.cpp -o loud_before_siren
#include "signals.hpp"
#include "core/nlms.hpp"
#include "core/state.hpp"
#include <cstdio>
using namespace po::core;
using namespace po::test;
int main() {
  int lost = 0, total = 0;
  for (int shape = 0; shape < 2; ++shape)
  for (double song_gain : {0.05, 0.1, 0.2, 0.4})
  for (double amp : {0.1, 0.3, 0.6, 0.9})
  for (double start : {0.0, 0.25, 0.5, 0.75})
  for (int lead : {0, 1, 2}) {
    ResidualGate gate;
    std::mt19937 rng(11);
    Siren s{shape ? Shape::HiLo : Shape::Sweep, shape ? 1.4 : 4.0, shape ? 570.0 : 925.0, shape ? 780.0 : 1500.0, amp, start};
    AlertMemory a;
    int first = -1, reset_at = -1;
    for (int k = 0; k < 80; ++k) {
      auto mic = new_block(k), ref = mic;
      for (unsigned i = 0; i < kBlockSamples; ++i) {
        auto t = k * kBlockSamples + i;
        ref.samples[i] = pcm(0.4 * chord(t));
        double x = song_gain * chord(t) + 0.002 * uniform(rng) + (k >= 40 + lead ? s.next() : (k >= 40 ? amp * uniform(rng) : 0));
        mic.samples[i] = pcm(x);
      }
      auto g = gate.process(mic, &ref);
      if (k >= 40 && g.removed_db == 0 && reset_at < 0) reset_at = k;
      a = step(a, &mic, mic.stamp_ns, {g.features.candidate, g.candidate_from_cabin, false, g.judged, g.removing});
      if (a.state == AlertState::SIREN && first < 0) first = k;
    }
    ++total;
    bool miss = first < 40 || first > 48;
    if (!miss && reset_at > first) reset_at = -1;
    if (miss || reset_at >= 0) { if (miss) ++lost;
      std::printf("shape %d song %.2f amp %.2f start %.2f lead %d reset %d first %d %s\n", shape, song_gain, amp, start, lead, reset_at, first, miss ? "MISS" : ""); }
  }
  std::printf("lost %d of %d\n", lost, total);
}
