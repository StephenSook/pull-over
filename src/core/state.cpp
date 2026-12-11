#include "core/state.hpp"

#include <algorithm>
#include <iterator>

namespace po::core {
namespace {

std::size_t increment_to(std::size_t value, std::size_t limit) noexcept {
  return value < limit ? value + 1 : limit;
}

AlertMemory unavailable(AlertMemory current, AlertState state) noexcept {
  current.state = state;
  current.candidates = 0;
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

  const auto raise = std::max<std::size_t>(1, config.raise_blocks);
  const auto fast = std::clamp<std::size_t>(config.fast_raise_blocks, 1, raise);
  const auto clear = std::max<std::size_t>(1, config.clear_blocks);
  const auto hold = std::clamp<std::size_t>(config.hold_blocks, 1, clear);
  const AlertState before = current.state;
  const bool was_alert = before == AlertState::SIREN || before == AlertState::CLEARING;
  current.shown = increment_to(current.shown, hold);
  if (!silent && input.candidate) {
    current.candidates = increment_to(current.candidates, raise);
    current.negatives = 0;
    const auto required = input.classifier_hint && input.candidate_from_cabin ? fast : raise;
    if (was_alert) {
      // Back to SIREN from CLEARING only once CLEARING has shown for `hold` blocks.
      current.state = before == AlertState::SIREN || current.shown >= hold ? AlertState::SIREN : AlertState::CLEARING;
    } else {
      current.state = current.candidates >= required ? AlertState::SIREN : AlertState::LISTENING;
    }
  } else {
    current.candidates = 0;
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
