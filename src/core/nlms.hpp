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
  void subtract(const Samples& mic, const Block& reference, Samples& residual) noexcept;
  void reset() noexcept;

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
  bool candidate_from_cabin = false; // True only for a candidate measured on a fresh residual.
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
  bool have_mic_ = false;
  std::uint64_t mic_seq_ = 0;
  bool have_reference_ = false;
  std::uint64_t reference_seq_ = 0;
  std::int64_t reference_stamp_ns_ = 0;
  std::int64_t last_paired_mic_ns_ = 0;
  std::uint64_t missed_ = 0;
};

} // namespace po::core
