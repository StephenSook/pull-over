// po_bridgeslot: test helper (root) that writes the bridge's entry in /po_dir, to play the
// cases a real system reaches only by chance (a dead bridge's pid number taken by another
// process).
//
//   po_bridgeslot show            print the entry
//   po_bridgeslot key             print the key in /po_bkey as hex (for a test to copy)
//   po_bridgeslot publish <pid>   name <pid> as the bridge, as a starting bridge does
//   po_bridgeslot setpid <pid>    change only the pid, as if another process now held the
//                                 named pid number (pid reuse)
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "common/proto.h"
#include "qnx/qnx.hpp"

int main(int argc, char** argv) {
  int e = 0;
  po::proto::Dir* d = po::qnx::open_dir(argc >= 3, e);
  if (!d) {
    std::printf("po_bridgeslot: /po_dir not opened errno=%d (%s)\n", e, std::strerror(e));
    return 2;
  }
  int rc = 0;
  if (argc == 3 && std::strcmp(argv[1], "publish") == 0) {
    po::proto::slot_publish(d->bridge, std::atoi(argv[2]));
  } else if (argc == 3 && std::strcmp(argv[1], "setpid") == 0) {
    d->bridge.pid.store(std::atoi(argv[2]));
  } else if (argc == 2 && std::strcmp(argv[1], "key") == 0) {
    // The bridge's key from /po_bkey, as 32 hex digits on stdout (for a test to copy; the
    // test keeps it in a file and never prints it).
    int ke = 0;
    po::proto::BridgeKey* k = po::qnx::open_key(false, false, po::proto::kStateUid, ke);
    if (!k) {
      std::fprintf(stderr, "po_bridgeslot: /po_bkey not opened errno=%d\n", ke);
      po::qnx::close_dir(d);
      return 2;
    }
    std::int32_t pid = 0;
    std::uint8_t key[po::proto::kKeyLen];
    if (!po::proto::key_read(*k, pid, key)) {
      std::fprintf(stderr, "po_bridgeslot: the key is being rewritten; try again\n");
      po::qnx::close_key(k);
      po::qnx::close_dir(d);
      return 2;
    }
    for (std::size_t i = 0; i < po::proto::kKeyLen; ++i) std::printf("%02x", key[i]);
    std::printf("\n");
    po::qnx::close_key(k);
    po::qnx::close_dir(d);
    return 0;
  } else if (!(argc == 2 && std::strcmp(argv[1], "show") == 0)) {
    std::fprintf(stderr, "usage: po_bridgeslot show | key | publish <pid> | setpid <pid>\n");
    rc = 2;
  }
  std::printf("bridge entry: pid=%d gen=%u\n", d->bridge.pid.load(), d->bridge.gen.load());
  po::qnx::close_dir(d);
  return rc;
}
