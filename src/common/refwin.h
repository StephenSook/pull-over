// Read the stereo's own output back out of the reference ring for one time interval.
// tunes writes 1,024 samples per 64 ms tick and stamps each block with the tick time, so
// block k covers [stamp_k - P, stamp_k). mic (in MIXED mode) and listener both call this
// with the same rule, so a sample's value depends only on the ring, not on who asks.
#pragma once

#include "common/proto.h"

namespace po::refwin {

inline constexpr std::int64_t kSampleNs = core::kNanosecondsPerSecond / core::kSampleRate;  // 62,500 ns

// Fills out[0 .. kBlockSamples) with what the stereo produced over [end_ns - P, end_ns).
// A time inside two overlapping blocks takes the older one; a time in a gap takes the next
// block's first sample. Returns false if the interval is not fully covered yet.
inline bool window(const proto::Ring& r, std::int64_t end_ns, std::int16_t* out) noexcept {
  constexpr std::size_t kMaxBlocks = 4;
  static thread_local core::Block blk[kMaxBlocks];
  const std::int64_t start = end_ns - core::kBlockPeriodNs;
  const std::uint64_t next = r.h.next.load(std::memory_order_acquire);
  if (next < 2) return false;
  // Collect, newest first, the blocks that can hold samples of [start, end_ns).
  std::size_t n = 0;
  for (std::uint64_t seq = next - 1; seq >= 1 && n < kMaxBlocks; --seq) {
    if (!proto::ring_read(r, seq, blk[n])) return false;
    const bool too_old = blk[n].stamp_ns <= start;  // ends before the interval starts
    ++n;
    if (too_old) break;
  }
  if (n == 0 || blk[0].stamp_ns < end_ns) return false;  // the newest block must reach the end
  // blk[n-1] is the oldest; walk forward in time.
  std::size_t b = n - 1;
  for (std::size_t j = 0; j < core::kBlockSamples; ++j) {
    const std::int64_t t = start + static_cast<std::int64_t>(j) * kSampleNs;
    while (b > 0 && t >= blk[b].stamp_ns) --b;  // past this block's end: next block
    const std::int64_t first = blk[b].stamp_ns - core::kBlockPeriodNs;
    if (t < first && b == n - 1) return false;   // before the oldest block we hold
    const std::int64_t i = t < first ? 0 : (t - first) / kSampleNs;
    out[j] = blk[b].samples[i < static_cast<std::int64_t>(core::kBlockSamples) ? i : core::kBlockSamples - 1];
  }
  return true;
}

} // namespace po::refwin
