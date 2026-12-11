// po_refmon: watches what the stereo plays, for tests. It reads the stereo's ring (/po_ref,
// read only: every block tunes plays, after its duck gain) and the duck flag the listener
// sets in /po_dir, block by block. It prints sound levels and counts of our own program's
// blocks, never a time.
//
//   po_refmon <blocks>
//
// Follows the ring from its newest block until <blocks> new blocks were seen, then prints one
// line for each run of blocks with the same duck flag, the same loudness and the same writer:
//   seg blocks=<n> duck=<0|1> sound=<0|1> writer=<pid> rms_db=<median dBFS of the run>
// and a summary:
//   refmon blocks=<n> missed=<m> silent=<s> sound=<l> duck_on=<d> writers=<w>
// A silent block is one whose samples are all zero (tunes had nothing to play). rms_db is
// 20*log10(rms/32768), rounded to 0.1 dB. The duck flag is read when the block is read, so a
// block at a change of the flag can be counted with the run before or after it.
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <unistd.h>
#include <vector>

#include "common/proto.h"
#include "qnx/qnx.hpp"

namespace proto = po::proto;

namespace {

struct Seg {
  std::uint64_t blocks = 0;
  unsigned duck = 0;
  bool sound = false;
  std::int32_t writer = 0;
  std::vector<double> db;
};

void print_seg(Seg& s) {
  if (s.blocks == 0) return;
  double med = -999.0;
  if (!s.db.empty()) {
    std::sort(s.db.begin(), s.db.end());
    med = s.db[s.db.size() / 2];
  }
  std::printf("seg blocks=%llu duck=%u sound=%d writer=%d rms_db=%.1f\n", static_cast<unsigned long long>(s.blocks),
              s.duck, s.sound ? 1 : 0, s.writer, med);
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 2) {
    std::fprintf(stderr, "usage: po_refmon <blocks>\n");
    return 2;
  }
  const std::uint64_t want = std::strtoull(argv[1], nullptr, 10);
  int e = 0;
  const proto::Ring* r = po::qnx::open_ring(proto::kRefRing, e);
  if (!r) {
    std::printf("po_refmon: %s not opened errno=%d (%s)\n", proto::kRefRing, e, std::strerror(e));
    return 2;
  }
  const proto::Dir* dir = po::qnx::open_dir(false, e);
  if (!dir) std::printf("po_refmon: /po_dir not opened errno=%d (%s): duck shown as 0\n", e, std::strerror(e));
  std::uint64_t seq = r->h.next.load();
  std::uint64_t seen = 0, missed = 0, silent = 0, sound = 0, duck_on = 0, writers = 0, idle = 0;
  std::int32_t last_writer = -1;
  Seg cur;
  while (seen < want) {
    const std::uint64_t next = r->h.next.load();
    if (seq >= next) {
      // Nothing new: give up after about 10 s with no block (the stereo is gone).
      if (++idle > 1250) {
        std::printf("po_refmon: no new block in the ring; stopping\n");
        break;
      }
      usleep(8'000);
      continue;
    }
    idle = 0;
    if (next - seq > proto::kRingSlots) {  // fell behind: those blocks were overwritten
      missed += next - seq - proto::kRingSlots;
      seq = next - proto::kRingSlots;
    }
    po::core::Block b{};
    if (!proto::ring_read(*r, seq, b)) {
      ++missed;
      ++seq;
      continue;
    }
    ++seq;
    ++seen;
    const unsigned duck = dir ? dir->duck.load() : 0u;
    const std::int32_t writer = r->h.writer_pid.load();
    if (writer != last_writer) {
      ++writers;
      last_writer = writer;
    }
    double sum = 0.0;
    bool any = false;
    for (std::size_t i = 0; i < po::core::kBlockSamples; ++i) {
      const double v = b.samples[i];
      sum += v * v;
      any = any || b.samples[i] != 0;
    }
    any ? ++sound : ++silent;
    if (duck) ++duck_on;
    if (cur.blocks == 0 || cur.duck != duck || cur.sound != any || cur.writer != writer) {
      print_seg(cur);
      cur = Seg{};
      cur.duck = duck;
      cur.sound = any;
      cur.writer = writer;
    }
    ++cur.blocks;
    if (any) {
      const double rms = std::sqrt(sum / static_cast<double>(po::core::kBlockSamples));
      cur.db.push_back(std::round(200.0 * std::log10(rms / 32768.0)) / 10.0);
    }
  }
  print_seg(cur);
  std::printf("refmon blocks=%llu missed=%llu silent=%llu sound=%llu duck_on=%llu writers=%llu\n",
              static_cast<unsigned long long>(seen), static_cast<unsigned long long>(missed),
              static_cast<unsigned long long>(silent), static_cast<unsigned long long>(sound),
              static_cast<unsigned long long>(duck_on), static_cast<unsigned long long>(writers));
  return seen == want ? 0 : 1;
}
