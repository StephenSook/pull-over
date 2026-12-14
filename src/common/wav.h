// Load a whole 16 kHz PCM16 WAV (mono, or stereo averaged to mono) into memory.
// Used by mic (replay clips, on its loader thread, never on the thread that takes the timer
// pulses) and tunes (the stereo's songs, at start). The block path never touches the file.
// Stream (below) is the other way, for tunes --stream: a block at a time from the file.
#pragma once

#include "core/audio.hpp"

#include <cerrno>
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

// Checks a "fmt " chunk of `size` bytes from its first n (16 to kFmtMax): PCM16 at 16 kHz, mono or
// stereo, in the plain form (tag 1) or the extensible one (tag 0xfffe with the PCM subtype).
// nullptr and `channels` when they fit, or a short reason. core/replay.cpp, the host replay
// tool's reader, takes the same two forms.
inline constexpr std::size_t kFmtMax = 40;
inline const char* check_fmt(const unsigned char* fmt, std::size_t n, std::uint32_t size, unsigned& channels) noexcept {
  static constexpr unsigned char kPcm[16] = {0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x10, 0x00,
                                             0x80, 0x00, 0x00, 0xaa, 0x00, 0x38, 0x9b, 0x71};
  const bool pcm = u16(fmt) == 1 || (u16(fmt) == 0xfffe && n == kFmtMax && u16(fmt + 16) >= 22 &&
                                     18u + u16(fmt + 16) <= size && u16(fmt + 18) == 16 &&
                                     !std::memcmp(fmt + 24, kPcm, sizeof kPcm));
  channels = u16(fmt + 2);
  if (!pcm || u16(fmt + 14) != 16 || u32(fmt + 4) != core::kSampleRate || (channels != 1 && channels != 2)) {
    return "need PCM16 16 kHz mono or stereo";
  }
  return nullptr;
}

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
      unsigned char fmt[kFmtMax];
      const std::size_t n = size < kFmtMax ? size : kFmtMax;
      if (size < 16 || std::fread(fmt, 1, n, f) != n) {
        err = "short fmt chunk";
        break;
      }
      if ((err = check_fmt(fmt, n, size, channels)) != nullptr) break;
      have_fmt = true;
      if (std::fseek(f, static_cast<long>(size - n + (size & 1)), SEEK_CUR) != 0) err = "bad fmt chunk";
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
      if (size % (2 * channels) != 0) {
        err = "data chunk ends inside a frame";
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

// A song read one block at a time from its file (tunes --stream), never loaded whole, so the
// music lasts only as long as the disk the file is on. The header is checked as load() does.
struct Stream {
  int fd = -1;
  unsigned channels = 0;
  std::uint64_t left = 0;   // data-chunk bytes not read yet
  bool truncated = false;   // the file ended before its header said: the next read fails
};

inline void close_stream(Stream& s) noexcept {
  if (s.fd != -1) ::close(s.fd);
  s = Stream{};
}

// Reads exactly n bytes, or fails. A short read at the end of the file is "truncated".
inline const char* read_exact(int fd, void* p, std::size_t n) noexcept {
  auto* b = static_cast<unsigned char*>(p);
  while (n > 0) {
    const ssize_t r = ::read(fd, b, n);
    if (r == 0) return "truncated header";
    if (r < 0) return "read failed";
    b += r;
    n -= static_cast<std::size_t>(r);
  }
  return nullptr;
}

// Moves fd forward by n bytes, counted in 64 bits (a chunk size of 0xffffffff plus its pad
// byte must not wrap to 0), and only within the file. False if that would leave the file.
inline bool skip(int fd, std::uint64_t n, const struct stat& st) noexcept {
  const off_t at = ::lseek(fd, 0, SEEK_CUR);
  if (at < 0 || n > static_cast<std::uint64_t>(st.st_size) - static_cast<std::uint64_t>(at)) return false;
  return ::lseek(fd, static_cast<off_t>(n), SEEK_CUR) != -1;
}

// Opens path and leaves the file at its data chunk. nullptr on success, or a short reason.
inline const char* open_stream(const char* path, Stream& s) noexcept {
  close_stream(s);
  const int fd = ::open(path, O_RDONLY | O_NONBLOCK);
  if (fd == -1) return "cannot open file";
  struct stat st {};
  if (::fstat(fd, &st) != 0 || !S_ISREG(st.st_mode)) {
    ::close(fd);
    return "not a regular file";
  }
  unsigned char hdr[12];
  const char* err = read_exact(fd, hdr, 12);
  if (!err && (std::memcmp(hdr, "RIFF", 4) || std::memcmp(hdr + 8, "WAVE", 4))) err = "not a RIFF/WAVE file";
  unsigned channels = 0;
  while (!err) {
    unsigned char ch[8];
    if ((err = read_exact(fd, ch, 8)) != nullptr) break;
    const std::uint32_t size = u32(ch + 4);
    if (!std::memcmp(ch, "fmt ", 4)) {
      unsigned char fmt[kFmtMax];
      const std::size_t n = size < kFmtMax ? size : kFmtMax;
      if (size < 16 || read_exact(fd, fmt, n) != nullptr) {
        err = "short fmt chunk";
        break;
      }
      if ((err = check_fmt(fmt, n, size, channels)) != nullptr) break;
      if (!skip(fd, static_cast<std::uint64_t>(size) - n + (size & 1), st)) err = "bad fmt chunk";
    } else if (!std::memcmp(ch, "data", 4)) {
      if (channels == 0) {
        err = "data before fmt";
        break;
      }
      const off_t at = ::lseek(fd, 0, SEEK_CUR);
      if (at < 0 || static_cast<std::uint64_t>(size) > static_cast<std::uint64_t>(st.st_size) - static_cast<std::uint64_t>(at)) {
        err = "data chunk larger than the file";
        break;
      }
      if (size % (2 * channels) != 0) {
        err = "data chunk ends inside a frame";
        break;
      }
      s.fd = fd;
      s.channels = channels;
      s.left = size;
      return nullptr;
    } else if (!skip(fd, static_cast<std::uint64_t>(size) + (size & 1), st)) {
      err = "bad chunk";
    }
  }
  ::close(fd);
  return err;
}

// Reads up to n mono samples into out. Returns the number read (0 at the end of the song),
// or -1 with errno set when the read itself failed (for example, the disk driver is gone). A
// file that ends before its header said (it shrank after it was opened) is a failure too
// (EIO): the samples that came are returned, and the next call fails.
inline long read_stream(Stream& s, std::int16_t* out, std::size_t n) noexcept {
  if (s.fd == -1) {
    errno = EBADF;
    return -1;
  }
  if (s.truncated) {
    errno = EIO;
    return -1;
  }
  std::int16_t raw[2 * 1024];
  const std::size_t frame = 2u * s.channels;
  std::size_t want = n < 1024 ? n : 1024;
  if (static_cast<std::uint64_t>(want) * frame > s.left) want = static_cast<std::size_t>(s.left / frame);
  std::size_t got = 0;  // bytes
  while (got < want * frame) {
    const ssize_t r = ::read(s.fd, reinterpret_cast<unsigned char*>(raw) + got, want * frame - got);
    if (r < 0) return -1;
    if (r == 0) {  // the file ended before its header said
      if (got == 0) {
        errno = EIO;
        return -1;
      }
      s.truncated = true;
      break;
    }
    got += static_cast<std::size_t>(r);
  }
  const std::size_t frames = got / frame;
  if (s.truncated && frames == 0) {  // less than one whole frame came: fail now, not as an end
    errno = EIO;
    return -1;
  }
  s.left = s.truncated ? 0 : s.left - got;
  for (std::size_t i = 0; i < frames; ++i) {
    out[i] = s.channels == 1 ? raw[i] : static_cast<std::int16_t>((raw[2 * i] + raw[2 * i + 1]) / 2);
  }
  return static_cast<long>(frames);
}

} // namespace po::wav
