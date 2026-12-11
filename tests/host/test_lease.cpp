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
  return po::test::result();
}
