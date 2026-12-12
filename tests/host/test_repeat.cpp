// po::repeat::Detector (src/common/repeat.h): mic's check that the sound card's input is fresh,
// and the samples it lets through to mic's jitter buffer, with their arrival times.
//
// QEMU's D-Bus audio input loops its last 480-frame buffer once the Mac side is gone. No sample
// of that loop may be released (so no block is ever made from it), at any read size, and the
// input may count as fresh again only on audio that is not the loop. Samples lost between reads
// (a capture overrun) are reported to the detector as a gap. Microphone-like noise and a long
// recorded clip played in a loop must pass through, each sample with its own arrival time.
//
// Built with -DPO_REPEAT_OLD and the repeat.h of commit 1ff8158 first on the include path, the
// same checks run against mic's sound path at 1ff8158 (its detector, the overrun only logged as
// in 1ff8158 src/mic/main.cpp:644-647, and released samples stamped as in main.cpp:581 and
// 673-674): the red run. Cases 11, 12 and 19 are known limits and pass on both.
#include "check.hpp"
#include "common/repeat.h"

#include <algorithm>
#include <cstdint>
#include <cstring>
#include <memory>
#include <vector>

namespace {

constexpr std::int64_t kSampleNs = 62'500;  // one sample at 16 kHz
using Step = po::repeat::Step;

#if defined(PO_REPEAT_OLD)
// 1ff8158 src/mic/main.cpp snd_step around its detector.
struct Pipe {
  po::repeat::Detector d;
  Step feed(const std::int16_t* x, const std::int64_t* when, std::size_t n, std::int16_t* out, std::int64_t* out_when) {
    const Step r = d.feed(x, n, out);
    // push_samples(fresh, out, ..., kSampleNs, g_repeat.held()): sample i of the `out` released
    // ones was stamped now - (out - 1 - i + held) * kSampleNs, now being the time of the read.
    const std::int64_t now = when[n - 1];
    for (std::size_t i = 0; i < r.released; ++i) {
      out_when[i] = now - static_cast<std::int64_t>(r.released - 1 - i + d.held()) * kSampleNs;
    }
    return r;
  }
  std::size_t gap() { return 0; }  // an overrun was logged, nothing else
  bool stale() const { return d.stale(); }
  void reset() { d.reset(); }
  std::size_t lag() const { return d.lag(); }
};
#else
struct Pipe {
  po::repeat::Detector d;
  Step feed(const std::int16_t* x, const std::int64_t* when, std::size_t n, std::int16_t* out, std::int64_t* out_when) {
    return d.feed(x, when, n, out, out_when);
  }
  std::size_t gap() { return d.discontinuity(); }
  bool stale() const { return d.stale(); }
  void reset() { d.reset(); }
  std::size_t lag() const { return d.lag(); }
};
#endif
constexpr std::size_t kHeld = po::repeat::kHold;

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

// Everything a pipe let through, with the arrival times it gave each sample, and how it judged
// the stream. `clock` is the arrival time of the newest sample fed (one sample every 62.5 us).
struct Run {
  std::vector<std::int16_t> out;
  std::vector<std::int64_t> out_when;
  std::vector<std::int64_t> in_when;  // every fed sample's arrival time, in order
  std::size_t to_stale = 0, to_fresh = 0;
  std::int64_t clock = 1'000'000'000;
};

void feed(Pipe& p, const std::int16_t* x, std::size_t n, Run& run) {
  std::vector<std::int16_t> out(n);
  std::vector<std::int64_t> when(n), out_when(n);
  for (std::size_t i = 0; i < n; ++i) {
    run.clock += kSampleNs;
    when[i] = run.clock;
    run.in_when.push_back(run.clock);
  }
  const Step r = p.feed(x, when.data(), n, out.data(), out_when.data());
  run.out.insert(run.out.end(), out.begin(), out.begin() + static_cast<std::ptrdiff_t>(r.released));
  run.out_when.insert(run.out_when.end(), out_when.begin(), out_when.begin() + static_cast<std::ptrdiff_t>(r.released));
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
  // 1. Quiet and loud noise in reads of several sizes: never stale, and every sample comes out,
  //    in order, once 640 newer ones were checked, with its arrival time.
  for (const int amp : {3, 8, 2000}) {
    for (const std::size_t chunk : {256u, 100u, 17u, 1000u}) {
      auto p = pipe();
      Run run;
      const auto v = noise(160000, amp, 7u + static_cast<std::uint32_t>(amp));
      feed_all(*p, v, chunk, run);
      CHECK(run.to_stale == 0);
      CHECK(prefix_of(run.out, v) && run.out.size() + kHeld >= v.size());
      // Each released sample keeps its own arrival time.
      CHECK(std::equal(run.out_when.begin(), run.out_when.end(), run.in_when.begin()));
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
    // What came out is one run of the new audio, starting after the 2048-sample wait, and
    // ending where the newest kHeld (640) samples are still held.
    const auto at = std::search(back.begin(), back.end(), after.begin(), after.end());
    const auto k = static_cast<std::size_t>(at - back.begin());
    CHECK(!after.empty() && at != back.end());
    CHECK(k >= 2048 && k + after.size() + kHeld == back.size());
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
      std::vector<std::int64_t> when(n, 0), out_when(n);
      const Step r = p->feed(stream.data() + i, when.data(), n, out.data(), out_when.data());
      // src/mic/main.cpp snd_step: when the input goes stale, the queue is emptied, and what the
      // check released in that same read is dropped too.
      if (r.to_stale) queue.clear();
      if (!r.to_stale) queue.insert(queue.end(), out.begin(), out.begin() + static_cast<std::ptrdiff_t>(r.released));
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
  // 11. KNOWN LIMIT (Codex review 3): a loop that skips samples with no gap reported. After fresh
  //     audio, QEMU's loop read in 64-sample pieces, each starting 65 samples after the last,
  //     is never found stale, and samples of the loop are released. A capture through the
  //     guest's path showed no skip (src/common/repeat.h; evidence/io-snd/
  //     loss-replay-capture-r4b.log), and an overrun is reported (case 13). This case pins the
  //     limit as stated.
  {
    auto p = pipe();
    Run run;
    const auto fresh = noise(16000, 300, 31u);
    feed_all(*p, fresh, 256, run);
    for (std::size_t k = 0; k < 128; ++k) {
      const auto r = qemu_loop(fresh, 64, (65 * k) % 480);
      feed(*p, r.data(), r.size(), run);
    }
    CHECK(!p->stale());
    CHECK(run.out.size() > fresh.size());  // loop samples came out
  }

  // 12. KNOWN LIMIT (Codex review 3): from a stale stretch, the loop read in 16-sample pieces,
  //     each starting 17 samples after the last, with no gap reported: every window spans a
  //     skip, the pattern repeats only every 7,680 samples (past the 4096-sample history), and
  //     the input is judged fresh again on replayed audio.
  {
    auto p = pipe();
    Run run;
    const auto fresh = noise(16000, 300, 32u);
    feed_all(*p, fresh, 256, run);
    feed_all(*p, qemu_loop(fresh, 8192), 256, run);
    REQUIRE(p->stale());
    const std::size_t before = run.out.size();
    for (std::size_t k = 0; k < 512; ++k) {
      const auto r = qemu_loop(fresh, 16, (8192 + 17 * k) % 480);
      feed(*p, r.data(), r.size(), run);
    }
    CHECK(run.to_fresh == 1);
    CHECK(run.out.size() > before);  // replayed samples came out
  }

  // 13. Case 11 with each skip reported as a gap (mic: every capture overrun): nothing of the
  //     loop is released.
  {
    auto p = pipe();
    Run run;
    const auto fresh = noise(16000, 300, 31u);
    feed_all(*p, fresh, 256, run);
    for (std::size_t k = 0; k < 128; ++k) {
      const auto r = qemu_loop(fresh, 64, (65 * k) % 480);
      p->gap();
      feed(*p, r.data(), r.size(), run);
    }
    CHECK(prefix_of(run.out, fresh));
    CHECK(run.out.size() + kHeld == fresh.size());  // only what was held at the first gap is gone
  }

  // 14. Case 12 with each skip reported as a gap: it stays stale and nothing comes out.
  {
    auto p = pipe();
    Run run;
    const auto fresh = noise(16000, 300, 32u);
    feed_all(*p, fresh, 256, run);
    feed_all(*p, qemu_loop(fresh, 8192), 256, run);
    REQUIRE(p->stale());
    const std::size_t before = run.out.size();
    for (std::size_t k = 0; k < 512; ++k) {
      const auto r = qemu_loop(fresh, 16, (8192 + 17 * k) % 480);
      p->gap();
      feed(*p, r.data(), r.size(), run);
    }
    CHECK(p->stale());
    CHECK(run.to_fresh == 0);
    CHECK(run.out.size() == before);
  }

  // 15. Fresh audio with an overrun every 2000 samples: never stale; each gap costs exactly the
  //     samples held before it; everything else comes out in order, with its arrival time.
  {
    auto p = pipe();
    Run run;
    const auto v = noise(20000, 300, 33u);
    std::vector<std::int16_t> want;
    std::vector<std::int64_t> want_when;
    for (std::size_t i = 0; i < v.size(); i += 250) {
      if (i > 0 && i % 2000 == 0) CHECK(p->gap() == kHeld);
      feed(*p, v.data() + i, 250, run);
    }
    CHECK(run.to_stale == 0);
    // Expected: for each 2000-sample segment, all but its last kHeld samples.
    for (std::size_t seg = 0; seg < v.size(); seg += 2000) {
      for (std::size_t j = seg; j + kHeld < seg + 2000; ++j) {
        want.push_back(v[j]);
        want_when.push_back(run.in_when[j]);
      }
    }
    CHECK(run.out == want);
    CHECK(run.out_when == want_when);
  }

  // 16. A capture stall (Codex review 3, M1): samples held when the device stopped giving audio
  //     come out after it resumes with the time they arrived, not a new one, so mic's 256 ms age
  //     limit (src/mic/main.cpp take_net) drops them.
  {
    auto p = pipe();
    Run run;
    const auto v = noise(1256, 300, 34u);
    feed_all(*p, std::vector<std::int16_t>(v.begin(), v.begin() + 1000), 100, run);
    REQUIRE(run.out.size() == 1000 - kHeld);
    const std::int64_t last_before = run.clock;
    run.clock += 1'000'000'000;  // nothing for 1 s, the device stays open
    feed(*p, v.data() + 1000, 256, run);
    REQUIRE(run.out.size() == 1000 - kHeld + 256);
    bool all_old = true;
    for (std::size_t i = 1000 - kHeld; i < run.out.size(); ++i) {
      all_old = all_old && run.out_when[i] == run.in_when[i] && run.out_when[i] <= last_before &&
                run.clock - run.out_when[i] > 256'000'000;
    }
    CHECK(all_old);
  }

  // 17. One gap, then QEMU's loop read contiguously: still found, nothing of it released (the
  //     window starts again after the gap).
  {
    auto p = pipe();
    Run run;
    const auto fresh = noise(16000, 300, 35u);
    feed_all(*p, fresh, 256, run);
    p->gap();
    feed_all(*p, qemu_loop(fresh, 8192, 77), 256, run);
    CHECK(p->stale());
    CHECK(prefix_of(run.out, fresh));
  }
  // 18. The loop as the guest captured it (evidence/io-snd/loss-replay-capture-r4b.log): not bit
  //     exact, a few samples per cycle off by 1 from the cycle before (here one sample in about
  //     2,000, some in runs of 2 or 3). Each change breaks at most 32 windows: the loop is
  //     found, stays stale, and nothing of it comes out.
  {
    auto p = pipe();
    Run run;
    const auto fresh = noise(16000, 300, 36u);
    feed_all(*p, fresh, 256, run);
    auto loop = qemu_loop(fresh, 40000);
    std::uint32_t seed = 37u;
    for (std::size_t i = 480; i < loop.size(); ++i) {
      loop[i] = loop[i - 480];  // each cycle starts as the one before, with its changes
      seed = seed * 1664525u + 1013904223u;
      if ((seed >> 16) % 2000 == 0) {
        const std::size_t len = 1 + (seed >> 8) % 3;
        for (std::size_t k = 0; k < len && i + k < loop.size(); ++k) loop[i + k] = static_cast<std::int16_t>(loop[i + k] + ((seed >> 4) % 2 ? 1 : -1));
        i += len - 1;
      }
    }
    feed_all(*p, loop, 256, run);
    CHECK(p->stale());
    CHECK(run.to_fresh == 0);
    CHECK(prefix_of(run.out, fresh));
  }

  // 19. KNOWN LIMIT: a loop whose samples change in every 32-sample window (one sample in
  //     each 20, off by a different amount in each of 16 cycles, so no window repeats within
  //     the 4096-sample history) matches nothing and is judged fresh again.
  {
    auto p = pipe();
    Run run;
    const auto fresh = noise(16000, 300, 38u);
    feed_all(*p, fresh, 256, run);
    feed_all(*p, qemu_loop(fresh, 8192), 256, run);
    REQUIRE(p->stale());
    auto loop = qemu_loop(fresh, 16384, 8192 % 480);
    for (std::size_t i = 0; i < loop.size(); i += 20) loop[i] = static_cast<std::int16_t>(loop[i] + 1 + static_cast<int>(i / 480 % 16));
    feed_all(*p, loop, 256, run);
    CHECK(run.to_fresh == 1);
  }
  return po::test::result();
}


