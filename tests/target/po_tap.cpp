// po_tap: records what the listener reads, block by block, for an offline replay on the host
// (tools/po_tapsim.cpp). A diagnostic, not part of the warning path: it only reads the
// shared-memory rings (/po_mic and /po_ref, read only), as the listener does.
//
//   po_tap <out-file> <blocks>
//
// For each new microphone block (in sequence) it reads the stereo's reference window with the
// listener's own rule (src/listener/main.cpp judge(): refwin::window at the block's stamp
// minus 128 ms) and keeps one record. Nothing is written to the file until the end, so the
// recorder does no file I/O while it records. The file is raw data for a private analysis: it
// carries our own processes' block stamps, so it is never committed (QNX licence 4.6(i)).
//
// Record (little-endian, packed): u64 seq, i64 stamp_ns, u32 epoch, u32 source, u32 ref_ok,
// i32 ref_writer, u64 mic_underruns, i16 mic[1024], i16 ref[1024]. The file starts with the
// 8 bytes "POTAP001".
// Prints one summary line of counts: blocks, missed (overwritten before read), ref_missing,
// stamp_gaps (a block more than 1.5 periods after the one before) and the mic underruns seen.
// It stops after <blocks> blocks, after 60 s with no new block (it can be started before the
// microphone has a source), or on SIGINT or SIGTERM; in every case it writes what it has.
// Exit 0 when <blocks> were recorded, 1 when it stopped early, 2 on a usage or open error.
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <unistd.h>
#include <vector>

#include "common/proto.h"
#include "common/refwin.h"
#include "qnx/qnx.hpp"

namespace proto = po::proto;
using po::core::kBlockPeriodNs;
using po::core::kBlockSamples;

namespace {

constexpr std::int64_t kRefDelayNs = 2 * kBlockPeriodNs;  // the listener's kRefDelayNs
constexpr std::int64_t kIdleNs = 60'000'000'000;           // no new block for this long: stop

volatile std::sig_atomic_t g_stop = 0;
void on_signal(int) { g_stop = 1; }

std::int64_t mono_ns() {
  timespec ts{};
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return static_cast<std::int64_t>(ts.tv_sec) * 1'000'000'000 + ts.tv_nsec;
}

#pragma pack(push, 1)
struct Record {
  std::uint64_t seq;
  std::int64_t stamp_ns;
  std::uint32_t epoch;
  std::uint32_t source;
  std::uint32_t ref_ok;
  std::int32_t ref_writer;
  std::uint64_t mic_underruns;
  std::int16_t mic[kBlockSamples];
  std::int16_t ref[kBlockSamples];
};
#pragma pack(pop)

}  // namespace

int main(int argc, char** argv) {
  if (argc != 3) {
    std::fprintf(stderr, "usage: po_tap <out-file> <blocks>\n");
    return 2;
  }
  const std::size_t want = std::strtoull(argv[2], nullptr, 10);
  if (want == 0 || want > 4000) {
    std::fprintf(stderr, "po_tap: blocks must be 1 to 4000\n");
    return 2;
  }
  // Below mic (70) and the listener (69), so the recorder never delays the warning path.
  po::qnx::set_fifo(40);
  int e = 0;
  const proto::Ring* mic = po::qnx::open_ring(proto::kMicRing, e);
  if (!mic) {
    std::printf("po_tap: %s not opened errno=%d (%s)\n", proto::kMicRing, e, std::strerror(e));
    return 2;
  }
  const proto::Ring* ref = po::qnx::open_ring(proto::kRefRing, e);
  if (!ref) std::printf("po_tap: %s not opened errno=%d: every reference recorded as missing\n", proto::kRefRing, e);
  std::FILE* out = std::fopen(argv[1], "wb");
  if (!out) {
    std::printf("po_tap: cannot open %s errno=%d\n", argv[1], errno);
    return 2;
  }
  std::vector<Record> recs;
  recs.reserve(want);
  std::uint64_t seq = mic->h.next.load();
  std::uint64_t missed = 0, ref_missing = 0, gaps = 0;
  std::signal(SIGINT, on_signal);
  std::signal(SIGTERM, on_signal);
  std::int64_t last_new = mono_ns();
  const std::uint64_t underruns0 = mic->h.underruns.load();
  std::int64_t last_stamp = 0;
  po::core::Block b{};
  while (recs.size() < want && !g_stop) {
    const std::uint64_t next = mic->h.next.load(std::memory_order_acquire);
    if (seq >= next) {
      if (mono_ns() - last_new > kIdleNs) break;
      usleep(2'000);
      continue;
    }
    last_new = mono_ns();
    if (next - seq > proto::kRingSlots - 4) {
      missed += next - 4 - seq;
      seq = next - 4;
    }
    std::uint32_t epoch = 0, source = 0;
    if (!proto::ring_read(*mic, seq, b, &epoch, &source)) {
      ++missed;
      ++seq;
      continue;
    }
    ++seq;
    Record r{};
    r.seq = b.seq;
    r.stamp_ns = b.stamp_ns;
    r.epoch = epoch;
    r.source = source;
    std::memcpy(r.mic, b.samples, sizeof r.mic);
    r.ref_writer = ref ? ref->h.writer_pid.load(std::memory_order_relaxed) : 0;
    r.ref_ok = ref && r.ref_writer != 0 && po::refwin::window(*ref, b.stamp_ns - kRefDelayNs, r.ref) ? 1u : 0u;
    if (!r.ref_ok) ++ref_missing;
    r.mic_underruns = mic->h.underruns.load(std::memory_order_relaxed);
    if (last_stamp != 0 && b.stamp_ns - last_stamp > kBlockPeriodNs * 3 / 2) ++gaps;
    last_stamp = b.stamp_ns;
    recs.push_back(r);
  }
  bool ok = std::fwrite("POTAP001", 1, 8, out) == 8;
  if (!recs.empty()) ok = ok && std::fwrite(recs.data(), sizeof(Record), recs.size(), out) == recs.size();
  ok = std::fclose(out) == 0 && ok;
  std::printf("po_tap blocks=%zu missed=%llu ref_missing=%llu stamp_gaps=%llu mic_underruns=%llu write=%s\n",
              recs.size(), static_cast<unsigned long long>(missed), static_cast<unsigned long long>(ref_missing),
              static_cast<unsigned long long>(gaps),
              static_cast<unsigned long long>(mic->h.underruns.load() - underruns0), ok ? "ok" : "failed");
  return ok && recs.size() == want ? 0 : 1;
}
