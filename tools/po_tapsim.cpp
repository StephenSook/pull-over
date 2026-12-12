// po_tapsim: replays a guest recording made by tests/target/po_tap.cpp through the listener's
// decision path on the host (the same core::ResidualGate and core::step() as the listener),
// with the microphone blocks, their stamps and the reference windows exactly as the listener
// read them. A diagnostic for finding why a live run raised what it raised; never evidence of
// timing (the stamps are only used as the listener uses them, to keep blocks in order).
//
// Usage: po_tapsim --tap file [--ai] [--hop F] [--taps N] [--step S] [--no-ref] [--trace]
//                  [--from-source NAME]
//   --taps, --step  the NLMS filter's length and step (default: the build's tuning)
//   --no-ref        judge as if the stereo were absent (gate off)
//   --from-source   start at the first block of this source (LIVE, MIXED, REPLAY)
// Prints, with --trace, one JSON line per block, then a summary line. Exit 0, or 2 on a usage
// or file error.
#include "core/nlms.hpp"
#include "core/state.hpp"
#include "sim_classifier.hpp"

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <optional>
#include <string_view>
#include <vector>

namespace {

using namespace po::core;

#pragma pack(push, 1)
struct Record {
  std::uint64_t seq;
  std::int64_t stamp_ns;
  std::uint32_t epoch;
  std::uint32_t source;
  std::uint32_t ref_ok;
  std::int32_t ref_writer;
  std::uint64_t mic_underruns;
  std::int16_t mic[kBlockSamples];
  std::int16_t ref[kBlockSamples];
};
#pragma pack(pop)

constexpr std::int64_t kHintHoldNs = 1'100'000'000;  // listener: kHintHoldNs
constexpr std::uint64_t kHintMaxLagBlocks = 16;  // listener: kHintMaxLagBlocks
constexpr std::int64_t kHintMinGapNs = 250'000'000;  // classifier and listener: kHintMinGapNs

const char* source_name(std::uint32_t s) {
  return s == 2 ? "REPLAY" : s == 3 ? "MIXED" : s == 1 ? "LIVE" : "NONE";  // common/proto.h Source
}

double level_of(const Block* b) {
  if (!b) return -120.0;
  double sum = 0;
  for (std::size_t i = 0; i < kBlockSamples; ++i) sum += static_cast<double>(b->samples[i]) * b->samples[i];
  const double rms = std::sqrt(sum / kBlockSamples) / kPcmFullScale;
  return rms > 1e-6 ? 20.0 * std::log10(rms) : -120.0;
}

bool active(AlertState s) { return s == AlertState::SIREN || s == AlertState::CLEARING; }

void usage() {
  std::fprintf(stderr,
               "usage: po_tapsim --tap file [--ai] [--hop F] [--taps N] [--step S] [--no-ref] [--trace] "
               "[--from-source NAME]\n");
}

}  // namespace

int main(int argc, char** argv) {
  const char* tap = nullptr;
  bool ai = false, trace = false, no_ref = false;
  std::size_t hop = 8;
  NlmsConfig cfg{};
  const char* from = nullptr;
  for (int i = 1; i < argc; ++i) {
    const std::string_view a = argv[i];
    const bool more = i + 1 < argc;
    if (a == "--tap" && more) tap = argv[++i];
    else if (a == "--ai") ai = true;
    else if (a == "--trace") trace = true;
    else if (a == "--no-ref") no_ref = true;
    else if (a == "--hop" && more) hop = std::strtoul(argv[++i], nullptr, 10);
    else if (a == "--taps" && more) cfg.taps = std::strtoul(argv[++i], nullptr, 10);
    else if (a == "--step" && more) cfg.step = std::strtod(argv[++i], nullptr);
    else if (a == "--from-source" && more) from = argv[++i];
    else {
      usage();
      return 2;
    }
  }
  if (!tap || hop == 0 || cfg.taps == 0 || cfg.taps > tuning::kMaxTaps) {
    usage();
    return 2;
  }
  std::FILE* f = std::fopen(tap, "rb");
  if (!f) {
    std::fprintf(stderr, "cannot open %s\n", tap);
    return 2;
  }
  char magic[8];
  if (std::fread(magic, 1, 8, f) != 8 || std::memcmp(magic, "POTAP001", 8) != 0) {
    std::fprintf(stderr, "%s: not a po_tap file\n", tap);
    std::fclose(f);
    return 2;
  }
  std::vector<Record> recs;
  Record r{};
  std::size_t got = 0;
  while ((got = std::fread(&r, 1, sizeof r, f)) == sizeof r) recs.push_back(r);
  const bool read_error = std::ferror(f) != 0;
  std::fclose(f);
  if (read_error || got != 0) {
    std::fprintf(stderr, "%s: %s after %zu whole records\n", tap,
                 read_error ? "read error" : "a partial record at the end", recs.size());
    return 2;
  }

  static std::optional<ResidualGate> gate;
  static std::optional<po::sim::Classifier> classifier;
  AlertMemory alert;
  static Block b;
  static Block ref;
  std::uint32_t epoch = 0;
  bool with_ref = false;
  std::uint64_t last_seq = 0;
  bool started = from == nullptr;
  long warnings = 0, hints = 0, blocks = 0, ref_missing = 0;
  std::int64_t hint_until = 0, last_hint = -kHintMinGapNs;
  // A hint waiting for delivery: the record index it reaches the listener at, the seq of the
  // newest block of its window (the listener drops a hint more than kHintMaxLagBlocks behind
  // the newest block it judged), and the time it reaches the listener: just after that block,
  // not at the next record, which after a gap comes much later (the hold runs from arrival).
  struct Hint {
    long at;
    std::uint64_t seq;
    std::int64_t when;
  };
  std::vector<Hint> pending;
  std::int32_t writer = 0;
  std::uint64_t judged_seq = 0;
  long k = -1;
  for (const Record& rec : recs) {
    if (!started) {
      if (std::strcmp(source_name(rec.source), from) != 0) continue;
      started = true;
    }
    ++k;
    // The listener's judge(): the gate expects a reference only while the stereo's ring has a
    // writer, and is made afresh when that changes.
    const bool want_ref = !no_ref && rec.ref_writer != 0;
    if (!gate || rec.epoch != epoch) {
      // The listener's drain(): a new stream gets fresh detectors and state.
      epoch = rec.epoch;
      gate.emplace(want_ref, cfg);
      with_ref = want_ref;
      classifier.emplace(hop);
      alert = AlertMemory{};
      hint_until = 0;
      pending.clear();
    } else {
      if (want_ref != with_ref) {
        gate.emplace(want_ref, cfg);
        with_ref = want_ref;
      } else if (rec.ref_writer != writer) {
        gate->restart_song();  // a different stereo writer (the listener's judge())
      }
      if (rec.seq != last_seq + 1) classifier->reset();  // the classifier missed a block
    }
    writer = rec.ref_writer;
    last_seq = rec.seq;
    b.seq = rec.seq;
    b.stamp_ns = rec.stamp_ns;
    std::memcpy(b.samples, rec.mic, sizeof b.samples);
    const Block* pref = nullptr;
    if (want_ref && rec.ref_ok) {
      ref.seq = rec.seq;
      ref.stamp_ns = rec.stamp_ns;
      std::memcpy(ref.samples, rec.ref, sizeof ref.samples);
      pref = &ref;
    }
    ref_missing += rec.ref_ok ? 0 : 1;
    const std::int64_t now = rec.stamp_ns + 1'000'000;
    for (auto it = pending.begin(); it != pending.end();) {
      if (it->at <= k) {
        if (it->seq + kHintMaxLagBlocks >= judged_seq && it->when - last_hint >= kHintMinGapNs) {
          last_hint = it->when;
          hint_until = it->when + kHintHoldNs;
          ++hints;
        }
        it = pending.erase(it);
      } else {
        ++it;
      }
    }
    const GateResult g = gate->process(b, pref);
    judged_seq = rec.seq;
    const bool hint = ai && hint_until > now;
    const AlertState before = alert.state;
    alert = step(alert, &b, now, {g.features.candidate, g.candidate_from_cabin, hint, g.judged, g.removing,
                                  g.features.steady_tone});
    const bool raised = alert.state == AlertState::SIREN && !active(before);
    warnings += raised;
    ++blocks;
    if (trace) {
      std::printf("{\"k\":%ld,\"seq\":%llu,\"src\":\"%s\",\"state\":\"%s\",\"raise\":%d,\"cand\":%d,\"cabin\":%d,"
                  "\"hint\":%d,\"ref\":\"%s\",\"judged\":%d,\"ref_ok\":%u,\"score\":%.3f,\"level\":%.1f,"
                  "\"raw_cand\":%d,\"res_cand\":%d,\"res_level\":%.1f,\"explained\":%d,\"bulk\":%zu,\"raw_level\":%.1f,\"ref_level\":%.1f,\"removed\":%.1f}\n",
                  k, static_cast<unsigned long long>(rec.seq), source_name(rec.source), name(alert.state), raised,
                  g.features.candidate, g.candidate_from_cabin, hint, name(g.ref), g.judged, rec.ref_ok,
                  g.features.score, g.features.level_dbfs, g.raw.candidate, g.residual.candidate,
                  g.residual.level_dbfs, g.explained, gate->bulk_delay(), g.raw.level_dbfs, level_of(pref), g.removed_db);
    }
    if (ai && classifier->on_block(b.samples)) pending.push_back({k + 1, rec.seq, now});
  }
  std::printf("{\"blocks\":%ld,\"warnings\":%ld,\"hints\":%ld,\"ref_missing\":%ld,\"bulk\":%zu,\"taps\":%zu,"
              "\"step\":%.3f}\n",
              blocks, warnings, hints, ref_missing, gate ? gate->bulk_delay() : 0, cfg.taps, cfg.step);
  return 0;
}
