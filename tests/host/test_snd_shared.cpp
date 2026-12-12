// src/mic/snd_shared.h: mic's sound source, as its dispatch thread and its network thread share
// it under g_net.mu (whether the device is open, and the label the blocks carry), in the orders
// the two threads can take (Codex review 3, M2).
//
// Built with -DPO_SND_OLD, the same orders run against mic at commit 1ff8158: there the network
// thread set g_snd_open (an atomic, outside the lock) and then, under the lock, wrote the label it
// had read at the top of its loop (src/mic/main.cpp:610-618, the label read at 691), with no check
// of the request it belonged to; the dispatch thread's same-device check read g_snd_open before
// it took the lock (main.cpp:400-406). That is the red run.
#include "check.hpp"
#include "mic/snd_shared.h"

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <functional>
#include <vector>

namespace {

constexpr std::uint32_t kLive = 1, kReplay = 2;  // stand-ins for proto::kSrcLive and kSrcReplay

struct Net {
  char want[64] = "hw:0,1";
  bool snd = true;
  std::uint32_t raw_src = kReplay;
  std::uint32_t gen = 1;
  std::uint32_t src = 0;
  std::size_t head = 5, size = 7;  // something queued
  bool primed = true;
  std::uint32_t label_gen = 0;
  bool snd_open = false;
};

// The network thread's start for request `gen`, as the steps another thread can run between.
// `label` is what it read at the top of its loop (1ff8158 used it; the fix reads raw_src under
// the lock instead).
std::vector<std::function<void()>> started(Net& n, std::uint32_t gen, std::uint32_t label) {
#if defined(PO_SND_OLD)
  (void)gen;
  return {[&n] { n.snd_open = true; },  // g_snd_open.store(true) before the lock
          [&n, label] {
            n.src = label;
            n.head = n.size = 0;
            n.primed = false;
          }};
#else
  (void)label;
  return {[&n, gen] { po::mic::snd_publish_open(n, gen); }};
#endif
}

bool same_open(const Net& n, const char* path) {
#if defined(PO_SND_OLD)
  return n.snd_open && n.snd && std::strcmp(n.want, path) == 0;
#else
  return po::mic::snd_same_open(n, path);
#endif
}

void relabel(Net& n, std::uint32_t label) {
#if defined(PO_SND_OLD)
  n.raw_src = label;
  n.src = label;
  n.head = n.size = 0;
  n.primed = false;
  ++n.label_gen;
#else
  po::mic::snd_publish_label(n, label);
#endif
}

} // namespace

int main() {
  // 1. The network thread starts (it read REPLAY) while the dispatch thread handles `source snd
  //    --live` for the same device, at every point between the start's steps. However they
  //    interleave, an open device carries the newest request's label (src == raw_src), and the
  //    relabel to LIVE, once accepted, is what the blocks carry.
  for (std::size_t at = 0;; ++at) {
    Net n;
    auto steps = started(n, 1, n.raw_src);
    if (at > steps.size()) break;
    bool relabelled = false;
    for (std::size_t i = 0; i <= steps.size(); ++i) {
      if (i == at && same_open(n, "hw:0,1")) {
        relabel(n, kLive);
        relabelled = true;
      }
      if (i < steps.size()) steps[i]();
    }
    CHECK(n.snd_open);
    CHECK(n.src == n.raw_src);
    if (relabelled) CHECK(n.src == kLive);
  }

  // 2. A newer request (gen 2) replaced this one before the network thread published its start:
  //    nothing shared is written (no open state, no label, the new request's queue kept).
  {
    Net n;
    n.gen = 2;
    n.src = kLive;
    for (auto& f : started(n, 1, kReplay)) f();
    CHECK(!n.snd_open);
    CHECK(n.src == kLive);
    CHECK(n.size == 7);
  }

  // 3. Before the start is published, the dispatch thread does not treat the device as open.
  {
    Net n;
    CHECK(!same_open(n, "hw:0,1"));
    for (auto& f : started(n, 1, n.raw_src)) f();
    CHECK(same_open(n, "hw:0,1"));
    CHECK(!same_open(n, "hw:0,7"));
  }

  // 4. A relabel after the start: the new label, the queue emptied, label_gen bumped.
  {
    Net n;
    for (auto& f : started(n, 1, n.raw_src)) f();
    relabel(n, kLive);
    CHECK(n.src == kLive && n.raw_src == kLive);
    CHECK(n.size == 0 && !n.primed);
    CHECK(n.label_gen == 1);
  }
  return po::test::result();
}
