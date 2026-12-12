#include "check.hpp"
#include "signals.hpp"
#include "core/state.hpp"

#include <limits>
#include <string>

using namespace po::core;
using namespace po::test;

AlertMemory frame(AlertMemory current, std::uint64_t seq, AlertInput input = {},
                  bool silent = false, AlertConfig config = {}) {
  auto block = new_block(seq);
  block.samples[0] = silent ? 0 : 1;
  constexpr std::int64_t delivery_delay = 5 * kNanosecondsPerMillisecond;
  const auto next = step(current, &block, block.stamp_ns + delivery_delay, input, config);
  CHECK(next.age_ms == 5);
  return next;
}

void transitions() {
  AlertMemory alert;
  for (std::size_t seq = 0; seq < tuning::kWarmupBlocks; ++seq) {
    alert = frame(alert, seq);
    CHECK(alert.state == (seq < tuning::kWarmupBlocks - 1 ? AlertState::INCONCLUSIVE
                                                        : AlertState::LISTENING));
  }
  for (std::size_t seq = 8; seq <= 13; ++seq) {
    alert = frame(alert, seq, {true});
    CHECK(alert.state == (seq < 13 ? AlertState::LISTENING : AlertState::SIREN));
  }
  // One miss inside a siren keeps SIREN (the hold); CLEARING shows from the 8th miss in a row.
  alert = frame(alert, 14, {false, true, true});
  CHECK(alert.state == AlertState::SIREN);
  alert = frame(alert, 15, {true});
  CHECK(alert.state == AlertState::SIREN);
  // 16 misses in a row clear it: SIREN for 7, CLEARING from the 8th, LISTENING at the 16th.
  for (std::size_t seq = 16; seq <= 31; ++seq) {
    alert = frame(alert, seq, {false, true, true});
    CHECK(alert.state == (seq < 23 ? AlertState::SIREN : seq < 31 ? AlertState::CLEARING : AlertState::LISTENING));
  }
  for (std::size_t seq = 32; seq <= 34; ++seq) {
    alert = frame(alert, seq, {true, true, true});
    CHECK(alert.state == (seq < 34 ? AlertState::LISTENING : AlertState::SIREN));
  }
}

void availability() {
  constexpr auto period = kBlockPeriodNs;
  auto cold = step({}, nullptr, 47);
  CHECK(cold.state == AlertState::INCONCLUSIVE);
  CHECK(cold.age_ms == 0);
  cold = step(cold, nullptr, 47 + 3 * period);
  CHECK(cold.state == AlertState::NO_SOUND);
  CHECK(cold.age_ms == 192);
  CHECK(frame(cold, 4).state == AlertState::INCONCLUSIVE);

  const auto late = new_block(2);
  auto delayed = step({}, &late, 6 * period, {true, true, true});
  CHECK(delayed.state == AlertState::NO_SOUND);
  CHECK(delayed.age_ms == 256);
  delayed = step(delayed, nullptr, 7 * period);
  CHECK(delayed.state == AlertState::NO_SOUND);
  CHECK(delayed.age_ms == 320);

  AlertMemory alert;
  for (std::size_t seq = 0; seq <= 7; ++seq) {
    alert = frame(alert, seq);
  }
  auto repeated = new_block(7);
  repeated.stamp_ns = 8 * period; // A faulty producer stamps the same sequence again.
  alert = step(alert, &repeated, 8 * period, {true, true, true});
  CHECK(alert.state == AlertState::HELD);
  CHECK(alert.age_ms == 64);
  alert = step(alert, nullptr, 10 * period - 1);
  CHECK(alert.state == AlertState::HELD);
  CHECK(alert.age_ms == 191);
  alert = step(alert, nullptr, 10 * period);
  CHECK(alert.state == AlertState::NO_SOUND);
  CHECK(alert.age_ms == 192);
  alert = frame(alert, 10, {true});
  CHECK(alert.state == AlertState::LISTENING);
  CHECK(alert.candidates == 1);

  for (std::size_t seq = 11; seq <= 28; ++seq) {
    alert = frame(alert, seq, {true, true, true}, true);
    CHECK(alert.state == (seq < 26 ? AlertState::LISTENING : AlertState::NO_SOUND));
  }
  CHECK(frame(alert, 29).state == AlertState::LISTENING);

  const auto extreme = step(step({}, nullptr, std::numeric_limits<std::int64_t>::min()),
                            nullptr, std::numeric_limits<std::int64_t>::max());
  CHECK(extreme.state == AlertState::NO_SOUND);
  CHECK(extreme.age_ms == std::numeric_limits<std::uint64_t>::max() / kNanosecondsPerMillisecond);
}

void consecutive_and_config() {
  AlertMemory alert;
  // raise 6, fast 2, clear 2: the hint, not the DSP's own count, raises below.
  const AlertConfig config{6, 2, 2};
  for (std::size_t seq = 0; seq < 8; ++seq) {
    alert = frame(alert, seq);
  }
  alert = frame(alert, 8, {true}, false, config);
  alert = frame(alert, 10, {true, true, true}, false, config);
  CHECK(alert.state == AlertState::LISTENING);
  CHECK(alert.candidates == 1);
  alert = frame(alert, 11, {true, false, true}, false, config);
  CHECK(alert.state == AlertState::LISTENING);
  // The hint counts cabin siren blocks only: a raw-mic block between them breaks the run.
  alert = frame(alert, 12, {true, true, true}, false, config);
  CHECK(alert.state == AlertState::LISTENING);
  alert = frame(alert, 13, {true, true, true}, false, config);
  CHECK(alert.state == AlertState::SIREN);
  // The hold is capped at clear_blocks: with clear 2, SIREN goes straight to LISTENING.
  alert = frame(alert, 14, {}, false, config);
  CHECK(alert.state == AlertState::SIREN);
  alert = frame(alert, 15, {}, false, config);
  CHECK(alert.state == AlertState::LISTENING);
}

void clearing_holds_before_siren_returns() {
  AlertMemory alert;
  for (std::size_t seq = 0; seq < 8; ++seq) alert = frame(alert, seq);
  for (std::size_t seq = 8; seq <= 13; ++seq) alert = frame(alert, seq, {true});
  CHECK(alert.state == AlertState::SIREN);
  for (std::size_t seq = 14; seq <= 21; ++seq) alert = frame(alert, seq);
  CHECK(alert.state == AlertState::CLEARING);  // 8 misses
  alert = frame(alert, 22, {true});             // a siren 1 block into CLEARING: still CLEARING
  CHECK(alert.state == AlertState::CLEARING);
  CHECK(alert.negatives == 0);
  for (std::size_t seq = 23; seq <= 28; ++seq) alert = frame(alert, seq, {seq == 28});
  CHECK(alert.state == AlertState::CLEARING);  // CLEARING has shown 7 blocks
  alert = frame(alert, 29, {true});              // 8th block of CLEARING: back to SIREN
  CHECK(alert.state == AlertState::SIREN);
}

// On the cabin residual (the song removed) a siren under music drops out of single blocks:
// 6 siren blocks within the last 8 raise the warning. On the raw mic, with the song in it,
// the raise still needs 6 in a row.
void window_on_the_cabin_residual() {
  const std::string pattern = "PPNPPPP";  // 6 of the last 7 are siren blocks
  for (const bool cabin : {true, false}) {
    AlertMemory alert;
    for (std::size_t seq = 0; seq < 8; ++seq) alert = frame(alert, seq);
    std::size_t seq = 8;
    for (const char c : pattern) alert = frame(alert, seq++, {c == 'P', cabin && c == 'P'});
    CHECK(alert.state == (cabin ? AlertState::SIREN : AlertState::LISTENING));
    CHECK(alert.candidates == (cabin ? 6u : 5u));  // raw: counted over the last 6
  }
  // Two dropouts in the last 8 are too many.
  AlertMemory alert;
  for (std::size_t seq = 0; seq < 8; ++seq) alert = frame(alert, seq);
  std::size_t seq = 8;
  for (const char c : std::string("PPNPNPP")) alert = frame(alert, seq++, {c == 'P', c == 'P'});
  CHECK(alert.state == AlertState::LISTENING);
  alert = frame(alert, seq++, {true, true});  // the 8 blocks now hold 6 siren blocks
  CHECK(alert.state == AlertState::SIREN);
}

// While the gate is not removing a song from the microphone (none in the cabin, or its delay
// not found yet) a cabin block counts only in a row, as without a stereo: the gaps are then
// the sound's own (a car alarm's chirps), not the song breaking a siren up. The classifier's
// lower bar needs the song removed too.
void window_needs_the_song_removed() {
  for (const bool removing : {true, false}) {
    AlertMemory alert;
    for (std::size_t seq = 0; seq < 8; ++seq) alert = frame(alert, seq);
    std::size_t seq = 8;
    for (const char c : std::string("PPNPPPP")) {
      AlertInput in{c == 'P', c == 'P'};
      in.removing_song = removing;
      alert = frame(alert, seq++, in);
    }
    CHECK(alert.state == (removing ? AlertState::SIREN : AlertState::LISTENING));
  }
  // Six cabin blocks in a row still raise with no song removed (the rule without a stereo).
  AlertMemory alone;
  for (std::size_t seq = 0; seq < 8; ++seq) alone = frame(alone, seq);
  AlertInput cabin{true, true};
  cabin.removing_song = false;
  for (std::size_t seq = 8; seq < 13; ++seq) alone = frame(alone, seq, cabin);
  CHECK(alone.state == AlertState::LISTENING);
  alone = frame(alone, 13, cabin);
  CHECK(alone.state == AlertState::SIREN);
  // The hint (2 blocks here) applies only while the song is removed.
  const AlertConfig config{6, 2, 2};
  for (const bool removing : {true, false}) {
    AlertMemory hinted;
    for (std::size_t seq = 0; seq < 8; ++seq) hinted = frame(hinted, seq);
    AlertInput in{true, true, true};
    in.removing_song = removing;
    hinted = frame(hinted, 8, in, false, config);
    hinted = frame(hinted, 9, in, false, config);
    CHECK(hinted.state == (removing ? AlertState::SIREN : AlertState::LISTENING));
  }
}

// A block the gate could not judge (its stereo reference was late) is no evidence: a run of
// siren blocks cannot join across it, and inside a warning it is not a miss either.
void unjudged_blocks() {
  AlertMemory alert;
  for (std::size_t seq = 0; seq < 8; ++seq) alert = frame(alert, seq);
  std::size_t seq = 8;
  for (int i = 0; i < 3; ++i) alert = frame(alert, seq++, {true});
  AlertInput late{};
  late.judged = false;
  alert = frame(alert, seq++, late);
  CHECK(alert.state == AlertState::LISTENING);
  CHECK(alert.candidates == 3);
  for (int i = 0; i < 5; ++i) alert = frame(alert, seq++, {true});
  CHECK(alert.state == AlertState::LISTENING);  // 3 + 5 siren blocks, but not 6 in a row
  alert = frame(alert, seq++, {true});
  CHECK(alert.state == AlertState::SIREN);  // 6 in a row after the late block
  for (int i = 0; i < 2; ++i) alert = frame(alert, seq++, late);
  CHECK(alert.state == AlertState::SIREN);
  CHECK(alert.negatives == 0);

  // A late block whose raw mic shows the siren still counts as a siren block (never a cabin
  // one): two cabin blocks and two late ones, repeated, raise on 6 in a row as before.
  AlertMemory mixed;
  for (std::size_t s = 0; s < 8; ++s) mixed = frame(mixed, s);
  std::size_t s = 8;
  AlertInput late_siren{};
  late_siren.candidate = true;
  late_siren.judged = false;
  for (int i = 0; i < 2; ++i) mixed = frame(mixed, s++, {true, true});
  for (int i = 0; i < 2; ++i) mixed = frame(mixed, s++, late_siren);
  mixed = frame(mixed, s++, {true, true});
  CHECK(mixed.state == AlertState::LISTENING);
  mixed = frame(mixed, s++, {true, true});
  CHECK(mixed.state == AlertState::SIREN);
}

// A steady plain tone (SirenFeatures::steady_tone, a reversing beeper) starts no warning, in a
// row or in the window, with or without the hint: the raise waits for a siren block that is not
// one, and then raises on it. Once a warning is up, steady blocks hold it like any siren block.
void steady_tone_starts_no_warning() {
  AlertInput steady{true, true};
  steady.steady_tone = true;
  AlertMemory alert;
  for (std::size_t seq = 0; seq < 8; ++seq) alert = frame(alert, seq);
  std::size_t seq = 8;
  for (int i = 0; i < 20; ++i) {
    alert = frame(alert, seq++, steady);
    CHECK(alert.state == AlertState::LISTENING);
  }
  CHECK(alert.candidates >= tuning::kRaiseBlocks);  // the blocks still count as siren blocks
  alert = frame(alert, seq++, {true, true});  // a block off the line: the siren's next tone
  CHECK(alert.state == AlertState::SIREN);
  for (int i = 0; i < 40; ++i) {
    alert = frame(alert, seq++, steady);
    CHECK(alert.state == AlertState::SIREN);  // steady blocks hold the warning: no miss
  }
  CHECK(alert.negatives == 0);

  // The hint cannot raise on a steady block; on the next block that is not one it raises at
  // the lower bar, as before.
  const AlertConfig config{6, 2, 2};
  AlertInput hinted_steady{true, true, true};
  hinted_steady.steady_tone = true;
  AlertMemory hinted;
  for (std::size_t s = 0; s < 8; ++s) hinted = frame(hinted, s);
  hinted = frame(hinted, 8, hinted_steady, false, config);
  hinted = frame(hinted, 9, hinted_steady, false, config);
  CHECK(hinted.state == AlertState::LISTENING);
  hinted = frame(hinted, 10, {true, true, true}, false, config);
  CHECK(hinted.state == AlertState::SIREN);

  // The same blocks without the flag raise as before (6 in a row): the flag is what holds it.
  AlertMemory before;
  for (std::size_t s = 0; s < 8; ++s) before = frame(before, s);
  for (std::size_t s = 8; s < 14; ++s) before = frame(before, s, {true, true});
  CHECK(before.state == AlertState::SIREN);
}

int main() {
  steady_tone_starts_no_warning();
  window_on_the_cabin_residual();
  window_needs_the_song_removed();
  unjudged_blocks();
  transitions();
  availability();
  consecutive_and_config();
  clearing_holds_before_siren_returns();
  return result();
}
