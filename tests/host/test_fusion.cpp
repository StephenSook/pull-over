#include "check.hpp"
#include "signals.hpp"
#include "core/nlms.hpp"
#include "core/state.hpp"

using namespace po::core;
using namespace po::test;

bool warning(AlertState state) {
  return state == AlertState::SIREN || state == AlertState::CLEARING;
}

void compare(AlertMemory& dsp, AlertMemory& fused, const Block* mic, std::int64_t now,
             AlertInput input, AlertConfig config = {}) {
  const bool hint = input.classifier_hint;
  input.classifier_hint = false;
  dsp = step(dsp, mic, now, input, config);
  input.classifier_hint = hint;
  fused = step(fused, mic, now, input, config);
  CHECK(dsp.state != AlertState::SIREN || fused.state == AlertState::SIREN);
  CHECK(!warning(dsp.state) || warning(fused.state));
}

bool generated_audio(unsigned seed) {
  std::mt19937 rng(seed);
  Siren siren{seed % 3 == 0 ? Shape::HiLo : Shape::Sweep,
              seed % 3 == 0 ? 1.4 : (seed % 3 == 1 ? 0.26 : 4.2), 700, 1440,
              0.08 + 0.1 * (uniform(rng) + 1), uniform(rng)};
  ResidualGate gate;
  AlertMemory dsp;
  AlertMemory fused;
  constexpr std::size_t length = 96;
  std::size_t first_dsp = length;
  std::size_t first_fused = length;
  for (std::size_t seq = 0; seq < length; ++seq) {
    auto mic = new_block(seq);
    auto reference = new_block(seq);
    const bool outside = (seq >= 10 && seq < 39) || (seq >= 60 && seq < 85);
    // The stereo is heard over the cabin noise, so the gate has a song to remove: the hint
    // lowers the bar only then (a song under the noise floor counts as no song).
    for (std::size_t i = 0; i < kBlockSamples; ++i) {
      reference.samples[i] = pcm(0.5 * chord(seq * kBlockSamples + i));
      const double stereo = reference.samples[i] / kPcmFullScale;
      mic.samples[i] = pcm(stereo + (outside ? siren.next() : 0) + 0.10 * uniform(rng));
    }
    const bool connected = seq < 74 && seq % 19 != 18;
    const auto features = gate.process(mic, connected ? &reference : nullptr);
    compare(dsp, fused, &mic, mic.stamp_ns,
            {features.features.candidate, features.candidate_from_cabin, true, features.judged, features.removing});
    if (dsp.state == AlertState::SIREN && first_dsp == length) {
      first_dsp = seq;
    }
    if (fused.state == AlertState::SIREN && first_fused == length) {
      first_fused = seq;
    }
  }
  CHECK(first_dsp < length);
  CHECK(first_fused <= first_dsp);
  return first_fused < first_dsp;
}

void generated_state_traces() {
  std::mt19937 rng(0x548A);
  for (std::size_t run = 0; run < 512; ++run) {
    const AlertConfig config{1 + rng() % 12, 1 + rng() % 12, 1 + rng() % 15};
    AlertMemory dsp;
    AlertMemory fused;
    auto last = new_block(0);
    bool candidate = false;
    for (std::size_t tick = 0; tick < 180; ++tick) {
      auto block = new_block(tick);
      block.samples[0] = rng() % 17 == 0 ? 0 : 1;
      if (rng() % 9 == 0) {
        candidate = !candidate;
      }
      const auto delivery = rng() % 13;
      const Block* supplied = &block;
      if (delivery == 0) {
        supplied = nullptr;
      } else if (delivery == 1) {
        supplied = &last;
      }
      const bool cabin = rng() % 3 != 0;
      const bool hint = rng() % 4 != 0;
      const bool removing = rng() % 5 != 0;
      compare(dsp, fused, supplied, block.stamp_ns, {candidate, cabin, hint, true, removing}, config);
      if (supplied == &block) {
        last = block;
      }
    }
  }
}

int main() {
  std::size_t earlier = 0;
  for (unsigned seed = 1; seed <= 36; ++seed) {
    earlier += generated_audio(seed);
  }
  CHECK(earlier > 0);
  generated_state_traces();
  return result();
}
