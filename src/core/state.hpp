#pragma once

#include "core/tuning.hpp"

namespace po::core {

enum class AlertState { INCONCLUSIVE, LISTENING, SIREN, CLEARING, NO_SOUND, HELD };
const char* name(AlertState state) noexcept;

struct AlertConfig {
  std::size_t raise_blocks = tuning::kRaiseBlocks;  // siren blocks needed (1..32)
  std::size_t fast_raise_blocks = tuning::kFastRaiseBlocks;
  std::size_t clear_blocks = tuning::kClearBlocks;
  std::size_t raise_window = tuning::kRaiseWindowBlocks;  // the last blocks counted (raise..32)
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
  // False for a block the gate could not judge (its stereo reference was late, within the
  // grace): the block counts neither for nor against a warning.
  bool judged = true;
  // False while the gate is not removing a song from the microphone (GateResult::removing):
  // then cabin blocks count only in a row, as without a stereo, and the hint does not apply.
  bool removing_song = true;
  // True for a block that ends a steady plain tone (SirenFeatures::steady_tone): it counts as a
  // siren block, so it holds a warning, but no warning starts on it, with or without the hint.
  bool steady_tone = false;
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
  std::size_t candidates = 0;  // siren blocks in a row, or cabin ones in the window, the larger
  std::uint32_t recent = 0;     // one bit per block, newest in bit 0: 1 = a siren block
  std::uint32_t cabin = 0;      // the same, 1 = a siren block on the cabin residual while the song is removed
  std::size_t negatives = 0;
  std::size_t shown = 0;  // blocks since the state last changed, capped at hold_blocks
};

// Pass now_ns in the same monotonic time domain as Block::stamp_ns. A null block checks the timeout.
AlertMemory step(AlertMemory current, const Block* block, std::int64_t now_ns,
                 AlertInput input = {}, AlertConfig config = {}) noexcept;

} // namespace po::core
