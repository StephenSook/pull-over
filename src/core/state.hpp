#pragma once

#include "core/tuning.hpp"

namespace po::core {

enum class AlertState { INCONCLUSIVE, LISTENING, SIREN, CLEARING, NO_SOUND, HELD };
const char* name(AlertState state) noexcept;

struct AlertConfig {
  std::size_t raise_blocks = tuning::kRaiseBlocks;
  std::size_t fast_raise_blocks = tuning::kFastRaiseBlocks;
  std::size_t clear_blocks = tuning::kClearBlocks;
  // Once raised, SIREN shows until this many consecutive misses, then CLEARING for the rest
  // of clear_blocks. A siren during CLEARING returns to SIREN only after CLEARING has shown
  // this many blocks. So the screens change between the two at most once per hold_blocks
  // (8 blocks: at most twice a second), and which blocks are active (SIREN or CLEARING) and
  // where a warning starts are the same as without the hold.
  std::size_t hold_blocks = tuning::kHoldBlocks;
};

struct AlertInput {
  bool candidate = false;
  bool candidate_from_cabin = false;
  bool classifier_hint = false;
};

struct AlertMemory {
  AlertState state = AlertState::INCONCLUSIVE;
  std::uint64_t age_ms = 0;
  bool started = false;
  bool has_input = false;
  std::int64_t start_ns = 0;
  std::int64_t last_input_ns = 0;
  std::uint64_t last_seq = 0;
  std::size_t seen = 0;
  std::size_t silent = 0;
  std::size_t candidates = 0;
  std::size_t negatives = 0;
  std::size_t shown = 0;  // blocks since the state last changed, capped at hold_blocks
};

// Pass now_ns in the same monotonic time domain as Block::stamp_ns. A null block checks the timeout.
AlertMemory step(AlertMemory current, const Block* block, std::int64_t now_ns,
                 AlertInput input = {}, AlertConfig config = {}) noexcept;

} // namespace po::core
