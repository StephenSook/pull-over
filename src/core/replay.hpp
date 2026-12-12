#pragma once

#include <cstdio>

namespace po::core {

enum class Expect { NONE, SIREN, CLEAR };

// Borrows seekable WAV streams. A null reference disables the residual gate.
int replay(std::FILE* mic, std::FILE* reference, std::FILE* events, std::FILE* errors,
           Expect expect = Expect::NONE) noexcept;

// The same decision path, one line per block: "seq state candidate band_dbfs trend". With
// trend_on false no TrendEstimator runs and every trend is "unknown" (the trend-off side of
// the trend's safety comparison). For the trend's host evaluation (ml/trend/host_eval.py).
struct TrendConfig;
int replay_blocks(std::FILE* mic, std::FILE* out, std::FILE* errors, bool trend_on) noexcept;
// The same with the trend's settings given (for choosing them on dev clips).
int replay_blocks(std::FILE* mic, std::FILE* out, std::FILE* errors, bool trend_on,
                  const TrendConfig& config) noexcept;

} // namespace po::core
