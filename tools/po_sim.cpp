// po_sim: a host model of Pull Over's decision path, for offline evaluation (ml/sim_eval.py).
//
// Per 64 ms block it does what the listener's judge() does (src/listener/main.cpp): the
// residual gate (core::ResidualGate) on the microphone block and the stereo's reference
// block for the same interval, then core::step() with the classifier hint. With --ai it
// also models the classifier process (src/classifier/main.cpp): the same front end and int8
// network (src/classifier/sirennet.hpp), a 32-frame window every --hop frames, a reset at the
// start of the stream, at most one hint every 250 ms, and the listener's hint hold (1.1 s).
//
// Time is counted in blocks only (block k is stamped k * 64 ms). Nothing here measures or
// models QNX timing. One assumption is made about order: a hint about a window that ends
// with block j is first usable when the listener judges block j + 1 + --hint-delay.
//
// Usage: po_sim --mic m.wav [--ref r.wav] [--ai] [--hop F] [--hint-delay D] [--onset N]
//               [--drop P --seed S] [--settle N] [--trace]
//   --ref     the stereo's reference, sample-aligned with the listener's reference window
//             for each microphone block (ml/sim_eval.py builds it); none = gate off
//   --drop P  each block's reference goes missing with probability P (seeded): the stereo
//             was late with that block, as under load
//   --settle N  also count the warnings raised at block N or later (late_warnings)
// Prints one JSON line: blocks, onset, the first SIREN block, warnings raised, hints.
// Exit 0, or 2 on a usage or file error.
#include "classifier/sirennet.hpp"
#include "common/wav.h"
#include "core/nlms.hpp"
#include "core/state.hpp"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <string_view>
#include <vector>

namespace {

using namespace po::core;
namespace pc = po::classifier;
namespace nm = pullover::model;

constexpr std::size_t kFrames = static_cast<std::size_t>(nm::kFrames);
constexpr std::size_t kHalf = kBlockSamples / 2;
constexpr std::int64_t kHintHoldNs = 1'100'000'000;  // listener: kHintHoldNs
constexpr std::int64_t kHintMinGapNs = 250'000'000;  // classifier and listener: kHintMinGapNs

// The classifier process, block by block (src/classifier/main.cpp on_block() and judge()).
class Classifier {
 public:
  explicit Classifier(std::size_t hop) : hop_(hop) {}

  // Returns true when this block completed a window the network calls siren.
  bool on_block(const std::int16_t* samples) {
    bool siren = false;
    if (have_tail_) {
      std::memcpy(joined_, tail_, sizeof tail_);
      std::memcpy(joined_ + kHalf, samples, kHalf * sizeof(std::int16_t));
      push(joined_);
    }
    push(samples);
    std::memcpy(tail_, samples + kHalf, sizeof tail_);
    have_tail_ = true;
    if (seen_ >= kFrames && since_ >= hop_) {
      since_ = 0;
      for (std::size_t k = 0; k < kFrames; ++k) order_[k] = &frames_[(seen_ - kFrames + k) % kFrames];
      pc::quantize(order_, input_);
      net_.forward(input_, logits_);
      siren = pc::Net::siren(logits_);
      ++windows_;
    }
    return siren;
  }
  std::size_t windows() const { return windows_; }

 private:
  void push(const std::int16_t* pcm) {
    fe_.frame(pcm, frames_[seen_ % kFrames]);
    ++seen_;
    ++since_;
  }
  std::size_t hop_;
  pc::FrontEnd fe_;
  pc::Net net_;
  std::array<pc::LogMelFrame, kFrames> frames_{};
  const pc::LogMelFrame* order_[kFrames]{};
  pc::Input input_{};
  pc::Logits logits_{};
  std::int16_t tail_[kHalf]{};
  std::int16_t joined_[kBlockSamples]{};
  bool have_tail_ = false;
  std::size_t seen_ = 0;
  std::size_t since_ = 0;
  std::size_t windows_ = 0;
};

bool active(AlertState s) { return s == AlertState::SIREN || s == AlertState::CLEARING; }

// The reference delay the gate applies, in samples (-1 for a build that has none).
template <typename Gate>
long bulk_of(const Gate& gate) {
  if constexpr (requires { gate.bulk_delay(); }) {
    return static_cast<long>(gate.bulk_delay());
  } else {
    return -1;
  }
}

// What the listener passes to core::step(). The base commit's GateResult and AlertInput
// have no `judged` (every block was judged then); this tool builds against both trees.
template <typename G, typename I = AlertInput>
I input_of(const G& g, bool hint) {
  I in{};
  in.candidate = g.features.candidate;
  in.candidate_from_cabin = g.candidate_from_cabin;
  in.classifier_hint = hint;
  if constexpr (requires(I x, G y) { x.judged = y.judged; }) {
    in.judged = g.judged;
  }
  return in;
}

void usage() {
  std::fprintf(stderr,
               "usage: po_sim --mic m.wav [--ref r.wav] [--ai] [--hop F] [--hint-delay D] [--onset N] "
               "[--drop P --seed S] [--settle N] [--trace]\n");
}

} // namespace

int main(int argc, char** argv) {
  const char* mic_path = nullptr;
  const char* ref_path = nullptr;
  bool ai = false;
  bool trace = false;
  std::size_t hop = 16;
  long hint_delay = 0;
  long onset = -1;
  long settle = 0;
  double drop = 0;
  unsigned seed = 1;
  for (int i = 1; i < argc; ++i) {
    const std::string_view a = argv[i];
    const bool more = i + 1 < argc;
    if (a == "--mic" && more) mic_path = argv[++i];
    else if (a == "--ref" && more) ref_path = argv[++i];
    else if (a == "--ai") ai = true;
    else if (a == "--trace") trace = true;
    else if (a == "--hop" && more) hop = std::strtoul(argv[++i], nullptr, 10);
    else if (a == "--hint-delay" && more) hint_delay = std::strtol(argv[++i], nullptr, 10);
    else if (a == "--onset" && more) onset = std::strtol(argv[++i], nullptr, 10);
    else if (a == "--settle" && more) settle = std::strtol(argv[++i], nullptr, 10);
    else if (a == "--drop" && more) drop = std::strtod(argv[++i], nullptr);
    else if (a == "--seed" && more) seed = static_cast<unsigned>(std::strtoul(argv[++i], nullptr, 10));
    else {
      usage();
      return 2;
    }
  }
  if (!mic_path || hop == 0 || hint_delay < 0 || drop < 0 || drop > 1) {
    usage();
    return 2;
  }
  std::vector<std::int16_t> mic, ref;
  if (const char* e = po::wav::load(mic_path, mic, po::wav::kSongMaxBytes)) {
    std::fprintf(stderr, "mic %s: %s\n", mic_path, e);
    return 2;
  }
  if (ref_path) {
    if (const char* e = po::wav::load(ref_path, ref, po::wav::kSongMaxBytes)) {
      std::fprintf(stderr, "ref %s: %s\n", ref_path, e);
      return 2;
    }
  }
  const std::size_t blocks = mic.size() / kBlockSamples;
  std::mt19937 rng(seed);
  std::uniform_real_distribution<double> u(0, 1);

  static ResidualGate gate_on(true);
  static ResidualGate gate_off(false);
  ResidualGate& gate = ref_path ? gate_on : gate_off;
  static Classifier classifier(hop);
  AlertMemory alert;
  static Block b;
  static Block r;
  long first_siren = -1;
  long warnings = 0;
  long late_warnings = 0;
  long hints = 0;
  long dropped = 0;
  std::int64_t hint_until = 0;
  std::int64_t last_hint = -kHintMinGapNs;
  // A hint from the window ending at block j, usable from block j + 1 + hint_delay.
  std::vector<long> pending;
  for (std::size_t k = 0; k < blocks; ++k) {
    b.seq = k + 1;  // the ring's first block is 1
    b.stamp_ns = static_cast<std::int64_t>(k + 1) * kBlockPeriodNs;
    std::memcpy(b.samples, mic.data() + k * kBlockSamples, sizeof b.samples);
    const Block* pref = nullptr;
    if (ref_path && (k + 1) * kBlockSamples <= ref.size()) {
      const bool lost = drop > 0 && u(rng) < drop;
      dropped += lost;
      if (!lost) {
        r.seq = b.seq;
        r.stamp_ns = b.stamp_ns;
        std::memcpy(r.samples, ref.data() + k * kBlockSamples, sizeof r.samples);
        pref = &r;
      }
    }
    // Deliver hints that have reached the listener by now (listener: on_message()).
    const std::int64_t now = b.stamp_ns + 1'000'000;  // the listener judges soon after the stamp
    for (auto it = pending.begin(); it != pending.end();) {
      if (*it <= static_cast<long>(k)) {
        if (now - last_hint >= kHintMinGapNs) {
          last_hint = now;
          hint_until = now + kHintHoldNs;
          ++hints;
        }
        it = pending.erase(it);
      } else {
        ++it;
      }
    }
    const GateResult g = gate.process(b, pref);
    const bool hint = ai && hint_until > now;
    const AlertState before = alert.state;
    alert = step(alert, &b, now, input_of(g, hint));
    if (alert.state == AlertState::SIREN && before != AlertState::SIREN && first_siren < 0) {
      first_siren = static_cast<long>(k);
    }
    if (alert.state == AlertState::SIREN && !active(before)) {
      ++warnings;
      late_warnings += static_cast<long>(k) >= settle;
    }
    if (trace) {
      std::printf("{\"k\":%zu,\"state\":\"%s\",\"cand\":%d,\"cabin\":%d,\"hint\":%d,\"ref\":\"%s\",\"score\":%.3f,"
                  "\"level\":%.1f,\"raw_cand\":%d,\"res_cand\":%d,\"res_level\":%.1f,\"peak\":%.0f}\n",
                  k, name(alert.state), g.features.candidate, g.candidate_from_cabin, hint, name(g.ref),
                  g.features.score, g.features.level_dbfs, g.raw.candidate, g.residual.candidate,
                  g.residual.level_dbfs, g.features.peak_hz);
    }
    // The classifier reads the same block after the listener has judged it.
    if (ai && classifier.on_block(b.samples)) {
      pending.push_back(static_cast<long>(k) + 1 + hint_delay);
    }
  }
  std::printf("{\"blocks\":%zu,\"onset\":%ld,\"first_siren\":%ld,\"warnings\":%ld,\"late_warnings\":%ld,"
              "\"hints\":%ld,"
              "\"windows\":%zu,\"ref_dropped\":%ld,\"bulk\":%ld,\"final\":\"%s\"}\n",
              blocks, onset, first_siren, warnings, late_warnings, hints, ai ? classifier.windows() : 0, dropped,
              bulk_of(gate), name(alert.state));
  return 0;
}
