#pragma once
// pullover's age lease: the state it publishes stays live for kLeaseNs after an update; past
// that it shows HELD. Portable (no QNX calls), so the host tests check the rule.
#include <cstdint>

#include "core/audio.hpp"

namespace po::lease {

inline constexpr std::int64_t kLeaseNs = 3 * po::core::kBlockPeriodNs;

// When the lease of an update handled at `now` starts. `from_block` says the update judged
// an audio block stamped `block_ns` (same monotonic clock). Such an update is only as fresh
// as that block: if it waited before pullover handled it, its state is held sooner, never
// shown as current with old audio. A heartbeat (no block) says the listener is alive now.
inline std::int64_t start(bool from_block, std::int64_t block_ns, std::int64_t now) noexcept {
  return from_block && block_ns < now ? block_ns : now;
}

inline bool stale(std::int64_t lease_start, std::int64_t now) noexcept { return now - lease_start >= kLeaseNs; }

// The published states that come from judging audio (po::proto::Published: LISTENING, SIREN,
// CLEARING; pullover static_asserts the values match).
inline constexpr std::uint8_t kJudgedListening = 1, kJudgedSiren = 2, kJudgedClearing = 3;

// Whether an update's lease runs from its newest judged block rather than from now.
inline bool anchors_to_block(bool from_block, std::uint8_t state) noexcept {
  return from_block || state == kJudgedListening || state == kJudgedSiren || state == kJudgedClearing;
}

} // namespace po::lease
