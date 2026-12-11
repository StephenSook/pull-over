// Load a whole 16 kHz PCM16 WAV (mono, or stereo averaged to mono) into memory.
// Used by mic (replay clips, on its loader thread, never on the thread that takes the timer
// pulses) and tunes (the stereo's songs, at start). The block path never touches the file.
#pragma once

#include "core/audio.hpp"

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>

namespace po::wav {

inline std::uint32_t u32(const unsigned char* p) noexcept {
  return p[0] | (p[1] << 8) | (p[2] << 16) | (static_cast<std::uint32_t>(p[3]) << 24);
}
inline std::uint16_t u16(const unsigned char* p) noexcept { return static_cast<std::uint16_t>(p[0] | (p[1] << 8)); }

// Closes the file however load() leaves (a return, or a std::bad_alloc from a buffer).
struct FileCloser {
  std::FILE* f;
  ~FileCloser() {
    if (f) std::fclose(f);
  }
};

// Returns nullptr on success, or a short reason. A buffer that cannot be allocated throws
// std::bad_alloc; the file is closed either way (Codex round 4).
// A file larger than max_bytes is refused before anything is read (the caller's thread may
// be one that must not wait on a long read). mic: kClipMaxBytes; tunes: kSongMaxBytes.
inline constexpr std::size_t kClipMaxBytes = 4u << 20;   // about 2 minutes of 16 kHz mono
inline constexpr std::size_t kSongMaxBytes = 16u << 20;

inline const char* load(const char* path, std::vector<std::int16_t>& out, std::size_t max_bytes) {
  out.clear();
  // O_NONBLOCK: opening a FIFO with no writer, or a device, must not block the caller (mic's
  // only dispatch thread). Only a regular file is read.
  const int fd = ::open(path, O_RDONLY | O_NONBLOCK);
  if (fd == -1) return "cannot open file";
  struct stat st {};
  if (::fstat(fd, &st) != 0 || !S_ISREG(st.st_mode)) {
    ::close(fd);
    return "not a regular file";
  }
  if (static_cast<std::size_t>(st.st_size) > max_bytes) {
    ::close(fd);
    return "file too large";
  }
  std::FILE* f = ::fdopen(fd, "rb");
  if (!f) {
    ::close(fd);
    return "cannot open file";
  }
  const FileCloser closer{f};
  unsigned char hdr[12];
  const char* err = nullptr;
  unsigned channels = 0;
  if (std::fread(hdr, 1, 12, f) != 12 || std::memcmp(hdr, "RIFF", 4) || std::memcmp(hdr + 8, "WAVE", 4)) {
    err = "not a RIFF/WAVE file";
  }
  bool have_fmt = false;
  while (!err) {
    unsigned char ch[8];
    if (std::fread(ch, 1, 8, f) != 8) {
      err = "no data chunk";
      break;
    }
    const std::uint32_t size = u32(ch + 4);
    if (!std::memcmp(ch, "fmt ", 4)) {
      unsigned char fmt[16];
      if (size < 16 || std::fread(fmt, 1, 16, f) != 16) {
        err = "short fmt chunk";
        break;
      }
      channels = u16(fmt + 2);
      if (u16(fmt) != 1 || u16(fmt + 14) != 16 || u32(fmt + 4) != core::kSampleRate || (channels != 1 && channels != 2)) {
        err = "need PCM16 16 kHz mono or stereo";
        break;
      }
      have_fmt = true;
      if (std::fseek(f, static_cast<long>(size - 16 + (size & 1)), SEEK_CUR) != 0) err = "bad fmt chunk";
    } else if (!std::memcmp(ch, "data", 4)) {
      if (!have_fmt) {
        err = "data before fmt";
        break;
      }
      // The header's size is a claim: it must fit in what is left of the file (itself at
      // most max_bytes) before anything is allocated for it.
      const long at = std::ftell(f);
      if (at < 0 || static_cast<std::uint64_t>(size) > static_cast<std::uint64_t>(st.st_size) - static_cast<std::uint64_t>(at)) {
        err = "data chunk larger than the file";
        break;
      }
      const std::size_t frames = size / (2 * channels);
      std::vector<std::int16_t> raw(frames * channels);
      if (std::fread(raw.data(), 2 * channels, frames, f) != frames) {
        err = "short data chunk";
        break;
      }
      out.resize(frames);
      for (std::size_t i = 0; i < frames; ++i) {
        out[i] = channels == 1 ? raw[i] : static_cast<std::int16_t>((raw[2 * i] + raw[2 * i + 1]) / 2);
      }
      break;
    } else if (std::fseek(f, static_cast<long>(size + (size & 1)), SEEK_CUR) != 0) {
      err = "bad chunk";
    }
  }
  return err;
}

} // namespace po::wav
