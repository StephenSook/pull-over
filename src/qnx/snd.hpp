// QNX's sound stack (io-snd) through libasound, for mic (capture) and tunes (playback).
//
// libasound is loaded when a program first asks for sound (dlopen), not linked: every Pull
// Over program still starts in a boot image without the sound stack, and only the sound
// source or the stereo's sound output is unavailable there (ENOENT). Lane PO-SND,
// docs/lanes/po-snd.md.
#pragma once

#include <cstddef>
#include <cstdint>

namespace po::qnx {

class SndPcm {
 public:
  SndPcm() = default;
  SndPcm(const SndPcm&) = delete;
  SndPcm& operator=(const SndPcm&) = delete;
  ~SndPcm() { close(); }

  // Opens `device` (an ALSA name: hw:0,1 for the virtio card's capture, plughw:0,0 for its
  // playback) for 16-bit interleaved samples. Returns 0, or an errno value: ENOENT when
  // libasound is not in this image, otherwise the libasound error (see error_text()).
  int open(const char* device, bool capture, unsigned channels, unsigned rate, unsigned latency_us) noexcept;
  // Reads up to `frames` frames, waiting at most `wait_ms` for the first (capture is opened
  // non-blocking, so the read itself never waits). Returns the frames read, 0 when none came
  // in time, or a negative errno value. An overrun (EPIPE, ESTRPIPE) is recovered here (the
  // stream restarts, 0 is returned) and counted in overruns() once the recovery worked; a
  // failed recovery and any other error are returned uncounted.
  long read(std::int16_t* buf, std::size_t frames, int wait_ms) noexcept;
  // Writes all `frames` frames (a short write is continued), blocking while the device's
  // buffer is full. Returns the frames written or a negative errno value. An underrun
  // (EPIPE, ESTRPIPE) is recovered here and counted once the recovery worked; a failed recovery
  // and any other error are returned uncounted.
  long write(const std::int16_t* buf, std::size_t frames) noexcept;
  void close() noexcept;
  // Exchanges the two handles: an open device moves from one owner to another without being
  // closed and opened again (mic hands the device its check opened to the network thread).
  void swap(SndPcm& o) noexcept {
    void* p = pcm_;
    pcm_ = o.pcm_;
    o.pcm_ = p;
    const bool c = capture_;
    capture_ = o.capture_;
    o.capture_ = c;
    const unsigned ch = channels_;
    channels_ = o.channels_;
    o.channels_ = ch;
    const std::uint64_t x = xruns_;
    xruns_ = o.xruns_;
    o.xruns_ = x;
  }
  bool is_open() const noexcept { return pcm_ != nullptr; }
  std::uint64_t overruns() const noexcept { return xruns_; }
  // The text for an error this class returned (libasound's own words when it has them).
  static const char* error_text(int err) noexcept;

 private:
  void* pcm_ = nullptr;
  bool capture_ = false;
  unsigned channels_ = 1;
  std::uint64_t xruns_ = 0;
};

} // namespace po::qnx
