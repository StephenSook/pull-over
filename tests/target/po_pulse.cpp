// po_pulse: test helper (root) that sends the listener a death pulse naming <pid>, the pulse
// procmgr sends when a process dies. With a live <pid> it is a forged report.
//
//   po_pulse death <pid>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sys/dispatch.h>
#include <sys/neutrino.h>

#include "common/proto.h"

int main(int argc, char** argv) {
  if (argc != 3 || std::strcmp(argv[1], "death") != 0) {
    std::fprintf(stderr, "usage: po_pulse death <pid>\n");
    return 2;
  }
  const int coid = name_open(po::proto::kListenerName, 0);
  if (coid == -1) {
    std::printf("po_pulse: name_open %s errno=%d (%s)\n", po::proto::kListenerName, errno, std::strerror(errno));
    return 2;
  }
  const int rc = MsgSendPulse(coid, 10, po::proto::kPulseDeath, std::atoi(argv[2]));
  const int e = rc == -1 ? errno : 0;
  std::printf("po_pulse death %s sent rc=%d errno=%d\n", argv[2], rc, e);
  name_close(coid);
  return rc == -1 ? 1 : 0;
}
