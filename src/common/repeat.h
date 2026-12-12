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
//  - When at least 384 of the last 512 samples end a repeated window, the input is stale.
//  - Samples are released only after 640 newer samples have been checked, so no sample of an
//    exact, contiguous loop is released before the loop is found (it is found at most 415
//    samples after the loop's first repetition starts, given enough matching history before it).
//  - Once stale, input is fresh again only after 2048 samples in a row whose windows occur
//    neither in the last 4096 samples nor in the stale stretch (all the windows in the history
//    when it went stale, and the repeated windows seen since, as long as the table has room: it
//    stops taking new ones at 6,144 keys and keeps the ones it has). A loop that comes back, or
//    is entered at another point, matches and starts the count again.
//  - Samples lost between two reads (a capture overrun, which mic's read recovers and counts)
//    are a gap: mic calls discontinuity(). What is held is dropped, the next window starts
//    after the gap (none spans it), and a stale input starts its 2048-sample count again. So a
//    released sample always has 640 checked samples after it with no gap among them.
//
// Known limits: a loop that skips samples may not be detected unless each skip is reported as a
// gap (some are: cases 3 and 4), and a loop whose samples change in every 32-sample window is not
// detected at all. A reported gap drops what is held, but samples already released stay queued,
// so one block can span the gap and carry some replay before the loop is found. Three such
// streams are host test cases 11, 12 and 19: 64-sample reads that each skip one sample, after
// fresh audio, are never found stale; 16-sample reads that each skip one sample, after a stale
// stretch, are judged fresh again; a change in every window is judged fresh again.
// What the guest's path does: QEMU v11.1.4 keeps its last buffer when no listener answers
// (audio/dbusaudio.c dbus_read) and hands it on in order from a ring of exactly that size, never
// writing over samples not yet taken (audio/audio-mixeng-be.c audio_generic_run_buffer_in). A
// capture through io-snd with the Mac side killed, read in pieces of 1 to 256 frames, kept the
// 480-sample period in every block to the end, with no overrun (evidence/io-snd/
// loss-replay-capture-r4b.log). It is not bit-exact: a filter in the guest's path (most likely a
// rate conversion; which stage is not verified) changes a few samples per cycle by 1 from the
// cycle before (one in about 2,000). Each such change breaks at most 32 windows, so the loop is
// still found and stays stale (host test case 18).
// Each released sample keeps the arrival time it was fed with (feed() with times), however long
// it was held.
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

  // insert() for a set: a key already there keeps its count (and its position), so a count
  // never grows without bound on a table that is only cleared, never erased from.
  bool add(std::uint64_t key, std::uint32_t pos) noexcept {
    std::size_t i = home(key);
    for (; e_[i].count != 0; i = (i + 1) & (Cap - 1)) {
      if (e_[i].key == key) return true;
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
    for (std::size_t i = 0; i < n; ++i) step(x[i], 0, r, out, nullptr);
    return r;
  }
  // The same, with each sample's arrival time (`when`, one per sample): a released sample comes
  // out with its own arrival time in `out_when`, however long it was held (mic: a capture that
  // stalled must not make held samples look new).
  Step feed(const std::int16_t* x, const std::int64_t* when, std::size_t n, std::int16_t* out,
            std::int64_t* out_when) noexcept {
    Step r;
    for (std::size_t i = 0; i < n; ++i) step(x[i], when[i], r, out, out_when);
    return r;
  }

  // Samples were lost between the samples fed so far and the next ones (mic: a capture overrun
  // that the read recovered). Drops what is held (a held sample must have kHold checked
  // samples after it with no gap among them) and returns how many; the next window starts
  // after the gap; a stale input needs kFreshAgain samples in a row after it to be fresh again.
  std::size_t discontinuity() noexcept {
    const std::size_t n = hold_size_;
    hold_head_ = hold_size_ = 0;
    run_ = 0;
    h_ = 0;
    fresh_run_ = 0;
    return n;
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
    std::memset(valid_, 0, sizeof valid_);
    std::memset(bits_, 0, sizeof bits_);
    total_ = 0;
    run_ = 0;
    h_ = 0;
    matches_ = fresh_run_ = lag_ = 0;
    hold_head_ = hold_size_ = 0;
    stale_ = false;
  }

 private:
  void step(std::int16_t v, std::int64_t when, Step& r, std::int16_t* out, std::int64_t* out_when) noexcept {
    const std::uint64_t t = total_++;
    const auto u = static_cast<std::uint16_t>(v);
    // The rolling window covers the samples since the last gap only.
    const std::uint16_t old = win_[run_ % kWindow];
    win_[run_ % kWindow] = u;
    h_ = h_ * detail::kBase + u;
    if (run_ >= kWindow) h_ -= old * kBaseW;
    ++run_;
    const bool windowed = run_ >= kWindow;
    bool matched = false;
    const std::size_t slot = t % kHistory;
    std::uint64_t key = 0;
    if (windowed) {
      key = detail::mix(h_);
      std::uint32_t pos = 0;
      if (hist_.find(key, &pos)) {
        matched = true;
        lag_ = static_cast<std::uint32_t>(t) - pos;
      } else if (stale_ && loop_.find(key, nullptr)) {
        matched = true;
      }
    }
    if (valid_[slot]) hist_.erase(hashes_[slot]);  // the window that ended kHistory samples back
    valid_[slot] = windowed;
    if (windowed) {
      hashes_[slot] = key;
      hist_.insert(key, static_cast<std::uint32_t>(t));
      if (stale_ && matched) loop_.add(key, static_cast<std::uint32_t>(t));  // full: the snapshot stays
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
        const std::uint64_t first = t + 1 >= kHistory ? t + 1 - kHistory : 0;
        for (std::uint64_t p = first; p <= t; ++p) {
          if (valid_[p % kHistory]) loop_.add(hashes_[p % kHistory], static_cast<std::uint32_t>(p));
        }
        return;
      }
      if (hold_size_ == kHold) {
        if (out_when) out_when[r.released] = hold_when_[hold_head_];
        out[r.released++] = hold_[hold_head_];
        hold_head_ = (hold_head_ + 1) % kHold;
        --hold_size_;
      }
      const std::size_t at = (hold_head_ + hold_size_) % kHold;
      hold_[at] = v;
      hold_when_[at] = when;
      ++hold_size_;
      return;
    }
    ++r.dropped;
    if (!windowed) return;  // just after a gap: no window yet, so no evidence either way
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
  detail::KeyCount<8192> loop_;  // windows of the stale stretch (a set)
  std::uint16_t win_[kWindow] = {};
  std::uint64_t hashes_[kHistory] = {};
  bool valid_[kHistory] = {};  // hashes_[slot] is in hist_ (no window ends where a gap was)
  bool bits_[kSpan] = {};
  std::int16_t hold_[kHold] = {};
  std::int64_t hold_when_[kHold] = {};
  std::uint64_t total_ = 0;
  std::uint64_t run_ = 0;  // samples since the last gap (or reset)
  std::uint64_t h_ = 0;
  std::size_t matches_ = 0;
  std::size_t fresh_run_ = 0;
  std::size_t lag_ = 0;
  std::size_t hold_head_ = 0, hold_size_ = 0;
  bool stale_ = false;
};

} // namespace po::repeat
