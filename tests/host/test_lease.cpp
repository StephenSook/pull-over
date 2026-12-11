// pullover's age lease: when an update arrives, from when does it count? (Codex review 4.2)
// An update that judged an audio block is only as fresh as that block. If the update waited
// (pullover was paused between receiving it and handling it), restarting the lease at
// handling time would show old audio's state as current for a whole lease.
#include "check.hpp"
#include "common/lease.h"

#include <cstdint>

using po::lease::kLeaseNs;
using po::lease::start;
using po::lease::stale;

int main() {
  constexpr std::int64_t ms = 1'000'000;
  const std::int64_t now = 10'000 * ms;
  // A block judged just now: the lease starts at the block, about now.
  CHECK(start(true, now - 1 * ms, now) == now - 1 * ms);
  CHECK(!stale(start(true, now - 1 * ms, now), now));
  // An update that sat for a second: its block is a second old, so the state is held at once.
  CHECK(start(true, now - 1000 * ms, now) == now - 1000 * ms);
  CHECK(stale(start(true, now - 1000 * ms, now), now));
  // Exactly one lease old is stale; just under is not.
  CHECK(stale(start(true, now - kLeaseNs, now), now));
  CHECK(!stale(start(true, now - kLeaseNs + 1, now), now));
  // A stamp from the future (a clock mix-up) never extends the lease past now.
  CHECK(start(true, now + 500 * ms, now) == now);
  // A heartbeat (no block judged) is fresh as of now: the listener is alive.
  CHECK(start(false, now - 1000 * ms, now) == now);
  CHECK(!stale(start(false, 0, now), now));
  // Codex round 2: a heartbeat that still carries a judged state (SIREN, CLEARING, LISTENING)
  // anchors to its block too, so one that waited past the lease is held, not shown as live.
  CHECK(po::lease::anchors_to_block(true, 0));
  CHECK(po::lease::anchors_to_block(false, po::lease::kJudgedSiren));
  CHECK(po::lease::anchors_to_block(false, po::lease::kJudgedClearing));
  CHECK(po::lease::anchors_to_block(false, po::lease::kJudgedListening));
  CHECK(!po::lease::anchors_to_block(false, 0));  // INCONCLUSIVE: nothing judged yet
  CHECK(!po::lease::anchors_to_block(false, 4));  // NO SOUND: nothing to judge
  return po::test::result();
}
