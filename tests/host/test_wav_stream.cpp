// po::wav::Stream (src/common/wav.h): what tunes --stream reads a block at a time. Checked
// against po::wav::load() on the same files, and against files it must refuse.
#include "check.hpp"
#include "common/wav.h"
#include "core/replay.hpp"

#include <cstdint>
#include <cstdio>
#include <cerrno>
#include <cstdlib>
#include <string>
#include <unistd.h>
#include <vector>

using namespace po::test;

namespace {

void put32(std::string& s, std::uint32_t v) {
  for (int i = 0; i < 4; ++i) s.push_back(static_cast<char>((v >> (8 * i)) & 255));
}
void put16(std::string& s, std::uint16_t v) {
  s.push_back(static_cast<char>(v & 255));
  s.push_back(static_cast<char>(v >> 8));
}

// A PCM16 WAV with a JUNK chunk before fmt (as some tools write), then data. `extensible`
// writes the long form of the fmt chunk (tag 0xfffe with the PCM subtype).
std::string wave(const std::vector<std::int16_t>& samples, unsigned channels, std::uint32_t claimed = 0,
                 bool extensible = false) {
  std::string fmt, body;
  put16(fmt, extensible ? 0xfffe : 1);
  put16(fmt, static_cast<std::uint16_t>(channels));
  put32(fmt, 16000);
  put32(fmt, 16000 * 2 * channels);
  put16(fmt, static_cast<std::uint16_t>(2 * channels));
  put16(fmt, 16);
  if (extensible) {
    put16(fmt, 22);
    put16(fmt, 16);
    put32(fmt, channels == 1 ? 4 : 3);
    fmt += std::string("\x01\x00\x00\x00\x00\x00\x10\x00\x80\x00\x00\xaa\x00\x38\x9b\x71", 16);
  }
  for (auto v : samples) put16(body, static_cast<std::uint16_t>(v));
  std::string s = "RIFF";
  put32(s, static_cast<std::uint32_t>(4 + 8 + 2 + 8 + fmt.size() + 8 + body.size()));
  s += "WAVE";
  s += "JUNK";
  put32(s, 1);
  s += std::string("x\0", 2);
  s += "fmt ";
  put32(s, static_cast<std::uint32_t>(fmt.size()));
  s += fmt;
  s += "data";
  put32(s, claimed ? claimed : static_cast<std::uint32_t>(body.size()));
  s += body;
  return s;
}

std::string write_temp(const std::string& bytes) {
  char path[] = "/tmp/po_wav_stream_XXXXXX";
  const int fd = mkstemp(path);
  REQUIRE(fd != -1);
  REQUIRE(write(fd, bytes.data(), bytes.size()) == static_cast<ssize_t>(bytes.size()));
  close(fd);
  return path;
}

std::vector<std::int16_t> read_all(const std::string& path, std::size_t chunk) {
  po::wav::Stream s;
  REQUIRE(po::wav::open_stream(path.c_str(), s) == nullptr);
  std::vector<std::int16_t> out;
  std::vector<std::int16_t> buf(chunk);
  for (;;) {
    const long n = po::wav::read_stream(s, buf.data(), chunk);
    REQUIRE(n >= 0);
    if (n == 0) break;
    out.insert(out.end(), buf.begin(), buf.begin() + n);
  }
  po::wav::close_stream(s);
  return out;
}

// Whether the host replay tool's own WAV reader takes the file.
bool host_reads(const std::string& path) {
  std::FILE* f = std::fopen(path.c_str(), "rb");
  std::FILE* none = std::fopen("/dev/null", "w");
  REQUIRE(f != nullptr && none != nullptr);
  const int rc = po::core::replay(f, nullptr, none, none);
  std::fclose(f);
  std::fclose(none);
  return rc == 0;
}

}  // namespace

int main() {
  // Mono: every sample comes back, in blocks of 1024 and in odd-sized pieces, as load() reads it.
  std::vector<std::int16_t> mono(2500);
  for (std::size_t i = 0; i < mono.size(); ++i) mono[i] = static_cast<std::int16_t>(static_cast<int>(i * 37 % 65536) - 32768);
  const std::string m = write_temp(wave(mono, 1));
  std::vector<std::int16_t> loaded;
  CHECK(po::wav::load(m.c_str(), loaded, po::wav::kSongMaxBytes) == nullptr);
  CHECK(loaded == mono);
  CHECK(read_all(m, 1024) == mono);
  CHECK(read_all(m, 7) == mono);

  // Stereo: averaged to mono, as load() does.
  std::vector<std::int16_t> stereo;
  for (int i = 0; i < 1500; ++i) {
    stereo.push_back(static_cast<std::int16_t>(i));
    stereo.push_back(static_cast<std::int16_t>(-3 * i));
  }
  const std::string st = write_temp(wave(stereo, 2));
  CHECK(po::wav::load(st.c_str(), loaded, po::wav::kSongMaxBytes) == nullptr);
  CHECK(read_all(st, 1024) == loaded);
  CHECK(loaded.size() == 1500);

  // The extensible form of the same format is read too, as the host replay tool reads it.
  const std::string ext = write_temp(wave(stereo, 2, 0, true));
  CHECK(host_reads(ext));
  CHECK(po::wav::load(ext.c_str(), loaded, po::wav::kSongMaxBytes) == nullptr);
  CHECK(loaded.size() == 1500);
  CHECK(read_all(ext, 1024) == loaded);
  // An extensible file whose subtype is not PCM (here float) is refused.
  std::string other = wave(stereo, 2, 0, true);
  other[other.find(std::string("\x00\x00\xaa\x00\x38", 5)) - 7] = 3;
  const std::string flt = write_temp(other);

  // An extension that says it is longer than the chunk it is in is refused.
  std::string over = wave(stereo, 2, 0, true);
  over[over.find("fmt ") + 8 + 16] = 23;
  const std::string lng = write_temp(over);

  // Data that ends inside a stereo frame is refused, not cut to whole frames.
  std::vector<std::int16_t> odd = stereo;
  odd.push_back(7);
  const std::string cut = write_temp(wave(odd, 2));
  po::wav::Stream bad;
  for (const auto& p : {flt, lng, cut}) {
    CHECK(!host_reads(p));
    CHECK(po::wav::load(p.c_str(), loaded, po::wav::kSongMaxBytes) != nullptr);
    CHECK(po::wav::open_stream(p.c_str(), bad) != nullptr);
  }

  // A header that claims more data than the file holds is refused, as by load().
  po::wav::Stream s;
  const std::string big = write_temp(wave(mono, 1, 1u << 20));
  CHECK(po::wav::open_stream(big.c_str(), s) != nullptr);
  CHECK(s.fd == -1);
  // Not a WAV file at all.
  const std::string junk = write_temp(std::string(64, 'z'));
  CHECK(po::wav::open_stream(junk.c_str(), s) != nullptr);
  CHECK(po::wav::open_stream("/nonexistent/po/song.wav", s) != nullptr);

  // A file that stops being readable mid-song (the media disk's driver gone): the read fails
  // with -1, not a silent 0, so tunes can tell an outage from the end of a song.
  REQUIRE(po::wav::open_stream(m.c_str(), s) == nullptr);
  std::int16_t buf[1024];
  CHECK(po::wav::read_stream(s, buf, 1024) == 1024);
  close(s.fd);
  CHECK(po::wav::read_stream(s, buf, 1024) == -1);
  s.fd = -1;
  CHECK(po::wav::read_stream(s, buf, 1024) == -1);

  // A file that shrinks after it was opened ends before its header said: the samples that are
  // still there come back, then the read fails (EIO), so tunes treats it as a failure and
  // never as the normal end of a song.
  const std::string shrink = write_temp(wave(mono, 1));
  REQUIRE(po::wav::open_stream(shrink.c_str(), s) == nullptr);
  const off_t header = static_cast<off_t>(wave(mono, 1).size() - 2 * mono.size());
  REQUIRE(truncate(shrink.c_str(), header + 2 * 100) == 0);
  CHECK(po::wav::read_stream(s, buf, 1024) == 100);
  errno = 0;
  CHECK(po::wav::read_stream(s, buf, 1024) == -1);
  CHECK(errno == EIO);
  po::wav::close_stream(s);
  // Opened again, the header's size no longer fits the file, and it is refused.
  CHECK(po::wav::open_stream(shrink.c_str(), s) != nullptr);
  // Less than one whole frame left (2 bytes of a 4-byte stereo frame): a failure at once, not
  // a song that ends with zero samples.
  const std::string half = write_temp(wave(stereo, 2));
  REQUIRE(po::wav::open_stream(half.c_str(), s) == nullptr);
  REQUIRE(truncate(half.c_str(), static_cast<off_t>(wave(stereo, 2).size() - 2 * stereo.size()) + 2) == 0);
  errno = 0;
  CHECK(po::wav::read_stream(s, buf, 1024) == -1);
  CHECK(errno == EIO);
  po::wav::close_stream(s);

  // An unknown chunk with size 0xffffffff: its pad byte must not wrap the skip to 0 (which
  // would read the chunk's own bytes as headers). The skip leaves the file, so it is refused.
  std::string wrap = wave(mono, 1);
  const std::size_t junk_size_at = 4 + 4 + 4 + 4;  // RIFF, size, WAVE, "JUNK"
  for (int i = 0; i < 4; ++i) wrap[junk_size_at + i] = static_cast<char>(0xff);
  const std::string wr = write_temp(wrap);
  const char* why = po::wav::open_stream(wr.c_str(), s);
  CHECK(why != nullptr && std::string(why) == "bad chunk");
  CHECK(s.fd == -1);

  for (const auto& p : {m, st, ext, flt, lng, cut, big, junk, shrink, half, wr}) std::remove(p.c_str());
  return result();
}
