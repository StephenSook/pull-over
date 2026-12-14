// po_pulse: test helper (root) that sends the listener a death pulse naming <pid>, the pulse
// procmgr sends when a process dies. With a live <pid> it is a forged report.
//
//   po_pulse death <pid>
//   po_pulse coid <pid>     sends process <pid> (the classifier) a "connection died" pulse for each
//                           side-channel connection number from 0 to 20, as one that comes late
//                           would: the connections themselves are alive
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sys/dispatch.h>
#include <sys/neutrino.h>

#include "common/proto.h"

int main(int argc, char** argv) {
  if (argc == 3 && std::strcmp(argv[1], "coid") == 0) {
    int sent = 0;
    for (int chid = 1; chid <= 4; ++chid) {
      const int c = ConnectAttach(0, std::atoi(argv[2]), chid, _NTO_SIDE_CHANNEL, 0);
      if (c == -1) continue;
      for (int n = 0; n <= 20; ++n) {  // name_open() gives a side-channel connection
        sent += MsgSendPulse(c, 10, _PULSE_CODE_COIDDEATH, _NTO_SIDE_CHANNEL | n) == 0;
      }
      ConnectDetach(c);
    }
    std::printf("po_pulse coid %s sent=%d\n", argv[2], sent);
    return sent > 0 ? 0 : 1;
  }
  if (argc != 3 || std::strcmp(argv[1], "death") != 0) {
    std::fprintf(stderr, "usage: po_pulse death|coid <pid>\n");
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
