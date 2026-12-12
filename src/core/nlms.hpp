#pragma once

#include "core/siren.hpp"

namespace po::core {

struct NlmsConfig {
  std::size_t taps = tuning::kDefaultTaps;
  double step = tuning::kDefaultStep;
};

class Nlms {
 public:
  explicit Nlms(NlmsConfig config = {}) noexcept;
  // The residual of one block, adapting the taps on every sample (the configured step).
  void subtract(const Samples& mic, const Block& reference, Samples& residual) noexcept;
  // The same with a step chosen for this block (0 keeps the taps as they are).
  void subtract(const Samples& mic, const Block& reference, Samples& residual, double step) noexcept;
  // What subtract() would leave with the taps held still, without changing anything.
  void predict(const Samples& mic, const Block& reference, Samples& residual) const noexcept;
  // Forget the taps and the history (a new acoustic path).
  void reset() noexcept;
  // Forget only the reference history (the reference skipped samples); keep the taps.
  void restart() noexcept;
  double step() const noexcept { return step_; }

 private:
  std::size_t taps_;
  double step_;
  std::array<double, tuning::kMaxTaps> weights_{};
  std::array<double, 2 * tuning::kMaxTaps> history_{};
  std::size_t newest_ = 0;
  double energy_ = 0;
};

// Finds how far the song in the microphone lags the stereo's reference, when that is more
// than the filter's taps can reach (a song played through the air from another device).
// It correlates two coarse loudness traces (one value per kDelayHop samples: the summed
// size of the sample-to-sample change, which follows drums and attacks) over the last
// kDelayWindow values, at every lag up to kDelayLags values, a few lags per block so no
// block pays for the whole search. A lag is taken only when its correlation is high, stands
// clear of every lag away from it, and the next search finds it again.
class DelayFinder {
 public:
  // One block of microphone samples and the matching block of the reference, or none.
  void add(const Samples& mic, const Block* reference) noexcept;
  // The lag in samples the last two searches agreed on (0 until then).
  std::size_t lag() const noexcept { return lag_; }
  bool locked() const noexcept { return locked_; }
  std::uint64_t searches() const noexcept { return searches_; }
  void reset() noexcept;

 private:
  static constexpr std::size_t kHops = kBlockSamples / tuning::kDelayHop;
  static constexpr std::size_t kRefKeep = tuning::kDelayWindow + tuning::kDelayLags;
  void search_step() noexcept;
  void finish() noexcept;

  std::array<float, tuning::kDelayWindow> mic_{};
  std::array<float, kRefKeep> ref_{};
  std::size_t written_ = 0;  // hops written to both traces
  double mic_last_ = 0;
  double ref_last_ = 0;
  // The search runs on a copy taken when it starts, so every lag sees the same stretch.
  std::array<float, tuning::kDelayWindow> mic_copy_{};
  std::array<float, kRefKeep> ref_copy_{};
  std::array<float, tuning::kDelayLags> score_{};
  bool searching_ = false;
  std::size_t next_lag_ = 0;
  std::size_t since_ = 0;
  double mic_mean_ = 0;
  double mic_norm_ = 0;
  std::array<double, kRefKeep + 1> ref_sum_{};
  std::array<double, kRefKeep + 1> ref_sq_{};
  std::size_t lag_ = 0;
  std::size_t candidate_ = 0;
  bool have_candidate_ = false;
  bool locked_ = false;
  std::uint64_t searches_ = 0;
};

enum class RefStatus { OK, LOST, NONE };
const char* name(RefStatus ref) noexcept;

struct GateResult {
  SirenFeatures features; // Effective features for the alert. Raw if subtraction is unavailable.
  SirenFeatures raw;
  SirenFeatures residual;
  RefStatus ref = RefStatus::NONE;
  // True only for a candidate measured on a fresh residual that the reference does not
  // explain (a siren-like song leaking through the filter is not a siren in the cabin).
  bool candidate_from_cabin = false;
  bool judged = true;     // False while a late reference is within its grace: no decision.
  bool holding = false;   // The filter's taps are held: a siren the song does not explain.
  bool aligned = false;   // A song delay beyond the filter's reach was found and is applied.
  bool explained = false; // The residual's siren-like peak is where the song has one.
  // How far under the microphone the residual is, tracked over blocks with a playing song and
  // no siren on the residual (dB). It starts over at 0 after any break: a gap, a missing or
  // lost reference block, a new delay, a block with no song playing. `removing`: at least
  // tuning::kSongRemovedDb, the song is in the microphone and the filter is taking it out.
  // Both are false/0 on every block that is not judged on the residual.
  double removed_db = 0;
  bool removing = false;
};

class ResidualGate {
 public:
  explicit ResidualGate(bool expect_reference = true, NlmsConfig config = {}) noexcept;
  // Call once for each new mic block. A supplied reference must cover the same input interval.
  GateResult process(const Block& mic, const Block* reference) noexcept;
  // The reference delay applied before the filter, in samples (0 until one is found).
  std::size_t bulk_delay() const noexcept { return bulk_; }
  // What the filter removes is measured again, and the song's level learned again: a new
  // stereo (its writer changed or died), and every break in the filter's history.
  void restart_song() noexcept {
    removed_db_ = 0;
    song_power_ = 0;
  }

 private:
  void store_reference(const Block* reference) noexcept;
  bool aligned_reference(Block& out) const noexcept;

  bool expect_reference_;
  Nlms filter_;
  SirenDetector raw_;
  SirenDetector residual_;
  SirenDetector peek_;  // stateless checks only (SirenDetector::peek)
  DelayFinder delay_;
  // The reference as it arrived, newest last, so the filter can be fed it later than now.
  std::array<std::int16_t, tuning::kRefRingSamples> ring_{};
  std::array<bool, tuning::kRefRingSamples / kBlockSamples> stored_{};  // false: a missing block
  std::uint64_t ring_written_ = 0;  // samples written (missed blocks are written as zeros)
  std::size_t bulk_ = 0;
  std::size_t hold_ = 0;  // blocks left in which the taps are held
  double removed_db_ = 0;  // GateResult::removed_db
  // The song's power in the microphone (mean square per block, summed), tracked over blocks
  // where the microphone visibly follows the predicted song; 0 until the first one, and again
  // whenever the measure starts over (restart_song(), a block with no song playing or one the
  // microphone does not hear).
  double song_power_ = 0;
  // Working space for process(), kept here and not on the caller's stack.
  Block aligned_{};
  Samples ahead_{};
  Samples song_{};
  bool have_mic_ = false;
  std::uint64_t mic_seq_ = 0;
  std::int64_t last_mic_ns_ = 0;
  bool have_reference_ = false;
  std::uint64_t reference_seq_ = 0;
  std::int64_t reference_stamp_ns_ = 0;
  std::int64_t last_paired_mic_ns_ = 0;
  std::uint64_t missed_ = 0;
};

} // namespace po::core
