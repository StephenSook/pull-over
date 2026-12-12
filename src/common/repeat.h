// Is the sound card's input fresh? mic's check on its io-snd source (src/mic/main.cpp snd_step).
//
// QEMU v11.1.4 audio/dbusaudio.c dbus_read returns the requested size without filling the
// buffer when no listener answers, so once the Mac side of QEMU's D-Bus audio is gone the guest
// gets QEMU's input buffer (480 frames, DBUS_DEFAULT_AUDIO_NSAMPLES) again and again: the last
// 30 ms of real audio, looped. A trial run raised SIREN again and again that way
// (evidence/io-snd-live/trials/live-trial-siren-stream.jsonl).
//
// What this checks, on the sample stream (reads of any size give the same answer):
//  - Every 32-sample window is compared with every window of the last 4096 samples (by a
//    64-bit hash, kept in a table). A window that occurred earlier is a repeat.
//  - When at least 384 of the last 512 samples end a repeated window, the input is stale. That
//    holds for QEMU's loop at any read size, and for a loop with skips in it (the reads of a
//    loop that overruns).
//  - Samples are released only after 640 newer samples have been checked, so no sample of a
//    loop is released before the loop is found (it is found at most 415 samples after the
//    loop's first repetition starts; a skipping loop a little later, still inside 640).
//  - Once stale, input is fresh again only after 2048 samples in a row whose windows occur
//    neither in the last 4096 samples nor anywhere in the stale stretch (all the windows in
//    the history when it went stale, and every repeated window since). A loop that comes back,
//    skips, or is entered at another point matches and starts the count again.
//
// So the guest's own idea of "fresh" is: no 32-sample window repeats. A capture that is
// working can still be judged stale: exact digital silence, a constant or clipped signal, a
// pure tone whose waveform repeats sample for sample within 4096 samples. mic then shows no
// input (NO SOUND), which is what the listener says for a lost input too. Hash collisions
// (two different windows with one 64-bit hash) are not checked: about 1 in 2^52 per window.
//
// Host-tested (tests/host/test_repeat.cpp). Lane PO-SND, docs/lanes/po-snd.md.
#pragma once

#include <cstddef>
#include <cstdint>
#include <cstring>

namespace po::repeat {

constexpr std::size_t kWindow = 32;         // samples in one compared window
constexpr std::size_t kHistory = 4096;      // windows remembered (256 ms at 16 kHz)
constexpr std::size_t kSpan = 512;          // stale when at least kStaleMatches of the last
constexpr std::size_t kStaleMatches = 384;  //   kSpan samples end a repeated window
constexpr std::size_t kFreshAgain = 2048;   // non-repeating samples in a row to leave stale
constexpr std::size_t kHold = 640;          // a sample is released once this many newer ones were checked

// What one feed() did.
struct Step {
  std::size_t released = 0;  // samples written to `out`, oldest first
  std::size_t dropped = 0;   // samples thrown away (stale input, and what was held when it went stale)
  bool to_stale = false;     // the input became stale during this feed
  bool to_fresh = false;     // the input became fresh again during this feed
};

namespace detail {

// A multiset of 64-bit keys, each with the newest stream position it was added at. Linear
// probing, deletion by backward shift; at most 3/4 full (insert() refuses past that).
template <std::size_t Cap>
class KeyCount {
  static_assert((Cap & (Cap - 1)) == 0, "Cap is a power of two");

 public:
  bool find(std::uint64_t key, std::uint32_t* pos) const noexcept {
    for (std::size_t i = home(key); e_[i].count != 0; i = (i + 1) & (Cap - 1)) {
      if (e_[i].key == key) {
        if (pos) *pos = e_[i].pos;
        return true;
      }
    }
    return false;
  }

  bool insert(std::uint64_t key, std::uint32_t pos) noexcept {
    std::size_t i = home(key);
    for (; e_[i].count != 0; i = (i + 1) & (Cap - 1)) {
      if (e_[i].key == key) {
        ++e_[i].count;
        e_[i].pos = pos;
        return true;
      }
    }
    if (used_ >= Cap / 4 * 3) return false;
    e_[i] = {key, pos, 1};
    ++used_;
    return true;
  }

  void erase(std::uint64_t key) noexcept {
    std::size_t i = home(key);
    for (; e_[i].count != 0; i = (i + 1) & (Cap - 1)) {
      if (e_[i].key == key) break;
    }
    if (e_[i].count == 0 || --e_[i].count != 0) return;
    --used_;
    for (std::size_t j = i;;) {  // backward shift: no probe chain may cross the new hole
      j = (j + 1) & (Cap - 1);
      if (e_[j].count == 0) break;
      const std::size_t h = home(e_[j].key);
      const bool stays = i <= j ? (i < h && h <= j) : (i < h || h <= j);
      if (!stays) {
        e_[i] = e_[j];
        i = j;
      }
    }
    e_[i] = {};
  }

  void clear() noexcept {
    std::memset(static_cast<void*>(e_), 0, sizeof e_);
    used_ = 0;
  }

  std::size_t size() const noexcept { return used_; }

 private:
  struct Entry {
    std::uint64_t key;
    std::uint32_t pos;
    std::uint32_t count;
  };
  static std::size_t home(std::uint64_t key) noexcept { return static_cast<std::size_t>(key) & (Cap - 1); }
  Entry e_[Cap] = {};
  std::size_t used_ = 0;
};

constexpr std::uint64_t kBase = 0x9E3779B97F4A7C15ull;  // odd multiplier of the rolling hash

constexpr std::uint64_t pow_base(std::size_t n) {
  std::uint64_t p = 1;
  for (std::size_t i = 0; i < n; ++i) p *= kBase;
  return p;
}

// splitmix64's finalizer: spreads the polynomial hash over all 64 bits for the table.
constexpr std::uint64_t mix(std::uint64_t z) {
  z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
  z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
  return z ^ (z >> 31);
}

} // namespace detail

class Detector {
 public:
  // Checks the next `n` samples (any n, the stream continues across calls) and writes the
  // samples that are now released, oldest first, to `out` (room for n samples is enough).
  Step feed(const std::int16_t* x, std::size_t n, std::int16_t* out) noexcept {
    Step r;
    for (std::size_t i = 0; i < n; ++i) step(x[i], r, out);
    return r;
  }

  bool stale() const noexcept { return stale_; }
  // Distance in samples to the earlier copy of the newest repeated window (for the log).
  std::size_t lag() const noexcept { return lag_; }
  // Samples checked but not yet released (at most kHold).
  std::size_t held() const noexcept { return hold_size_; }
  // Throws away the samples not yet released (mic: the source's label changed, so audio from
  // before the change must not come out under the new label). Returns how many. The history,
  // and a stale state, stay as they are.
  std::size_t drop_held() noexcept {
    const std::size_t n = hold_size_;
    hold_head_ = hold_size_ = 0;
    return n;
  }

  void reset() noexcept {
    hist_.clear();
    loop_.clear();
    std::memset(win_, 0, sizeof win_);
    std::memset(hashes_, 0, sizeof hashes_);
    std::memset(bits_, 0, sizeof bits_);
    total_ = 0;
    h_ = 0;
    matches_ = fresh_run_ = lag_ = 0;
    hold_head_ = hold_size_ = 0;
    stale_ = false;
  }

 private:
  void step(std::int16_t v, Step& r, std::int16_t* out) noexcept {
    const std::uint64_t t = total_++;
    const auto u = static_cast<std::uint16_t>(v);
    const std::uint16_t old = win_[t % kWindow];
    win_[t % kWindow] = u;
    h_ = h_ * detail::kBase + u;
    if (t >= kWindow) h_ -= old * kBaseW;
    bool matched = false;
    if (t + 1 >= kWindow) {
      const std::uint64_t key = detail::mix(h_);
      std::uint32_t pos = 0;
      if (hist_.find(key, &pos)) {
        matched = true;
        lag_ = static_cast<std::uint32_t>(t) - pos;
      } else if (stale_ && loop_.find(key, nullptr)) {
        matched = true;
      }
      const std::size_t slot = t % kHistory;
      if (t >= kHistory + kWindow - 1) hist_.erase(hashes_[slot]);  // the window ending kHistory back
      hashes_[slot] = key;
      hist_.insert(key, static_cast<std::uint32_t>(t));
      if (stale_ && matched) loop_.insert(key, static_cast<std::uint32_t>(t));  // full: the snapshot stays
    }
    const std::size_t b = t % kSpan;
    if (bits_[b]) --matches_;
    bits_[b] = matched;
    if (matched) ++matches_;

    if (!stale_) {
      if (matches_ >= kStaleMatches) {
        stale_ = true;
        r.to_stale = true;
        r.dropped += hold_size_ + 1;  // what was held, and this sample
        hold_head_ = hold_size_ = 0;
        fresh_run_ = 0;
        loop_.clear();  // the stale stretch: every window in the history now
        const std::uint64_t first = t + 1 >= kHistory + kWindow - 1 ? t + 1 - kHistory : kWindow - 1;
        for (std::uint64_t p = first; p <= t; ++p) loop_.insert(hashes_[p % kHistory], static_cast<std::uint32_t>(p));
        return;
      }
      if (hold_size_ == kHold) {
        out[r.released++] = hold_[hold_head_];
        hold_head_ = (hold_head_ + 1) % kHold;
        --hold_size_;
      }
      hold_[(hold_head_ + hold_size_) % kHold] = v;
      ++hold_size_;
      return;
    }
    ++r.dropped;
    fresh_run_ = matched ? 0 : fresh_run_ + 1;
    if (fresh_run_ >= kFreshAgain) {
      stale_ = false;
      r.to_fresh = true;
      fresh_run_ = 0;
      loop_.clear();
    }
  }

  static constexpr std::uint64_t kBaseW = detail::pow_base(kWindow);

  detail::KeyCount<8192> hist_;  // windows of the last kHistory samples
  detail::KeyCount<8192> loop_;  // windows of the stale stretch
  std::uint16_t win_[kWindow] = {};
  std::uint64_t hashes_[kHistory] = {};
  bool bits_[kSpan] = {};
  std::int16_t hold_[kHold] = {};
  std::uint64_t total_ = 0;
  std::uint64_t h_ = 0;
  std::size_t matches_ = 0;
  std::size_t fresh_run_ = 0;
  std::size_t lag_ = 0;
  std::size_t hold_head_ = 0, hold_size_ = 0;
  bool stale_ = false;
};

} // namespace po::repeat
