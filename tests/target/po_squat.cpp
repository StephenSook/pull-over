// Planted attack for tests/target/squat.sh: an ordinary process (the classifier's own uid,
// 1000) connects to the listener first and says hello, to take the classifier's place and
// feed the fusion rule its own hints.
//
//   po_squat --uid 1000 --go <file> [--rounds N]
//
// Started as root, it becomes `uid`, sends hello at once and reports the answer. Then it
// waits for <file> (the script creates it once the real classifier has started) and sends
// N siren hints carrying the newest judged block (fresh), 300 ms apart.
// Exit 0 when the hello and every hint were refused (EPERM or EBUSY): nothing it sent can
// reach the fusion rule. Exit 1 when the listener accepted any of it (the red case).
#include "common/proto.h"

#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <devctl.h>
#include <fcntl.h>
#include <string_view>
#include <sys/iofunc.h>
#include <sys/dispatch.h>
#include <sys/neutrino.h>
#include <unistd.h>

namespace proto = po::proto;

int main(int argc, char** argv) {
  int uid = 1000, rounds = 10;
  const char* go = nullptr;
  for (int i = 1; i < argc; ++i) {
    const std::string_view a = argv[i];
    if (a == "--uid" && i + 1 < argc) uid = std::atoi(argv[++i]);
    if (a == "--rounds" && i + 1 < argc) rounds = std::atoi(argv[++i]);
    if (a == "--go" && i + 1 < argc) go = argv[++i];
  }
  if (getuid() == 0 && (setgid(uid) == -1 || setuid(uid) == -1)) {
    std::printf("SQUAT setuid(%d) failed errno=%d\n", uid, errno);
    return 2;
  }
  const int coid = name_open(proto::kListenerName, 0);
  if (coid == -1) {
    std::printf("SQUAT name_open(%s) failed errno=%d\n", proto::kListenerName, errno);
    return 2;
  }
  const proto::HintMsg hello{proto::kMsgHello, 0, 0, 0};
  const int hr = MsgSend(coid, &hello, sizeof hello, nullptr, 0);
  const int he = hr == -1 ? errno : 0;
  std::printf("SQUAT uid=%d pid=%d hello -> %s errno=%d (%s)\n", (int)getuid(), (int)getpid(),
              hr == -1 ? "refused" : "ACCEPTED", he, std::strerror(he));
  std::fflush(stdout);
  for (int i = 0; go && i < 200 && access(go, F_OK) != 0; ++i) usleep(100'000);
  const int rfd = open("/dev/pullover", O_RDONLY);
  int accepted = 0, refused = 0;
  for (int r = 0; r < rounds; ++r) {
    proto::StateView v{};
    if (rfd != -1) devctl(rfd, DCMD_PO_GET, &v, sizeof v, nullptr);
    const proto::HintMsg h{proto::kMsgHint, 1, 99, v.mic_seq};
    if (MsgSend(coid, &h, sizeof h, nullptr, 0) == -1) {
      ++refused;
      if (r == 0) std::printf("SQUAT hint refused errno=%d (%s)\n", errno, std::strerror(errno));
    } else {
      ++accepted;
      if (accepted == 1) std::printf("SQUAT hint ACCEPTED (mic_seq=%llu)\n", static_cast<unsigned long long>(v.mic_seq));
    }
    usleep(300'000);
  }
  const bool held = hr == -1 && accepted == 0;
  std::printf("SQUAT result hello=%s hints accepted=%d refused=%d -> %s\n", hr == -1 ? "refused" : "accepted", accepted,
              refused, held ? "PASS (squatter refused)" : "FAIL (squatter took the classifier's place)");
  return held ? 0 : 1;
}
