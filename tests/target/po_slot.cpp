// Unit test of the classifier slot in /po_dir (src/common/slot.h), for the host
// (run.py host-test po_slot) and the guest. The guest cannot force a pid to be reused, so
// the reuse case is checked here on the logic itself.
#include "common/slot.h"

#include <cstdio>

namespace {
int failed = 0;
void check(bool ok, const char* what) {
  std::printf("%s %s\n", ok ? "PASS" : "FAIL", what);
  failed += !ok;
}
} // namespace

int main() {
  using namespace po::proto;
  ClassifierSlot s{};
  check(!slot_admits(s, 0, 0) && !slot_admits(s, 100, 0), "empty slot admits nobody");

  const std::uint32_t g1 = slot_publish(s, 100);
  check(g1 != 0, "a published generation is never 0");
  check(slot_admits(s, 100, g1), "the published pid with its generation binds");
  check(!slot_admits(s, 100, g1 + 1) && !slot_admits(s, 100, 0), "the right pid with another generation is refused");
  check(!slot_admits(s, 101, g1), "another pid with the published generation is refused");

  check(slot_clear_if(s, 100), "the death of pid 100 clears its slot");
  check(!slot_admits(s, 100, g1), "reuse: a new process with pid 100 and the old generation is refused");
  check(!slot_clear_if(s, 100), "a second death report for 100 changes nothing");

  const std::uint32_t g2 = slot_publish(s, 200);
  check(g2 != g1, "a new classifier gets a new generation");
  check(!slot_clear_if(s, 100), "a late death report for the old pid does not clear the new classifier");
  check(slot_admits(s, 200, g2), "the new classifier still binds after the late report");
  check(!slot_admits(s, 200, g1), "the new pid with the old generation is refused");

  const std::uint32_t g3 = slot_publish(s, 300);  // replaced while 200 still ran
  check(!slot_clear_if(s, 200), "the replaced classifier's death does not clear its successor");
  check(slot_admits(s, 300, g3), "the successor binds");

  s.gen.store(0xffffffffu);
  const std::uint32_t gw = slot_publish(s, 400);
  check(gw != 0 && slot_admits(s, 400, gw), "the generation skips 0 when it wraps");
  check(!slot_clear_if(s, 0) && !slot_clear_if(s, -1), "pid 0 or below never clears");

  std::printf("SLOT verdict failed=%d rc=%d\n", failed, failed ? 1 : 0);
  return failed ? 1 : 0;
}
