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
  // Reads up to `frames` frames, waiting at most `wait_ms` for the first. Returns the frames
  // read, 0 when none came in time, or a negative errno value. An overrun is recovered here
  // (the stream restarts) and counted in overruns().
  long read(std::int16_t* buf, std::size_t frames, int wait_ms) noexcept;
  // Writes `frames` frames, blocking while the device's buffer is full. Returns the frames
  // written or a negative errno value. An underrun is recovered here and counted.
  long write(const std::int16_t* buf, std::size_t frames) noexcept;
  void close() noexcept;
  bool is_open() const noexcept { return pcm_ != nullptr; }
  std::uint64_t overruns() const noexcept { return xruns_; }
  // The text for an error this class returned (libasound's own words when it has them).
  static const char* error_text(int err) noexcept;

 private:
  void* pcm_ = nullptr;
  bool capture_ = false;
  std::uint64_t xruns_ = 0;
};

} // namespace po::qnx
