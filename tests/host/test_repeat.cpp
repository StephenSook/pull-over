// po::repeat::Detector (src/common/repeat.h): mic's check that the sound card's input is fresh,
// and the samples it lets through to mic's jitter buffer.
//
// QEMU's D-Bus audio input loops its last 480-frame buffer once the Mac side is gone. No sample
// of that loop may be released (so no block is ever made from it), at any read size, with or
// without skips in the loop, and the input may count as fresh again only on audio that is not
// the loop. Microphone-like noise and a long recorded clip played in a loop must pass through.
//
// Built with -DPO_REPEAT_OLD and the repeat.h of commit fc2a4f1 first on the include path, the
// same checks run against mic's sound path before this fix (its detector, plus snd_step's
// 2048-sample wait, as in fc2a4f1 src/mic/main.cpp): the red run.
#include "check.hpp"
#include "common/repeat.h"

#include <algorithm>
#include <cstdint>
#include <cstring>
#include <memory>
#include <vector>

namespace {

#if defined(PO_REPEAT_OLD)
struct Step {
  std::size_t released = 0, dropped = 0;
  bool to_stale = false, to_fresh = false;
};
// fc2a4f1 src/mic/main.cpp snd_step around the old detector (reads of at most 1024 samples).
struct Pipe {
  po::repeat::Detector d;
  bool repeating = false;
  std::size_t fresh_run = 0;
  Step feed(const std::int16_t* x, std::size_t n, std::int16_t* out) {
    Step r;
    const bool rep = d.feed(x, n);
    fresh_run = rep ? 0 : fresh_run + n;
    const bool drop = rep || (repeating && fresh_run < 2048);
    if (rep && !repeating) {
      repeating = true;
      r.to_stale = true;
    } else if (!drop && repeating) {
      repeating = false;
      r.to_fresh = true;
    }
    if (drop) {
      r.dropped = n;
    } else {
      std::memcpy(out, x, n * sizeof *x);
      r.released = n;
    }
    return r;
  }
  bool stale() const { return repeating; }
  void reset() {
    d.reset();
    repeating = false;
    fresh_run = 0;
  }
  std::size_t lag() const { return d.lag(); }
};
constexpr std::size_t kHeld = 0;  // the old path let a sample through at once
#else
using Step = po::repeat::Step;
struct Pipe {
  po::repeat::Detector d;
  Step feed(const std::int16_t* x, std::size_t n, std::int16_t* out) { return d.feed(x, n, out); }
  bool stale() const { return d.stale(); }
  void reset() { d.reset(); }
  std::size_t lag() const { return d.lag(); }
};
constexpr std::size_t kHeld = po::repeat::kHold;
#endif

// The detector holds about 400 KB of tables: on the heap, not the stack.
std::unique_ptr<Pipe> pipe() { return std::make_unique<Pipe>(); }

// Deterministic noise in [-amp, amp] (a linear congruential generator, fixed seed).
std::vector<std::int16_t> noise(std::size_t n, int amp, std::uint32_t seed) {
  std::vector<std::int16_t> v(n);
  for (auto& s : v) {
    seed = seed * 1664525u + 1013904223u;
    s = static_cast<std::int16_t>(static_cast<int>(seed >> 16) % (2 * amp + 1) - amp);
  }
  return v;
}

// Everything a pipe let through, and how it judged the stream.
struct Run {
  std::vector<std::int16_t> out;
  std::size_t to_stale = 0, to_fresh = 0;
};

void feed(Pipe& p, const std::int16_t* x, std::size_t n, Run& run) {
  std::vector<std::int16_t> out(n);
  const Step r = p.feed(x, n, out.data());
  run.out.insert(run.out.end(), out.begin(), out.begin() + static_cast<std::ptrdiff_t>(r.released));
  run.to_stale += r.to_stale;
  run.to_fresh += r.to_fresh;
}

void feed_all(Pipe& p, const std::vector<std::int16_t>& v, std::size_t chunk, Run& run) {
  for (std::size_t i = 0; i < v.size(); i += chunk) feed(p, v.data() + i, std::min(chunk, v.size() - i), run);
}

// The last 480 samples of `before`, from `phase` on, again and again: QEMU's loop.
std::vector<std::int16_t> qemu_loop(const std::vector<std::int16_t>& before, std::size_t n, std::size_t phase = 0) {
  std::vector<std::int16_t> v(n);
  const std::size_t base = before.size() - 480;
  for (std::size_t i = 0; i < n; ++i) v[i] = before[base + (phase + i) % 480];
  return v;
}

// True when `out` is the start of `fresh` (every released sample is real audio, in order).
bool prefix_of(const std::vector<std::int16_t>& out, const std::vector<std::int16_t>& fresh) {
  return out.size() <= fresh.size() && std::equal(out.begin(), out.end(), fresh.begin());
}

} // namespace

int main() {
  // 1. Quiet and loud noise in reads of several sizes: never stale, and (new detector) every
  //    sample comes out, in order, once 640 newer ones were checked.
  for (const int amp : {3, 8, 2000}) {
    for (const std::size_t chunk : {256u, 100u, 17u, 1000u}) {
      auto p = pipe();
      Run run;
      const auto v = noise(160000, amp, 7u + static_cast<std::uint32_t>(amp));
      feed_all(*p, v, chunk, run);
      CHECK(run.to_stale == 0);
      CHECK(prefix_of(run.out, v) && run.out.size() + kHeld >= v.size());
    }
  }

  // 2. Fresh audio, then QEMU's loop, in reads of 16, 256 and 1000 samples: it goes stale,
  //    stays stale, and no sample of the loop is let through (what came out is real audio).
  for (const std::size_t chunk : {16u, 256u, 1000u}) {
    auto p = pipe();
    Run run;
    const auto fresh = noise(16000, 300, 11u);
    feed_all(*p, fresh, chunk, run);
    CHECK(run.to_stale == 0);
    feed_all(*p, qemu_loop(fresh, 16384), chunk, run);
    CHECK(run.to_stale == 1);
    CHECK(run.to_fresh == 0);
    CHECK(p->stale());
    CHECK(prefix_of(run.out, fresh));
  }

  // 3. From a stale loop, the reads of a loop that skips (32 reads of 256, each starting 257
  //    samples after the last, as a loop that overruns would be read): still stale, nothing out.
  {
    auto p = pipe();
    Run run;
    const auto fresh = noise(16000, 300, 15u);
    feed_all(*p, fresh, 256, run);
    feed_all(*p, qemu_loop(fresh, 4096), 256, run);
    REQUIRE(p->stale());
    const std::size_t before = run.out.size();
    for (std::size_t k = 0; k < 32; ++k) {
      const auto r = qemu_loop(fresh, 256, (4096 + 257 * k) % 480);
      feed(*p, r.data(), r.size(), run);
    }
    CHECK(p->stale());
    CHECK(run.to_fresh == 0);
    CHECK(run.out.size() == before);
  }

  // 4. The same skipping loop right after fresh audio (no clean loop first): found, nothing out.
  {
    auto p = pipe();
    Run run;
    const auto fresh = noise(16000, 300, 16u);
    feed_all(*p, fresh, 256, run);
    for (std::size_t k = 0; k < 64; ++k) {
      const auto r = qemu_loop(fresh, 256, (257 * k) % 480);
      feed(*p, r.data(), r.size(), run);
    }
    CHECK(p->stale());
    CHECK(prefix_of(run.out, fresh));
  }

  // 5. Fresh audio after a stale stretch: fresh again after 2048 samples, and only that new
  //    audio comes out, in order.
  {
    auto p = pipe();
    Run run;
    const auto fresh = noise(16000, 300, 17u);
    feed_all(*p, fresh, 256, run);
    feed_all(*p, qemu_loop(fresh, 8192), 256, run);
    REQUIRE(p->stale());
    const std::size_t before = run.out.size();
    const auto back = noise(16000, 300, 18u);
    feed_all(*p, back, 16, run);
    CHECK(!p->stale());
    CHECK(run.to_fresh == 1);
    const std::vector<std::int16_t> after(run.out.begin() + static_cast<std::ptrdiff_t>(before), run.out.end());
    // What came out is one run of the new audio, starting after the 2048-sample wait (the old
    // path counted whole reads, so it may start one 16-sample read early), and ending where
    // the newest kHeld (640) samples are still held.
    const auto at = std::search(back.begin(), back.end(), after.begin(), after.end());
    const auto k = static_cast<std::size_t>(at - back.begin());
    CHECK(!after.empty() && at != back.end());
    CHECK(k + 16 >= 2048 && k + after.size() + kHeld == back.size());
  }

  // 6. Fresh audio broken by the loop again (at another point in it): the count starts over.
  {
    auto p = pipe();
    Run run;
    const auto fresh = noise(16000, 300, 19u);
    feed_all(*p, fresh, 256, run);
    feed_all(*p, qemu_loop(fresh, 8192), 256, run);
    REQUIRE(p->stale());
    feed_all(*p, noise(1500, 300, 20u), 256, run);
    feed_all(*p, qemu_loop(fresh, 300, 123), 100, run);
    feed_all(*p, noise(1500, 300, 21u), 256, run);
    CHECK(p->stale());
    feed_all(*p, noise(2100, 300, 22u), 256, run);
    CHECK(!p->stale());
  }

  // 7. mic's jitter buffer, part filled when the Mac side goes (1792 samples waiting, 2048 to
  //    prime, 1024-sample blocks taken every 1024 samples of input): no block holds a sample of
  //    the loop. mic empties the buffer when the input goes stale (the new path does that).
  for (const std::size_t chunk : {16u, 256u}) {
    auto p = pipe();
    const auto fresh = noise(16000 + 1792, 300, 23u);
    std::vector<std::int16_t> queue;
    bool primed = false;
    std::size_t since_tick = 0, bad_blocks = 0, blocks = 0;
    auto take = [&] {
      if (!primed && queue.size() >= 2048) primed = true;
      while (primed && queue.size() >= 1024) {
        // Every sample of a block must be real audio: an exact run of `fresh`, in order.
        const auto it = std::search(fresh.begin(), fresh.end(), queue.begin(), queue.begin() + 1024);
        bad_blocks += it == fresh.end();
        ++blocks;
        queue.erase(queue.begin(), queue.begin() + 1024);
      }
    };
    std::vector<std::int16_t> stream(fresh);
    const auto loop = qemu_loop(fresh, 16384);
    stream.insert(stream.end(), loop.begin(), loop.end());
    for (std::size_t i = 0; i < stream.size(); i += chunk) {
      const std::size_t n = std::min(chunk, stream.size() - i);
      std::vector<std::int16_t> out(n);
      const Step r = p->feed(stream.data() + i, n, out.data());
      bool stale_now = false;
#if !defined(PO_REPEAT_OLD)
      // src/mic/main.cpp snd_step: when the input goes stale, the queue is emptied, and what the
      // check released in that same read is dropped too.
      stale_now = r.to_stale;
      if (stale_now) queue.clear();
#endif
      if (!stale_now) queue.insert(queue.end(), out.begin(), out.begin() + static_cast<std::ptrdiff_t>(r.released));
      since_tick += n;
      if (since_tick >= 1024) {
        since_tick -= 1024;
        take();
      }
    }
    CHECK(blocks > 0);
    CHECK(bad_blocks == 0);
  }

  // 8. No fresh audio in the guest's sense, documented: exact digital silence, a clipped
  //    (constant) signal and a tone that repeats every 16 samples (1000 Hz at 16 kHz).
  {
    auto p = pipe();
    Run run;
    feed_all(*p, std::vector<std::int16_t>(4096, 0), 256, run);
    CHECK(p->stale());
  }
  {
    auto p = pipe();
    Run run;
    feed_all(*p, std::vector<std::int16_t>(4096, 32767), 256, run);
    CHECK(p->stale());
  }
  {
    auto p = pipe();
    Run run;
    std::vector<std::int16_t> tone(4096);
    static const std::int16_t cycle[16] = {0, 3826, 7071, 9238, 10000, 9238, 7071, 3826,
                                           0, -3826, -7071, -9238, -10000, -9238, -7071, -3826};
    for (std::size_t i = 0; i < tone.size(); ++i) tone[i] = cycle[i % 16];
    feed_all(*p, tone, 256, run);
    CHECK(p->stale());
  }

  // 9. A recorded clip longer than the history, played in a loop (as the Mac side feeds the
  //    siren clip): never stale, even across the seam.
  {
    auto p = pipe();
    Run run;
    const auto clip = noise(20000, 500, 13u);
    std::vector<std::int16_t> twice(clip);
    twice.insert(twice.end(), clip.begin(), clip.end());
    feed_all(*p, twice, 256, run);
    CHECK(run.to_stale == 0);
  }

  // 10. reset() forgets everything: after a stale loop, the same loop is not stale at once.
  {
    auto p = pipe();
    Run run;
    const auto fresh = noise(8000, 300, 14u);
    feed_all(*p, fresh, 256, run);
    feed_all(*p, qemu_loop(fresh, 4096), 256, run);
    REQUIRE(p->stale());
    p->reset();
    CHECK(!p->stale());
    CHECK(p->lag() == 0);
  }
  return po::test::result();
}
