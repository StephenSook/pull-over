// po_snd: QNX's sound stack (io-snd) through our own libasound code (src/qnx/snd.cpp), the
// same code mic and tunes use. Lane PO-SND, docs/lanes/po-snd.md.
//
//   po_snd play <device> <freq_hz> <seconds>
//       Plays a sine tone (16 kHz mono, 16-bit, about -10 dBFS) to <device> (plughw:0,0 is
//       the virtio card's playback). Prints "po_snd play ... written=all underruns=U rc=0".
//   po_snd capture <device> <seconds> [<out.wav> [mixed]]
//       Captures 16 kHz stereo 16-bit from <device> (hw:0,1 is the virtio card's capture)
//       for a window of <seconds> from the first frame, mixes it to mono and counts it in
//       64 ms blocks of 1,024 samples, the blocks mic makes. Prints the block count beside
//       the count a window of that length holds and count=PASS or FAIL (within 3), the
//       overruns and the loudest sample; no frame counts and no timing figures (QNX licence
//       4.6(i)). Also the number of reads that returned audio and how many different sizes
//       they had (each read takes whatever is there, up to 256 frames, as mic's does). With
//       <out.wav>, writes the mono capture to a new file (mode 0600; an existing path or a
//       symlink is refused). With `mixed`, the reads ask for 256, 17, 64, 1, 200, 16, 100 and
//       255 frames in turn and wait at most 100 ms each, as mic's do (pieces of the sizes in
//       tests/host/test_repeat.cpp), so a check of the capture sees reads of many sizes
//       joined. Exit 0 when the count passes.
//
// Exit 0 pass, 1 fail, 2 usage or open error.
#include "qnx/qnx.hpp"
#include "qnx/snd.hpp"

#include <algorithm>
#include <cerrno>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <iterator>
#include <string_view>
#include <unistd.h>
#include <vector>

namespace {

constexpr unsigned kRate = 16000;
constexpr std::size_t kBlock = 1024;  // mic's block: 64 ms at 16 kHz

int usage() {
  std::fprintf(stderr,
               "usage: po_snd play <device> <freq_hz> <seconds>\n"
               "       po_snd capture <device> <seconds> [<out.wav> [mixed]]\n");
  return 2;
}

void put32(unsigned char* p, std::uint32_t v) {
  for (int i = 0; i < 4; ++i) p[i] = static_cast<unsigned char>(v >> (8 * i));
}

bool write_wav(const char* path, const std::vector<std::int16_t>& pcm) {
  unsigned char h[44] = {'R', 'I', 'F', 'F', 0, 0, 0, 0, 'W', 'A', 'V', 'E', 'f', 'm', 't', ' ',
                         16, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2, 0, 16, 0,
                         'd', 'a', 't', 'a', 0, 0, 0, 0};
  const std::uint32_t bytes = static_cast<std::uint32_t>(pcm.size() * 2);
  put32(h + 4, 36 + bytes);
  put32(h + 24, kRate);
  put32(h + 28, kRate * 2);
  put32(h + 40, bytes);
  // A new file only, never through a symlink: the capture can hold room audio.
  const int fd = ::open(path, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600);
  if (fd == -1) return false;
  FILE* f = fdopen(fd, "wb");
  if (!f) {
    ::close(fd);
    return false;
  }
  const bool ok = std::fwrite(h, 1, sizeof h, f) == sizeof h && std::fwrite(pcm.data(), 2, pcm.size(), f) == pcm.size();
  return std::fclose(f) == 0 && ok;
}

int play(const char* dev, double freq, int seconds) {
  po::qnx::SndPcm pcm;
  if (const int e = pcm.open(dev, false, 1, kRate, 200'000)) {
    std::printf("po_snd play device=%s rc=%d (%s)\n", dev, e, po::qnx::SndPcm::error_text(e));
    return 2;
  }
  std::int16_t buf[kBlock];
  const std::size_t total = static_cast<std::size_t>(seconds) * kRate;
  std::size_t done = 0;
  int rc = 0;
  while (done < total) {
    const std::size_t n = std::min(kBlock, total - done);
    for (std::size_t i = 0; i < n; ++i) {
      buf[i] = static_cast<std::int16_t>(10000.0 * std::sin(2.0 * M_PI * freq * static_cast<double>(done + i) / kRate));
    }
    const long w = pcm.write(buf, n);
    if (w < 0) {
      rc = static_cast<int>(-w);
      break;
    }
    done += static_cast<std::size_t>(w);
  }
  std::printf("po_snd play device=%s freq_hz=%.0f seconds=%d written=%s underruns=%llu rc=%d%s%s\n", dev, freq,
              seconds, done == total ? "all" : "short", static_cast<unsigned long long>(pcm.overruns()), rc,
              rc ? " " : "", rc ? po::qnx::SndPcm::error_text(rc) : "");
  return rc == 0 && done == total ? 0 : 1;
}

int capture(const char* dev, int seconds, const char* wav, bool mixed) {
  static constexpr std::size_t kSizes[] = {256, 17, 64, 1, 200, 16, 100, 255};
  po::qnx::SndPcm pcm;
  if (const int e = pcm.open(dev, true, 2, kRate, 100'000)) {
    std::printf("po_snd capture device=%s rc=%d (%s)\n", dev, e, po::qnx::SndPcm::error_text(e));
    return 2;
  }
  std::vector<std::int16_t> mono;
  mono.reserve(static_cast<std::size_t>(seconds + 1) * kRate);
  std::int16_t buf[256 * 2];
  std::int64_t first = 0;
  const std::int64_t window = static_cast<std::int64_t>(seconds) * 1'000'000'000;
  int rc = 0, empty = 0;
  int peak = 0;
  std::size_t reads = 0;
  bool size_seen[257] = {};
  for (;;) {
    const long n = mixed ? pcm.read(buf, kSizes[reads % 8], 100) : pcm.read(buf, 256, 500);
    if (n < 0) {
      rc = static_cast<int>(-n);
      break;
    }
    if (n == 0) {
      if (++empty >= (mixed ? 50 : 10)) {  // 5 s with nothing: the capture stalled
        rc = ETIMEDOUT;
        break;
      }
      continue;
    }
    empty = 0;
    ++reads;
    size_seen[n] = true;
    const std::int64_t now = po::qnx::now_ns();
    if (first == 0) first = now;
    for (long i = 0; i < n; ++i) {
      const int v = (buf[2 * i] + buf[2 * i + 1]) / 2;
      peak = std::max(peak, std::abs(v));
      mono.push_back(static_cast<std::int16_t>(v));
    }
    if (now - first >= window) break;
  }
  const std::size_t blocks = mono.size() / kBlock;
  const std::size_t expect = static_cast<std::size_t>(seconds) * kRate / kBlock;
  const bool count_ok = rc == 0 && blocks + 3 >= expect && blocks <= expect + 3;
  const bool wav_ok = !wav || write_wav(wav, mono);
  const auto sizes = static_cast<std::size_t>(std::count(std::begin(size_seen), std::end(size_seen), true));
  std::printf("po_snd capture device=%s channels=2 mixed_to=mono blocks=%zu window_blocks=%zu count=%s "
              "overruns=%llu reads=%zu read_sizes=%zu peak=%d wav=%s rc=%d%s%s\n",
              dev, blocks, expect, count_ok ? "PASS" : "FAIL", static_cast<unsigned long long>(pcm.overruns()), reads,
              sizes, peak,
              wav ? (wav_ok ? wav : "write-failed") : "none", rc, rc ? " " : "", rc ? po::qnx::SndPcm::error_text(rc) : "");
  return count_ok && wav_ok ? 0 : 1;
}

} // namespace

int main(int argc, char** argv) {
  if (argc < 4) return usage();
  const std::string_view cmd = argv[1];
  if (cmd == "play" && argc == 5) {
    const double freq = std::atof(argv[3]);
    const int seconds = std::atoi(argv[4]);
    if (freq <= 0 || freq >= kRate / 2 || seconds <= 0 || seconds > 600) return usage();
    return play(argv[2], freq, seconds);
  }
  if (cmd == "capture" && argc >= 4 && argc <= 6) {
    const int seconds = std::atoi(argv[3]);
    const bool mixed = argc == 6 && std::string_view(argv[5]) == "mixed";
    if (seconds <= 0 || seconds > 600 || (argc == 6 && !mixed)) return usage();
    return capture(argv[2], seconds, argc >= 5 ? argv[4] : nullptr, mixed);
  }
  return usage();
}
