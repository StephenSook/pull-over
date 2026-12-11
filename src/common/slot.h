// The classifier's place in /po_dir: the pid the listener accepts hello from, and a
// generation. Plain C++20 atomics (no QNX headers), so tests/target/po_slot.cpp checks the
// logic on the Mac too.
//
// - publish: the root-started classifier bumps the generation (never 0) and stores its pid,
//   then sends the generation in its hello. Written while root; it unmaps /po_dir before
//   dropping to uid 1000.
// - admits: hello binds only when the pid AND the generation match the slot.
// - clear_if: when procmgr reports a pid dead, the listener clears the slot with a
//   compare-exchange, so only the dead pid's own entry goes (a newer classifier that
//   already published is left alone). A process that later reuses that pid finds the slot
//   empty.
// Known limit (docs/SECURITY.md): /po_dir is readable by everyone, so the generation is not
// a secret. It stops a reused or stale pid from binding by accident; the clear on death is
// what closes the reuse window while the listener runs.
#pragma once

#include <atomic>
#include <cstdint>

namespace po::proto {

struct ClassifierSlot {
  std::atomic<std::int32_t> pid;
  std::atomic<std::uint32_t> gen;
};

inline std::uint32_t slot_publish(ClassifierSlot& s, std::int32_t pid) noexcept {
  std::uint32_t g = s.gen.fetch_add(1, std::memory_order_acq_rel) + 1;
  if (g == 0) g = s.gen.fetch_add(1, std::memory_order_acq_rel) + 1;  // 0 means "none"
  s.pid.store(pid, std::memory_order_release);
  return g;
}

inline bool slot_admits(const ClassifierSlot& s, std::int32_t pid, std::uint32_t gen) noexcept {
  const std::int32_t p = s.pid.load(std::memory_order_acquire);
  return p > 0 && p == pid && gen != 0 && s.gen.load(std::memory_order_acquire) == gen;
}

inline bool slot_clear_if(ClassifierSlot& s, std::int32_t dead) noexcept {
  std::int32_t expected = dead;
  return dead > 0 && s.pid.compare_exchange_strong(expected, 0, std::memory_order_acq_rel);
}

} // namespace po::proto
