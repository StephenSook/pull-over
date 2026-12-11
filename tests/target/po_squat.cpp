// Planted attack for tests/target/squat.sh: an ordinary process (the classifier's own uid,
// 1000) connects to the listener first and says hello, to take the classifier's place and
// feed the fusion rule its own hints.
//
//   po_squat --uid 1000 --go <file> [--rounds N]
//   po_squat --show-slot     print the classifier entry of /po_dir (pid, generation)
//   po_squat [--uid N] --fake-death <pid>   send the listener a forged procmgr death pulse
//                            for <pid>; exit 0 if delivered, 3 if the kernel refused it
//
// Started as root, it becomes `uid`, sends hello at once and reports the answer. Its hello
// carries the generation it reads from /po_dir (readable by everyone), so the refusal must
// come from the pid check, not from a missing generation. Then it
// waits for <file> (the script creates it once the real classifier has started) and sends
// N siren hints carrying the newest judged block (fresh), 300 ms apart.
// Exit 0 when the hello and every hint were refused (EPERM or EBUSY): nothing it sent can
// reach the fusion rule. Exit 1 when the listener accepted any of it (the red case).
#include "common/proto.h"
#include "qnx/qnx.hpp"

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
  int uid = 1000, rounds = 10, fake = 0;
  const char* go = nullptr;
  for (int i = 1; i < argc; ++i) {
    const std::string_view a = argv[i];
    if (a == "--uid" && i + 1 < argc) uid = std::atoi(argv[++i]);
    if (a == "--rounds" && i + 1 < argc) rounds = std::atoi(argv[++i]);
    if (a == "--go" && i + 1 < argc) go = argv[++i];
    if (a == "--fake-death" && i + 1 < argc) fake = std::atoi(argv[++i]);
    if (a == "--show-slot") {
      int e = 0;
      const proto::Dir* d = po::qnx::open_dir(false, e);
      if (!d) {
        std::printf("SLOT cannot map /po_dir errno=%d\n", e);
        return 2;
      }
      std::printf("SLOT classifier pid=%d gen=%u\n", d->classifier.pid.load(), d->classifier.gen.load());
      return 0;
    }
  }
  if (getuid() == 0 && (setgid(uid) == -1 || setuid(uid) == -1)) {
    std::printf("SQUAT setuid(%d) failed errno=%d\n", uid, errno);
    return 2;
  }
  if (fake > 0) {
    int e = 0;
    const proto::Dir* d = po::qnx::open_dir(false, e);
    if (!d) return 2;
    const int lc = ConnectAttach(0, d->listener.pid.load(), d->listener.chid.load(), _NTO_SIDE_CHANNEL, 0);
    const int r = lc == -1 ? -1 : MsgSendPulse(lc, 10, proto::kPulseDeath, fake);
    const int pe = r == -1 ? errno : 0;
    std::printf("FAKE uid=%d death pulse for pid %d -> %s errno=%d (%s)\n", (int)getuid(), fake,
                r == -1 ? "refused" : "delivered", pe, std::strerror(pe));
    return r == -1 ? 3 : 0;
  }
  const int coid = name_open(proto::kListenerName, 0);
  if (coid == -1) {
    std::printf("SQUAT name_open(%s) failed errno=%d\n", proto::kListenerName, errno);
    return 2;
  }
  std::uint32_t gen = 0;
  {
    int e = 0;
    if (const proto::Dir* d = po::qnx::open_dir(false, e)) gen = d->classifier.gen.load();
  }
  const proto::HintMsg hello{proto::kMsgHello, 0, 0, gen, 0, 0};
  const int hr = MsgSend(coid, &hello, sizeof hello, nullptr, 0);
  const int he = hr == -1 ? errno : 0;
  std::printf("SQUAT uid=%d pid=%d hello (gen=%u read from /po_dir) -> %s errno=%d (%s)\n", (int)getuid(),
              (int)getpid(), gen, hr == -1 ? "refused" : "ACCEPTED", he, std::strerror(he));
  std::fflush(stdout);
  for (int i = 0; go && i < 200 && access(go, F_OK) != 0; ++i) usleep(100'000);
  // The real classifier has published by now: say hello again with its generation.
  std::uint32_t gen2 = 0;
  {
    int e = 0;
    if (const proto::Dir* d = po::qnx::open_dir(false, e)) gen2 = d->classifier.gen.load();
  }
  const proto::HintMsg hello2{proto::kMsgHello, 0, 0, gen2, 0, 0};
  const int hr2 = MsgSend(coid, &hello2, sizeof hello2, nullptr, 0);
  std::printf("SQUAT second hello (gen=%u, the published one) -> %s errno=%d\n", gen2,
              hr2 == -1 ? "refused" : "ACCEPTED", hr2 == -1 ? errno : 0);
  const int rfd = open("/dev/pullover", O_RDONLY);
  int accepted = 0, refused = 0;
  for (int r = 0; r < rounds; ++r) {
    proto::StateView v{};
    if (rfd != -1) devctl(rfd, DCMD_PO_GET, &v, sizeof v, nullptr);
    const proto::HintMsg h{proto::kMsgHint, 1, 99, v.mic_seq, 0, 0};
    if (MsgSend(coid, &h, sizeof h, nullptr, 0) == -1) {
      ++refused;
      if (r == 0) std::printf("SQUAT hint refused errno=%d (%s)\n", errno, std::strerror(errno));
    } else {
      ++accepted;
      if (accepted == 1) std::printf("SQUAT hint ACCEPTED (mic_seq=%llu)\n", static_cast<unsigned long long>(v.mic_seq));
    }
    usleep(300'000);
  }
  const bool held = hr == -1 && hr2 == -1 && gen2 != 0 && accepted == 0;
  std::printf("SQUAT result hello=%s hints accepted=%d refused=%d -> %s\n", hr == -1 ? "refused" : "accepted", accepted,
              refused, held ? "PASS (squatter refused)" : "FAIL (squatter took the classifier's place)");
  return held ? 0 : 1;
}
