// po_ring: reads the microphone ring (/po_mic, read only) for tests.
//
//   po_ring newest            "newest seq=<S> epoch=<E> writer=<pid> ok=<0|1> replay_end=<S>" (the
//                             last block written, and the last seq of the clip that plays, or 0)
//   po_ring dump <from> <n>   "block seq=<S> epoch=<E> first=<V>" for each of blocks <from> to
//                             <from>+<n>-1 still in the ring; <V> is the block's first sample,
//                             which test feeders use as a counter
// Prints no time stamps.
#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "common/proto.h"
#include "qnx/qnx.hpp"

namespace proto = po::proto;

int main(int argc, char** argv) {
  int e = 0;
  const proto::Ring* r = po::qnx::open_ring(proto::kMicRing, e);
  if (!r) {
    std::printf("po_ring: %s not opened errno=%d (%s)\n", proto::kMicRing, e, std::strerror(e));
    return 2;
  }
  if (argc == 2 && std::strcmp(argv[1], "newest") == 0) {
    const std::uint64_t next = r->h.next.load();
    po::core::Block b{};
    std::uint32_t epoch = 0;
    const bool ok = next > 0 && proto::ring_read(*r, next - 1, b, &epoch);
    std::printf("newest seq=%llu epoch=%u writer=%d ok=%d replay_end=%llu\n",
                static_cast<unsigned long long>(next ? next - 1 : 0), epoch, r->h.writer_pid.load(), ok ? 1 : 0,
                static_cast<unsigned long long>(r->h.replay_end.load()));
    return ok ? 0 : 1;
  }
  if (argc == 4 && std::strcmp(argv[1], "dump") == 0) {
    const std::uint64_t from = std::strtoull(argv[2], nullptr, 10);
    const std::uint64_t n = std::strtoull(argv[3], nullptr, 10);
    for (std::uint64_t s = from; s < from + n; ++s) {
      po::core::Block b{};
      std::uint32_t epoch = 0;
      if (proto::ring_read(*r, s, b, &epoch)) {
        std::printf("block seq=%llu epoch=%u first=%d\n", static_cast<unsigned long long>(s), epoch, b.samples[0]);
      }
    }
    return 0;
  }
  std::fprintf(stderr, "usage: po_ring newest | dump <from> <n>\n");
  return 2;
}
