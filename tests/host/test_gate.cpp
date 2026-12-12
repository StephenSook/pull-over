#include "check.hpp"
#include "signals.hpp"
#include "core/nlms.hpp"
#include "core/state.hpp"

using namespace po::core;
using namespace po::test;

void song_case(std::size_t delay, double gain, bool cabin_siren) {
  constexpr std::size_t onset = 30;
  constexpr std::size_t cut = 75;
  std::array<std::int16_t, 101> delayed{};
  Siren song{Shape::Sweep, 4.0, 925, 1500, 0.29};
  Siren outside{Shape::HiLo, 1.4, 570, 780, 0.09};
  ResidualGate gated;
  ResidualGate bypassed(false);
  AlertMemory alert_gated;
  AlertMemory alert_bypassed;
  bool saw_raw_alert = false;
  bool saw_cut_alert = false;
  std::size_t first_cabin = 0;
  Block last_reference{};
  for (std::size_t seq = 0; seq < 100; ++seq) {
    auto reference = new_block(seq);
    auto mic = new_block(seq);
    for (std::size_t i = 0; i < kBlockSamples; ++i) {
      const auto tick = seq * kBlockSamples + i;
      reference.samples[i] = pcm(song.next() + 0.13 * chord(tick));
      delayed[tick % delayed.size()] = reference.samples[i];
      const double song_sample = tick < delay ? 0 : delayed[(tick - delay) % delayed.size()] / kPcmFullScale;
      const double outside_sample = cabin_siren && seq >= onset ? outside.next() : 0;
      mic.samples[i] = pcm(gain * song_sample + outside_sample);
    }
    const bool connected = cabin_siren || seq < cut;
    const bool song_heard = gain > 0;
    const Block* supplied = connected ? &reference : (delay == 0 ? nullptr : &last_reference);
    const auto filtered = gated.process(mic, supplied);
    const auto raw = bypassed.process(mic, nullptr);
    if (connected) {
      last_reference = reference;
      CHECK(filtered.ref == RefStatus::OK);
      CHECK(filtered.candidate_from_cabin == (filtered.residual.candidate && !filtered.explained));
      CHECK(filtered.features.candidate == filtered.residual.candidate);
      // The song in the microphone is being removed once the filter has it (well before the
      // siren starts); a song the microphone does not hear never counts as removed.
      if (seq >= onset - 10) {
        CHECK(filtered.removing == song_heard);
      }
    } else {
      CHECK(filtered.ref == (seq < cut + 2 ? RefStatus::OK : RefStatus::LOST));
      CHECK(filtered.raw.candidate == filtered.features.candidate);
      CHECK(!filtered.candidate_from_cabin);
      if (filtered.ref == RefStatus::LOST) {
        CHECK(filtered.removed_db == 0 && !filtered.removing);
      }
    }
    CHECK(raw.ref == RefStatus::NONE);
    alert_gated = step(alert_gated, &mic, mic.stamp_ns,
                       {filtered.features.candidate, filtered.candidate_from_cabin, false, filtered.judged, filtered.removing});
    alert_bypassed = step(alert_bypassed, &mic, mic.stamp_ns, {raw.features.candidate});
    saw_raw_alert = saw_raw_alert || alert_bypassed.state == AlertState::SIREN;
    if (alert_gated.state == AlertState::SIREN) {
      if (connected && (!cabin_siren || seq < onset)) {
        std::fprintf(stderr, "False alert: delay=%zu gain=%.2f seq=%zu residual=%.2f pitch=%.1f pattern=%s\n",
                     delay, gain, seq, filtered.residual.level_dbfs, filtered.residual.peak_hz,
                     name(filtered.residual.pattern));
        CHECK(false);
      }
      if (!connected) {
        saw_cut_alert = true;
      } else if (first_cabin == 0) {
        first_cabin = seq;
      }
    }
  }
  CHECK(saw_raw_alert);
  if (cabin_siren) {
    if (first_cabin < onset || first_cabin >= onset + 8) {
      std::fprintf(stderr, "Cabin onset: delay=%zu gain=%.2f first=%zu\n", delay, gain, first_cabin);
      CHECK(false);
    }
  } else {
    CHECK(saw_cut_alert);
    auto mic = new_block(100);
    const auto recovered = gated.process(mic, &mic);
    CHECK(recovered.ref == RefStatus::OK);
    CHECK(!recovered.features.candidate);
  }
}

// The measure of the song removed starts over after any break: a block with no song playing,
// a missed microphone period, a missing reference block. Until it is measured again the
// window and the hint do not apply.
void removal_starts_over() {
  ResidualGate gate;
  std::mt19937 rng(7);
  std::uint64_t seq = 0;
  std::int64_t stamp = 0;
  Block last{};
  auto block = [&](bool playing, bool supply, std::int64_t periods = 1, bool heard = true, double tone_amp = 0) {
    stamp += periods * kBlockPeriodNs;
    auto mic = new_block(seq++);
    mic.stamp_ns = stamp;
    auto reference = mic;
    for (std::size_t i = 0; i < kBlockSamples; ++i) {
      reference.samples[i] = playing ? pcm(0.4 * chord(mic.seq * kBlockSamples + i)) : 0;
      // The song as the microphone hears it, over cabin noise about 24 dB under it: the
      // filter can remove about that much, and one block after a break measures little.
      const double song = heard ? 0.8 * reference.samples[i] / kPcmFullScale : 0.0;
      const double tone = tone_amp * std::sin(kTau * 1250.0 * static_cast<double>(mic.seq * kBlockSamples + i) / kSampleRate);
      mic.samples[i] = pcm(song + tone + 0.01 * uniform(rng));
    }
    last = mic;
    return gate.process(mic, supply ? &reference : nullptr);
  };
  auto settle = [&] {
    GateResult g;
    for (int i = 0; i < 40; ++i) g = block(true, true);
    CHECK(g.removing);
  };
  settle();
  auto g = block(false, true);  // the song stops (the stereo still writes, silence)
  CHECK(!g.removing && g.removed_db == 0);
  settle();
  g = block(true, true, 3);  // two microphone periods missed
  CHECK(!g.removing);
  g = block(true, true);
  CHECK(!g.removing);
  settle();
  g = block(true, false);  // a reference block missing (within the grace)
  CHECK(!g.removing && g.removed_db == 0);
  g = block(true, true);
  CHECK(!g.removing);
  settle();
  gate.restart_song();  // a new stereo writer (src/listener/main.cpp judge())
  g = block(true, true);
  CHECK(!g.removing);
  settle();
  // The speaker goes quiet while the stereo still writes its song: the first block with no
  // siren starts the measure over (the microphone does not follow the predicted song).
  g = block(true, true, 1, false);
  CHECK(!g.removing && g.removed_db == 0);
  // The same, with a tone in the cabin for three blocks out of four, at two levels: the tone
  // blocks keep the measure, the first block without the tone starts it over, and the window
  // (6 cabin blocks among 8) never fills, so no warning. At the lower level the filter does
  // not hold on the first tone block and adapts its prediction down toward the quiet
  // microphone; the check still holds because it looks at correlation, not level.
  for (const double level : {0.05, 0.2}) {
    settle();
    AlertMemory alert;
    for (int k = 0; k < 40; ++k) {
      g = block(true, true, 1, false, k % 4 < 3 ? level : 0.0);
      if (k >= 3) CHECK(!g.removing);
      alert = step(alert, &last, last.stamp_ns, {g.features.candidate, g.candidate_from_cabin, false, g.judged, g.removing});
      CHECK(alert.state != AlertState::SIREN);
    }
  }
}

// A loud sound that is not a siren (two blocks of noise) comes just before a siren, with the
// song still playing under both. The filter adapts on the loud blocks and predicts wrongly for
// a while after, so the microphone does not follow its prediction; that must not start the
// measure over (the microphone is far louder than the song it last showed), or the window
// would wait and the siren would be found late.
void loud_sound_before_siren() {
  for (const double song_gain : {0.05, 0.1}) {
    ResidualGate gate;
    std::mt19937 rng(11);
    Siren siren{Shape::Sweep, 4.0, 925, 1500, 0.6};
    AlertMemory alert;
    std::size_t first = 0;
    for (std::size_t k = 0; k < 60; ++k) {
      auto mic = new_block(k);
      auto reference = mic;
      for (std::size_t i = 0; i < kBlockSamples; ++i) {
        const auto tick = k * kBlockSamples + i;
        reference.samples[i] = pcm(0.4 * chord(tick));
        const double loud = k >= 42 ? siren.next() : (k >= 40 ? 0.6 * uniform(rng) : 0.0);
        mic.samples[i] = pcm(song_gain * chord(tick) + 0.002 * uniform(rng) + loud);
      }
      const auto g = gate.process(mic, &reference);
      if (k == 39) CHECK(g.removing);
      if (k >= 40 && first == 0) CHECK(g.removed_db > 0);
      alert = step(alert, &mic, mic.stamp_ns, {g.features.candidate, g.candidate_from_cabin, false, g.judged, g.removing});
      if (alert.state == AlertState::SIREN && first == 0) first = k;
    }
    if (first < 40 || first > 48) {
      std::fprintf(stderr, "Loud sound then siren: song=%.2f first=%zu\n", song_gain, first);
      CHECK(false);
    }
  }
}

// Review round 4: the song stops in the microphone (the stereo still writes) and a louder
// sound follows, with a steady tone on 3 blocks of 4. The louder blocks still show the song
// missing, so the measure starts over and the tone never raises.
void song_stops_under_a_louder_sound() {
  ResidualGate gate;
  std::mt19937 rng(7);
  AlertMemory alert;
  for (std::size_t k = 0; k < 64; ++k) {
    auto mic = new_block(k);
    auto reference = mic;
    for (std::size_t i = 0; i < kBlockSamples; ++i) {
      const auto tick = k * kBlockSamples + i;
      reference.samples[i] = pcm(0.4 * chord(tick));
      const double tone = k % 4 < 3 ? 0.35 * std::sin(kTau * 1250 * static_cast<double>(tick) / kSampleRate) : 0.0;
      mic.samples[i] = pcm(k < 40 ? 0.05 * chord(tick) + 0.002 * uniform(rng) : 0.08 * uniform(rng) + tone);
    }
    const auto g = gate.process(mic, &reference);
    if (k == 39) CHECK(g.removing);
    if (k == 43) CHECK(!g.removing);
    alert = step(alert, &mic, mic.stamp_ns, {g.features.candidate, g.candidate_from_cabin, false, g.judged, g.removing});
    if (alert.state == AlertState::SIREN) {
      std::fprintf(stderr, "Song stopped, louder sound and tone: raised at %zu\n", k);
      CHECK(false);
      return;
    }
  }
}

// Review round 4: a loud song, two blocks with no song, then a quieter one. The song's level is
// learned again, so a loud sound before a siren under the quieter song keeps the measure.
void quieter_song_after_a_pause() {
  ResidualGate gate;
  std::mt19937 rng(11);
  Siren siren{Shape::Sweep, 4.0, 925, 1500, 0.3};
  AlertMemory alert;
  std::size_t first = 0;
  for (std::size_t k = 0; k < 60; ++k) {
    auto mic = new_block(k);
    auto reference = mic;
    for (std::size_t i = 0; i < kBlockSamples; ++i) {
      const auto tick = k * kBlockSamples + i;
      reference.samples[i] = pcm((k < 26 ? 0.8 : (k < 28 ? 0.0 : 0.4)) * chord(tick));
      const double loud = k >= 42 ? siren.next() : (k >= 40 ? 0.3 * uniform(rng) : 0.0);
      mic.samples[i] = pcm((k < 26 ? 0.8 : (k < 28 ? 0.0 : 0.05)) * chord(tick) + 0.002 * uniform(rng) + loud);
    }
    const auto g = gate.process(mic, &reference);
    if (k == 39) CHECK(g.removing);
    alert = step(alert, &mic, mic.stamp_ns, {g.features.candidate, g.candidate_from_cabin, false, g.judged, g.removing});
    if (alert.state == AlertState::SIREN && first == 0) first = k;
  }
  if (first < 40 || first > 48) {
    std::fprintf(stderr, "Quieter song after a pause, loud sound, siren: first=%zu\n", first);
    CHECK(false);
  }
}

// Review round 5: the song keeps playing, two louder noise blocks, then a short siren (10
// blocks). The noise blocks must not start the measure over (the filter predicts wrongly after
// adapting on them; that is not the song stopping). With `gap`, a louder song first, then one
// reference block missing, then a quieter song: the old song's level must be forgotten at the
// gap, or the quieter song's blocks look like a song that stopped.
void short_siren_after_loud_noise(bool gap) {
  ResidualGate gate;
  std::mt19937 rng(1);
  AlertMemory alert;
  Siren sweep{Shape::Sweep, 0.5, 925, 1500, gap ? 0.05 : 0.03, 0.3};
  std::size_t first = 0;
  for (std::size_t k = 0; k < 66; ++k) {
    auto mic = new_block(k);
    auto reference = mic;
    const bool before = gap && k < 27;
    for (std::size_t i = 0; i < kBlockSamples; ++i) {
      const double song = chord(k * kBlockSamples + i);
      reference.samples[i] = pcm((before ? 0.8 : 0.4) * song);
      const double extra = k >= 42 ? (k < 52 ? sweep.next() : 0.0) : (k >= 40 ? (gap ? 0.20 : 0.12) * uniform(rng) : 0.0);
      mic.samples[i] = pcm((before ? 0.2 : 0.05) * song + 0.002 * uniform(rng) + extra);
    }
    const auto g = gate.process(mic, gap && k == 27 ? nullptr : &reference);
    alert = step(alert, &mic, mic.stamp_ns, {g.features.candidate, g.candidate_from_cabin, false, g.judged, g.removing});
    if (alert.state == AlertState::SIREN && first == 0) first = k;
  }
  if (first < 42 || first > 50) {
    std::fprintf(stderr, "Short siren after loud noise (gap=%d): first=%zu (0 = none)\n", gap ? 1 : 0, first);
    CHECK(false);
  }
}

// The stereo starts a song after silence and writes it to the reference, but the microphone
// hears only the room (the stereo's speaker is off). The filter's first steps on the song's
// quiet first samples must not blow its taps up: the residual stays about as loud as the
// microphone (within the filter's normal misadjustment on noise; a blow-up is 20 dB and
// more), and nothing raises.
void song_starts_after_silence_unheard() {
  ResidualGate gate;
  std::mt19937 rng(23);
  AlertMemory alert;
  double worst = -1e9;
  for (std::size_t k = 0; k < 60; ++k) {
    auto mic = new_block(k);
    auto reference = mic;
    for (std::size_t i = 0; i < kBlockSamples; ++i) {
      const auto tick = k * kBlockSamples + i;
      const double fade = k < 2 ? 0.0 : std::min(1.0, static_cast<double>(tick - 2 * kBlockSamples) / 512);
      reference.samples[i] = pcm(0.5 * fade * chord(tick));
      mic.samples[i] = pcm(0.03 * uniform(rng));
    }
    const auto g = gate.process(mic, &reference);
    worst = std::max(worst, g.residual.level_dbfs - g.raw.level_dbfs);
    alert = step(alert, &mic, mic.stamp_ns, {g.features.candidate, g.candidate_from_cabin, false, g.judged, g.removing});
    if (alert.state == AlertState::SIREN) {
      std::fprintf(stderr, "Song after silence, unheard: raised at %zu\n", k);
      CHECK(false);
      break;
    }
  }
  std::fprintf(stderr, "Song after silence, unheard: residual up to %.1f dB over the microphone\n", worst);
  CHECK(worst <= 6);
}

void configured_filter() {
  Nlms filter({17, 0.35});
  std::mt19937 rng(55);
  std::array<double, 17> delayed{};
  Samples input;
  Samples residual;
  for (std::size_t seq = 0; seq < 5; ++seq) {
    auto reference = new_block(seq);
    for (std::size_t i = 0; i < kBlockSamples; ++i) {
      const auto tick = seq * kBlockSamples + i;
      reference.samples[i] = pcm(0.4 * uniform(rng));
      delayed[tick % delayed.size()] = reference.samples[i] / kPcmFullScale;
      input[i] = tick < 16 ? 0 : 0.75 * delayed[(tick - 16) % delayed.size()];
    }
    filter.subtract(input, reference, residual);
  }
  for (const double sample : residual) {
    CHECK(std::abs(sample) < 1e-6);
  }
  Nlms bypass({17, 0});
  const auto reference = new_block(0);
  bypass.subtract(input, reference, residual);
  CHECK(input == residual);
}

int main() {
  configured_filter();
  removal_starts_over();
  loud_sound_before_siren();
  song_stops_under_a_louder_sound();
  quieter_song_after_a_pause();
  short_siren_after_loud_noise(true);
  song_starts_after_silence_unheard();
  for (const std::size_t delay : {0, 17, 50, 75, 100}) {
    for (const double gain : {0.5, 0.75, 1.0}) {
      song_case(delay, gain, false);
      song_case(delay, gain, true);
    }
    // The stereo plays but the microphone does not hear it: the siren must raise on its own.
    song_case(delay, 0.0, true);
  }
  return result();
}
