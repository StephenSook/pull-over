// Input that repeats itself exactly: what the virtio sound card hands the guest once the Mac
// side of QEMU's D-Bus audio is gone.
//
// QEMU v11.1.4 audio/dbusaudio.c dbus_read returns the requested size without filling the
// buffer when no listener answers, so QEMU's input buffer (480 frames, its
// DBUS_DEFAULT_AUDIO_NSAMPLES) is handed to the guest again and again: the last 30 ms of real
// audio, looped. A trial run raised SIREN again and again that way after the Mac side stopped
// (evidence/io-snd-live/trials/live-trial-siren-stream.jsonl). A microphone never repeats a
// run of samples exactly, so a run of at least kStaleRun samples that each equal the sample
// one fixed lag earlier (a lag of 1 to kHistory samples) means no fresh audio. Exact digital
// silence repeats too, and is also judged no fresh audio. Host-tested (tests/host/test_repeat.cpp);
// used by mic's sound source (src/mic/main.cpp snd_step). Lane PO-SND, docs/lanes/po-snd.md.
#pragma once

#include <cstddef>
#include <cstdint>

namespace po::repeat {

class Detector {
 public:
  static constexpr std::size_t kHistory = 4096;  // samples kept to compare with (256 ms at 16 kHz)
  static constexpr std::size_t kStaleRun = 512;  // a repeating run this long is stale (32 ms)
  static constexpr std::size_t kMinSearch = 32;  // shorter reads only extend a known run
  static constexpr std::size_t kMaxChunk = 1024;  // the most samples one feed() may carry

  // Feeds the next `n` samples (n <= kMaxChunk) and returns true when they belong to a stale
  // run: every one equals the sample `lag()` earlier, and the run is at least kStaleRun long.
  bool feed(const std::int16_t* x, std::size_t n) noexcept {
    if (n == 0) return stale();
    if (n > kMaxChunk) n = kMaxChunk;
    if (lag_ != 0 && matches(x, n, lag_)) {
      run_ += n;
    } else {
      lag_ = n >= kMinSearch ? search(x, n) : 0;
      run_ = lag_ != 0 ? n : 0;
    }
    for (std::size_t i = 0; i < n; ++i) ring_[(total_ + i) % kHistory] = x[i];
    total_ += n;
    return stale();
  }

  bool stale() const noexcept { return run_ >= kStaleRun; }
  std::size_t lag() const noexcept { return lag_; }
  void reset() noexcept { total_ = run_ = lag_ = 0; }

 private:
  // Every x[i] equals the sample `lag` earlier: for i < lag that sample is in the history ring,
  // for i >= lag it is earlier in x itself.
  bool matches(const std::int16_t* x, std::size_t n, std::size_t lag) const noexcept {
    if (lag == 0 || lag > kHistory || lag > total_) return false;
    const std::size_t from_ring = lag < n ? lag : n;
    for (std::size_t i = 0; i < from_ring; ++i) {
      if (x[i] != ring_[(total_ + i - lag) % kHistory]) return false;
    }
    for (std::size_t i = lag; i < n; ++i) {
      if (x[i] != x[i - lag]) return false;
    }
    return true;
  }

  std::size_t search(const std::int16_t* x, std::size_t n) const noexcept {
    const std::size_t most = total_ < kHistory ? static_cast<std::size_t>(total_) : kHistory;
    for (std::size_t lag = 1; lag <= most; ++lag) {
      if (ring_[(total_ - lag) % kHistory] == x[0] && matches(x, n, lag)) return lag;
    }
    return 0;
  }

  std::int16_t ring_[kHistory] = {};
  std::uint64_t total_ = 0;
  std::size_t run_ = 0;
  std::size_t lag_ = 0;
};

} // namespace po::repeat
