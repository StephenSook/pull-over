// The warning must not flicker. Every client draws SIREN, CLEARING and LISTENING
// differently (CLEARING is a dashed ring, a caution tone, "Siren fading"), so each change is
// a visible flash and a haptic pulse. Bound: within one warning, from the block it is raised
// to the block it ends (LISTENING), at most 2 visible changes in any second (16 blocks of
// 64 ms), on any input. The block a warning is raised on (onset, what PREREG's hit rule
// reads) stays where it was; a warning may only end later.
//
// 1. recorded(): the per-block siren decisions of the first replay in
//    evidence/target/wow-green.log (seq 145 to 191, the held-out siren 6 dB under music),
//    rebuilt from the listener's transition lines. Under the first state machine they gave
//    10 changes between SIREN and CLEARING in 23 blocks, and SIREN, CLEARING, LISTENING
//    within 2 blocks at the end.
// 2. random_inputs(): random siren and miss sequences. The bound holds on every one; onset
//    equals the first state machine's (clear after 10 misses); the active blocks (SIREN or
//    CLEARING) equal the same rules with kClearBlocks misses to clear, so the hold changes
//    only the label; every warning starts as SIREN.
#include "check.hpp"
#include "signals.hpp"
#include "core/state.hpp"

#include <algorithm>
#include <random>
#include <string>
#include <vector>

using namespace po::core;
using namespace po::test;

namespace {

constexpr std::size_t kSecondBlocks = 16; // any 1 s window holds at most 16 block stamps

std::vector<AlertState> run(std::uint64_t first_seq, const std::string& decisions, bool cabin = false) {
  std::vector<AlertState> out;
  AlertMemory alert;
  std::uint64_t seq = first_seq;
  for (const char d : decisions) {
    auto block = new_block(seq++);
    block.samples[0] = 1;
    alert = step(alert, &block, block.stamp_ns + 5 * kNanosecondsPerMillisecond, {d == 'P', cabin && d == 'P'});
    out.push_back(alert.state);
  }
  return out;
}

bool active(AlertState s) { return s == AlertState::SIREN || s == AlertState::CLEARING; }

// The rules of the first state machine for what PREREG reads: raised after kRaiseBlocks
// consecutive siren blocks (once warm), active until `clear` consecutive misses.
std::vector<bool> legacy_active(const std::string& decisions, std::size_t clear) {
  std::vector<bool> out;
  bool on = false;
  std::size_t seen = 0, cand = 0, neg = 0;
  for (const char d : decisions) {
    seen = seen < tuning::kWarmupBlocks ? seen + 1 : seen;
    if (d == 'P') {
      cand = cand < tuning::kRaiseBlocks ? cand + 1 : cand;
      neg = 0;
      on = seen >= tuning::kWarmupBlocks && (on || cand >= tuning::kRaiseBlocks);
    } else {
      cand = 0;
      neg = on ? neg + 1 : 0;
      if (neg >= clear) on = false;
    }
    out.push_back(seen >= tuning::kWarmupBlocks && on);
  }
  return out;
}

std::size_t most_in_a_second(const std::vector<std::size_t>& at) {
  std::size_t most = 0;
  for (std::size_t i = 0; i < at.size(); ++i) {
    std::size_t n = 0;
    for (std::size_t j = i; j < at.size() && at[j] < at[i] + kSecondBlocks; ++j) ++n;
    most = n > most ? n : most;
  }
  return most;
}

// The most visible changes in any second within one warning: its raise, every change
// between SIREN and CLEARING, and its end. A new warning's raise starts a new count (the
// raise is never delayed).
std::size_t worst_warning(const std::vector<AlertState>& states) {
  std::size_t worst = 0;
  std::vector<std::size_t> at;
  for (std::size_t i = 1; i < states.size(); ++i) {
    const bool was = active(states[i - 1]), is = active(states[i]);
    if (!was && is) at.assign(1, i);
    if (was && is && states[i] != states[i - 1]) at.push_back(i);
    if (was && !is) at.push_back(i);
    if (was || is) worst = std::max(worst, most_in_a_second(at));
  }
  return worst;
}

std::size_t first_siren(const std::vector<AlertState>& states) {
  for (std::size_t i = 0; i < states.size(); ++i) {
    if (states[i] == AlertState::SIREN) return i;
  }
  return states.size();
}

void recorded() {
  // seq 145-147 miss, 148-153 siren, 154-155 miss, 156-158 siren, 159 miss, 160-162 siren,
  // 163 miss, 164-171 siren, 172 miss, 173-174 siren, 175-191 miss.
  const std::string d = "NNNPPPPPPNNPPPNPPPNPPPPPPPPNPPNNNNNNNNNNNNNNNNN";
  CHECK(d.size() == 47);
  const auto states = run(145, d);
  CHECK(worst_warning(states) <= 2);
  CHECK(first_siren(states) == 153 - 145);  // onset unchanged
  const auto legacy = legacy_active(d, tuning::kClearBlocks);
  for (std::size_t i = 0; i < d.size(); ++i) CHECK(active(states[i]) == legacy[i]);
}

void random_inputs() {
  std::mt19937 rng(20261211);
  for (int trial = 0; trial < 2000; ++trial) {
    std::uniform_real_distribution<double> p_dist(0.05, 0.95);
    const double p = p_dist(rng);
    std::bernoulli_distribution siren(p);
    std::uniform_int_distribution<int> len(16, 400);
    std::string d(static_cast<std::size_t>(len(rng)), 'N');
    for (auto& c : d) c = siren(rng) ? 'P' : 'N';
    if (trial % 3 == 0) {  // bursts: a raise, then runs of misses of every length
      std::uniform_int_distribution<int> run_len(1, 12);
      std::string b = "NNNNNNNNPPPPPPPP";
      while (b.size() < d.size()) {
        b.append(static_cast<std::size_t>(run_len(rng)), 'N');
        b.append(static_cast<std::size_t>(run_len(rng)), 'P');
      }
      d = b.substr(0, d.size());
    }
    const auto states = run(1000, d);
    // The same bound when the decisions come from the cabin residual (raised on 6 of 8).
    CHECK(worst_warning(run(1000, d, true)) <= 2);
    const auto legacy = legacy_active(d, tuning::kClearBlocks);
    const auto first = legacy_active(d, 10);  // the first state machine cleared after 10 misses
    CHECK(worst_warning(states) <= 2);
    bool same = true;
    for (std::size_t i = 0; i < d.size(); ++i) same = same && active(states[i]) == legacy[i];
    CHECK(same);
    bool raised_as_siren = true;  // every start of a warning shows SIREN, as before
    for (std::size_t i = 0; i < d.size(); ++i) {
      if (legacy[i] && (i == 0 || !legacy[i - 1])) raised_as_siren = raised_as_siren && states[i] == AlertState::SIREN;
    }
    CHECK(raised_as_siren);
    std::size_t legacy_onset = first.size();
    for (std::size_t i = 0; i < first.size(); ++i) {
      if (first[i]) {
        legacy_onset = i;
        break;
      }
    }
    CHECK(first_siren(states) == legacy_onset);
  }
}

} // namespace

int main() {
  recorded();
  random_inputs();
  return result();
}
