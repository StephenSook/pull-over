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
// Then, as a separate step, /po_bkey (the bridge's key, owner uid 1002, mode 0400). It
// serves only side requests, so it never decides the exit code: SLM starts the warning
// path only after this program exits 0 (Codex round 3). A refused key is an ALERT and is
// left in place; pullover then refuses every side request from the bridge (fail closed)
// and everything else runs.
//
// Exit 0 the dir and both rings good (whatever the key), 1 one of them refused, 2 not root
// or another error.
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
  log.info("po_shm_init %s rc=%d", rc == 0 ? "ok" : "REFUSED", rc);
  {
    // The key: reported, never counted in rc.
    int e = 0;
    po::qnx::ShmInfo in{};
    proto::BridgeKey* k = po::qnx::open_key(true, true, proto::kStateUid, e, &in);
    if (k) {
      std::memset(k->key, 0, sizeof k->key);  // no bridge has started yet
      log.info("%s %s: owner uid %u mode %o", proto::kBridgeKey, in.created ? "created" : "exists", in.owner, in.mode);
    } else if (e == EPERM) {
      log.error("ALERT %s already exists with owner uid %u mode %o: refused, left in place; side requests "
                "from the bridge will be refused, the warning path is not affected",
                proto::kBridgeKey, in.owner, in.mode);
    } else {
      log.error("%s: errno=%d (%s); side requests from the bridge will be refused, the warning path is not "
                "affected", proto::kBridgeKey, e, std::strerror(e));
    }
    po::qnx::close_key(k);
  }
  return rc;
}
