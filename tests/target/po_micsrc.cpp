// po_micsrc: asks mic for a source with a raw devctl, without pullctl's own checks, so the
// test sees what mic itself accepts.
//
//   po_micsrc none|wav|tcp|gate <path or host:port> <live 0|1>
//
// Prints "po_micsrc kind=<k> path=<p> live=<l> rc=<errno> (<text>)" and exits 0 when mic
// accepted the source, 1 when it refused, 2 on a usage or open error.
#include "common/proto.h"

#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <devctl.h>
#include <fcntl.h>
#include <string_view>
#include <unistd.h>

namespace proto = po::proto;

int main(int argc, char** argv) {
  if (argc != 4) {
    std::fprintf(stderr, "usage: po_micsrc none|wav|tcp|gate <path or host:port> <live 0|1>\n");
    return 2;
  }
  const std::string_view kind = argv[1];
  proto::MicSource s{};
  if (kind == "none") {
    s.kind = proto::kMicNone;
  } else if (kind == "wav") {
    s.kind = proto::kMicWav;
  } else if (kind == "tcp") {
    s.kind = proto::kMicTcp;
  } else if (kind == "gate") {
    s.kind = proto::kMicGate;
  } else {
    return 2;
  }
  std::snprintf(s.path, sizeof s.path, "%s", argv[2]);
  s.live = static_cast<std::uint8_t>(std::atoi(argv[3]) != 0);
  const int fd = open("/dev/mic", O_RDWR);
  if (fd == -1) {
    std::printf("po_micsrc: open /dev/mic: %s\n", std::strerror(errno));
    return 2;
  }
  const int e = devctl(fd, DCMD_MIC_SOURCE, &s, sizeof s, nullptr);
  close(fd);
  const int rc = e != EOK ? e : s.rc;
  std::printf("po_micsrc kind=%s path=%s live=%d rc=%d (%s)\n", argv[1], argv[2], s.live, rc,
              rc ? std::strerror(rc) : "accepted");
  return rc == 0 ? 0 : 1;
}
