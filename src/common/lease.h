#pragma once
// pullover's age lease: the state it publishes stays live for kLeaseNs after an update; past
// that it shows HELD. Portable (no QNX calls), so the host tests check the rule.
#include <cstdint>

#include "core/audio.hpp"

namespace po::lease {

inline constexpr std::int64_t kLeaseNs = 3 * po::core::kBlockPeriodNs;

// When the lease of an update handled at `now` starts. `from_block` says the update judged
// an audio block stamped `block_ns` (same monotonic clock).
inline std::int64_t start(bool from_block, std::int64_t block_ns, std::int64_t now) noexcept {
  (void)from_block;
  (void)block_ns;
  return now;
}

inline bool stale(std::int64_t lease_start, std::int64_t now) noexcept { return now - lease_start >= kLeaseNs; }

} // namespace po::lease
