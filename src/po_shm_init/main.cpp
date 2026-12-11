// po_shm_init: run once by root at boot, before any other Pull Over process and before
// any user process starts (first in the IFS startup and the SLM order).
//
// Makes /po_dir, /po_mic and /po_ref with O_EXCL: owner root, mode 0644. Writers open them
// while they are still root; everyone else can only read them. An object that already
// exists is accepted only when root owns it and neither group nor others can write it
// (left over from an earlier run since boot). Anything else is an ALERT on slog2 and
// stderr, and exit 1: the object is never unlinked or replaced, and the stack refuses to
// use it.
//
// Exit 0 all three good, 1 an object refused, 2 not root or another error.
#include "common/proto.h"
#include "qnx/qnx.hpp"

#include <cerrno>
#include <cstring>
#include <unistd.h>

namespace proto = po::proto;

int main() {
  po::qnx::Log log;
  log.init("po_shm_init");
  if (geteuid() != 0) {
    log.error("po_shm_init must run as root (uid=%d)", (int)getuid());
    return 2;
  }
  int rc = 0;
  auto report = [&](const char* name, bool ok, int e, const po::qnx::ShmInfo& in) {
    if (ok) {
      log.info("%s %s: owner uid %u mode %o", name, in.created ? "created" : "exists", in.owner, in.mode);
    } else if (e == EPERM) {
      log.error("ALERT %s already exists with owner uid %u mode %o: refused, left in place", name, in.owner,
                in.mode);
      rc = rc ? rc : 1;
    } else {
      log.error("%s: errno=%d (%s)", name, e, std::strerror(e));
      rc = 2;
    }
  };
  for (const char* name : {proto::kMicRing, proto::kRefRing}) {
    int e = 0;
    po::qnx::ShmInfo in{};
    proto::Ring* r = po::qnx::create_ring(name, e, &in);
    // Nobody writes a ring until its writer starts after us: clear a writer left from an
    // earlier run, so a reader never takes old blocks for a live stream.
    if (r) r->h.writer_pid.store(0);
    report(name, r != nullptr, e, in);
    po::qnx::close_ring(r);
  }
  {
    int e = 0;
    po::qnx::ShmInfo in{};
    proto::Dir* d = po::qnx::open_dir(true, e, &in);
    report(proto::kDir, d != nullptr, e, in);
    // No classifier has started yet: a pid left from an earlier run never counts.
    if (d) d->classifier.pid.store(0);
    if (d) d->duck.store(0);  // no warning is up before the listener starts
    po::qnx::close_dir(d);
  }
  {
    int e = 0;
    po::qnx::ShmInfo in{};
    proto::BridgeKey* k = po::qnx::open_key(true, true, proto::kStateUid, e, &in);
    report(proto::kBridgeKey, k != nullptr, e, in);
    if (k) std::memset(k->key, 0, sizeof k->key);  // no bridge has started yet
    po::qnx::close_key(k);
  }
  log.info("po_shm_init %s rc=%d", rc == 0 ? "ok" : "REFUSED", rc);
  return rc;
}
