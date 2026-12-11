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
  bool explained = false; // The residual's siren-like peak is where the song has one.
};

class ResidualGate {
 public:
  explicit ResidualGate(bool expect_reference = true, NlmsConfig config = {}) noexcept;
  // Call once for each new mic block. A supplied reference must cover the same input interval.
  GateResult process(const Block& mic, const Block* reference) noexcept;

 private:

  bool expect_reference_;
  Nlms filter_;
  SirenDetector raw_;
  SirenDetector residual_;
  SirenDetector peek_;  // stateless checks only (SirenDetector::peek)
  std::size_t hold_ = 0;  // blocks left in which the taps are held
  // Working space for process(), kept here and not on the caller's stack.
  Samples ahead_{};
  Samples song_{};
  bool have_mic_ = false;
  std::uint64_t mic_seq_ = 0;
  bool have_reference_ = false;
  std::uint64_t reference_seq_ = 0;
  std::int64_t reference_stamp_ns_ = 0;
  std::int64_t last_paired_mic_ns_ = 0;
  std::uint64_t missed_ = 0;
};

} // namespace po::core
