// Host replay of one clip through the decision path, one line per block with the trend:
//   po_trend <mic.wav> [--off] [--window N] [--pairs N] [--gap N] [--match X] [--enter DB]
//            [--steady DB] [--dwell N]
// "seq state candidate band_dbfs trend". --off runs no trend (every trend "unknown"). The
// settings default to src/core/tuning.hpp; giving them is for choosing them on dev clips.
// For ml/trend/host_eval.py and the trend's safety comparison. Prototype, not for real-world use.
#include "core/replay.hpp"
#include "core/trend.hpp"

#include <cstdio>
#include <cstdlib>
#include <string_view>

int main(int argc, char** argv) {
  if (argc < 2) {
    std::fprintf(stderr, "Usage: po_trend <mic.wav> [--off] [--window N] [--pairs N] [--gap N] [--match X] "
                         "[--enter DB] [--steady DB] [--dwell N]\n");
    return 1;
  }
  po::core::TrendConfig config;
  bool on = true;
  for (int i = 2; i < argc; ++i) {
    const std::string_view arg = argv[i];
    if (arg == "--off") {
      on = false;
      continue;
    }
    if (i + 1 >= argc) {
      std::fprintf(stderr, "Missing value after %s.\n", argv[i]);
      return 1;
    }
    const char* v = argv[++i];
    if (arg == "--window") config.window_blocks = std::strtoul(v, nullptr, 10);
    else if (arg == "--pairs") config.min_pairs = std::strtoul(v, nullptr, 10);
    else if (arg == "--gap") config.min_gap_blocks = std::strtoul(v, nullptr, 10);
    else if (arg == "--match") config.pitch_match = std::strtod(v, nullptr);
    else if (arg == "--enter") config.enter_db = std::strtod(v, nullptr);
    else if (arg == "--steady") config.steady_db = std::strtod(v, nullptr);
    else if (arg == "--dwell") config.dwell_blocks = std::strtoul(v, nullptr, 10);
    else {
      std::fprintf(stderr, "Unknown option %s.\n", argv[i - 1]);
      return 1;
    }
  }
  std::FILE* mic = std::fopen(argv[1], "rb");
  if (!mic) {
    std::fprintf(stderr, "Could not open microphone WAV '%s'.\n", argv[1]);
    return 1;
  }
  const int rc = po::core::replay_blocks(mic, stdout, stderr, on, config);
  std::fclose(mic);
  return rc;
}
