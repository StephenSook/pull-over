// po::repeat::Detector (src/common/repeat.h): mic's check that the sound card's input is fresh.
// QEMU's D-Bus audio input loops its last 480-frame buffer once the Mac side is gone; that must
// be judged stale. Microphone-like noise, even very quiet, and a long recorded clip played in a
// loop must never be.
#include "check.hpp"
#include "common/repeat.h"

#include <algorithm>
#include <cstdint>
#include <vector>

namespace {

using po::repeat::Detector;

// Deterministic noise in [-amp, amp] (a linear congruential generator, fixed seed).
std::vector<std::int16_t> noise(std::size_t n, int amp, std::uint32_t seed) {
  std::vector<std::int16_t> v(n);
  for (auto& s : v) {
    seed = seed * 1664525u + 1013904223u;
    s = static_cast<std::int16_t>(static_cast<int>(seed >> 16) % (2 * amp + 1) - amp);
  }
  return v;
}

// Feeds `v` in chunks of `chunk`; returns how many chunks were judged stale.
std::size_t feed_all(Detector& d, const std::vector<std::int16_t>& v, std::size_t chunk) {
  std::size_t stale = 0;
  for (std::size_t i = 0; i < v.size(); i += chunk) {
    const std::size_t n = std::min(chunk, v.size() - i);
    if (d.feed(v.data() + i, n)) ++stale;
  }
  return stale;
}

// What the card delivers after the Mac side goes: the last 480 frames, again and again.
std::vector<std::int16_t> qemu_loop(const std::vector<std::int16_t>& before, std::size_t n) {
  std::vector<std::int16_t> v(n);
  const std::size_t base = before.size() - 480;
  for (std::size_t i = 0; i < n; ++i) v[i] = before[base + i % 480];
  return v;
}

}  // namespace

int main() {
  // 1. Ten seconds of quiet noise (as quiet as a microphone's floor) and of loud noise, read in
  //    256-frame and odd-sized chunks: never stale.
  for (const int amp : {3, 8, 2000}) {
    for (const std::size_t chunk : {256u, 100u, 17u}) {
      Detector d;
      CHECK(feed_all(d, noise(160000, amp, 7u + static_cast<std::uint32_t>(amp)), chunk) == 0);
    }
  }

  // 2. Fresh audio, then QEMU's loop: stale from the first full run, at lag 480, and the stale
  //    chunks then stay stale. The first chunk of the loop is not yet stale (the run is short).
  {
    Detector d;
    const auto fresh = noise(16000, 300, 11u);
    CHECK(feed_all(d, fresh, 256) == 0);
    const auto loop = qemu_loop(fresh, 16384 + 16);
    std::size_t first_stale = 0, fresh_after = 0;
    for (std::size_t i = 0; i < 16384; i += 256) {
      const bool s = d.feed(loop.data() + i, 256);
      if (s && first_stale == 0) first_stale = i + 256;
      if (first_stale != 0 && !s) ++fresh_after;  // once stale, the loop must stay stale
    }
    CHECK(first_stale != 0 && first_stale <= Detector::kStaleRun + 256);
    CHECK(fresh_after == 0);
    CHECK(d.lag() == 480);
    // A short read while stale keeps the run going.
    CHECK(d.feed(loop.data() + 16384, 16));
    // 3. The Mac side comes back: the first fresh chunk ends the stale run.
    const auto back = noise(256, 300, 12u);
    CHECK(!d.feed(back.data(), back.size()));
    CHECK(!d.stale());
  }

  // 4. Exact digital silence is stale too (documented: no fresh audio).
  {
    Detector d;
    const std::vector<std::int16_t> zeros(4096, 0);
    CHECK(feed_all(d, zeros, 256) >= 4096 / 256 - 3);
  }

  // 5. A recorded clip longer than the history, played in a loop by the Mac side (as the digital
  //    checks feed a clip): never stale, even across the loop's seam.
  {
    Detector d;
    const auto clip = noise(20000, 500, 13u);
    std::vector<std::int16_t> twice(clip);
    twice.insert(twice.end(), clip.begin(), clip.end());
    CHECK(feed_all(d, twice, 256) == 0);
  }

  // 6. A synthetic tone whose period divides the history (1000 Hz at 16 kHz repeats every 16
  //    samples exactly) is judged stale: documented, since no microphone delivers it.
  {
    Detector d;
    std::vector<std::int16_t> tone(4096);
    static const std::int16_t cycle[16] = {0, 3826, 7071, 9238, 10000, 9238, 7071, 3826,
                                           0, -3826, -7071, -9238, -10000, -9238, -7071, -3826};
    for (std::size_t i = 0; i < tone.size(); ++i) tone[i] = cycle[i % 16];
    CHECK(feed_all(d, tone, 256) > 0);
  }

  // 7. reset() forgets the history: the same loop right after a reset is not judged at once.
  {
    Detector d;
    const auto fresh = noise(4000, 300, 14u);
    feed_all(d, fresh, 256);
    d.reset();
    CHECK(!d.stale());
    CHECK(d.lag() == 0);
  }
  return po::test::result();
}
