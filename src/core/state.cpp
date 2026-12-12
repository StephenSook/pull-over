#include "core/state.hpp"

#include <algorithm>
#include <bit>
#include <iterator>

namespace po::core {
namespace {

std::size_t increment_to(std::size_t value, std::size_t limit) noexcept {
  return value < limit ? value + 1 : limit;
}

// Siren blocks among the last `window` blocks (bit 0 is the newest block).
std::size_t recent_count(std::uint32_t recent, std::size_t window) noexcept {
  const std::uint32_t mask = window >= 32 ? ~std::uint32_t{0} : (std::uint32_t{1} << window) - 1;
  return static_cast<std::size_t>(std::popcount(recent & mask));
}

AlertMemory unavailable(AlertMemory current, AlertState state) noexcept {
  current.state = state;
  current.candidates = 0;
  current.recent = 0;
  current.cabin = 0;
  current.negatives = 0;
  current.silent = 0;
  return current;
}

} // namespace

const char* name(AlertState state) noexcept {
  switch (state) {
    case AlertState::INCONCLUSIVE: return "INCONCLUSIVE";
    case AlertState::LISTENING: return "LISTENING";
    case AlertState::SIREN: return "SIREN";
    case AlertState::CLEARING: return "CLEARING";
    case AlertState::NO_SOUND: return "NO_SOUND";
    case AlertState::HELD: return "HELD";
  }
  return "INCONCLUSIVE";
}

AlertMemory step(AlertMemory current, const Block* block, std::int64_t now_ns,
                 AlertInput input, AlertConfig config) noexcept {
  if (!current.started) {
    current.started = true;
    current.start_ns = now_ns;
  }
  const std::int64_t last_input = current.has_input ? current.last_input_ns : current.start_ns;
  const bool repeated = block && current.has_input && block->seq == current.last_seq;
  const bool new_input = block && !repeated;
  const auto age = elapsed_ns(now_ns, new_input ? block->stamp_ns : last_input);
  current.age_ms = age / kNanosecondsPerMillisecond;
  constexpr auto timeout = tuning::kNoBlockPeriods * kBlockPeriodNs;
  if (!new_input) {
    if (age >= timeout) {
      return unavailable(current, AlertState::NO_SOUND);
    }
    return repeated ? unavailable(current, AlertState::HELD) : current;
  }

  if (current.has_input && elapsed_ns(block->stamp_ns, last_input) >= timeout) {
    current = unavailable(current, AlertState::NO_SOUND);
  }
  if (current.has_input && block->seq != current.last_seq + 1) {
    current.candidates = 0;
    current.recent = 0;
    current.cabin = 0;
    current.negatives = 0;
    current.silent = 0;
  }
  current.has_input = true;
  current.last_seq = block->seq;
  current.last_input_ns = block->stamp_ns;
  if (age >= timeout) {
    return unavailable(current, AlertState::NO_SOUND);
  }
  current.seen = increment_to(current.seen, tuning::kWarmupBlocks);

  const bool silent = std::all_of(std::begin(block->samples), std::end(block->samples),
                                  [](std::int16_t sample) { return sample == 0; });
  current.silent = silent ? increment_to(current.silent, tuning::kSilentBlocks) : 0;
  if (current.silent >= tuning::kSilentBlocks) {
    current = unavailable(current, AlertState::NO_SOUND);
    current.silent = tuning::kSilentBlocks;
    return current;
  }

  constexpr std::size_t kBits = 32;  // AlertMemory::recent and ::cabin
  const auto raise = std::clamp<std::size_t>(config.raise_blocks, 1, kBits);
  const auto fast = std::clamp<std::size_t>(config.fast_raise_blocks, 1, raise);
  const auto window = std::clamp<std::size_t>(config.raise_window, raise, kBits);
  const auto clear = std::max<std::size_t>(1, config.clear_blocks);
  const auto hold = std::clamp<std::size_t>(config.hold_blocks, 1, clear);
  const AlertState before = current.state;
  const bool was_alert = before == AlertState::SIREN || before == AlertState::CLEARING;
  current.shown = increment_to(current.shown, hold);
  // A block the gate could not judge on the cabin residual (its stereo reference was late)
  // still counts the raw mic's siren as a siren block (as before the residual gate existed),
  // never as a cabin one; without a siren it is no evidence, and not a miss either.
  const bool siren_block = !silent && input.candidate;
  // A cabin block counts in the window only while the gate is removing a song from the
  // microphone: the window is for a siren that the song's own sound breaks up. With no song
  // in the microphone (none in the cabin, or its delay not found yet) the gaps are the
  // sound's own, as for a car alarm's chirps, and the rule without a stereo applies.
  const bool cabin_block = siren_block && input.candidate_from_cabin && input.judged && input.removing_song;
  current.recent = (current.recent << 1) | (siren_block ? 1u : 0u);
  current.cabin = (current.cabin << 1) | (cabin_block ? 1u : 0u);
  // `raise` siren blocks in a row (any source), as before; or, on the cabin residual (the
  // song removed), `raise` cabin siren blocks among the last `window`: a siren under music
  // drops out of single blocks, and one dropout must not throw away the blocks counted.
  const std::size_t in_a_row = recent_count(current.recent, raise);
  const std::size_t in_window = cabin_block ? recent_count(current.cabin, window) : 0;
  current.candidates = std::max(in_a_row, in_window);
  if (siren_block) {
    current.negatives = 0;
    // The classifier's hint lowers the raise to `fast` cabin siren blocks in a row, never
    // fewer, never raw ones: it may only bring forward a warning the DSP is already building.
    const bool hinted = input.classifier_hint && cabin_block && recent_count(current.cabin, fast) >= fast;
    if (was_alert) {
      // Back to SIREN from CLEARING only once CLEARING has shown for `hold` blocks.
      current.state = before == AlertState::SIREN || current.shown >= hold ? AlertState::SIREN : AlertState::CLEARING;
    } else {
      // A steady plain tone (a reversing beeper) starts no warning: the raise waits for a block
      // that is not one, so a siren that steps to its next tone raises on that block.
      const bool may_raise = !input.steady_tone;
      current.state = may_raise && (current.candidates >= raise || hinted) ? AlertState::SIREN : AlertState::LISTENING;
    }
  } else if (!input.judged) {
    // Not a miss: the state and the clear count stay.
  } else {
    current.negatives = was_alert ? increment_to(current.negatives, clear) : 0;
    if (!was_alert || current.negatives >= clear) {
      current.state = AlertState::LISTENING;
    } else {
      // SIREN holds through up to `hold - 1` misses in a row, then CLEARING.
      current.state = before == AlertState::CLEARING || current.negatives >= hold ? AlertState::CLEARING
                                                                                 : AlertState::SIREN;
    }
  }
  if (current.state != before) {
    current.shown = 0;
  }
  if (current.seen < tuning::kWarmupBlocks) {
    current.state = AlertState::INCONCLUSIVE;
  }
  return current;
}

} // namespace po::core
