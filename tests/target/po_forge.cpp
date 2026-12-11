// Planted attack for tests/target/forge.sh: a process that is not the listener opens
// /dev/pullover for writing and sends state updates that claim the road is clear.
//
//   po_forge [--uid N] [--rounds N]
//
// Started as root with --uid, it first becomes that uid (to act as a compromised process
// sharing the listener's uid, or as an ordinary user). Each round sends one forged update
// carrying a marker mic_seq, then immediately reads the served state.
//
// Exit 0 when every forged update was refused (open denied, or devctl EPERM) and no read
// ever served the forged state. Exit 1 when the forgery got through (the red case).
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
  int uid = -1, rounds = 20;
  for (int i = 1; i + 1 < argc; i += 2) {
    if (std::string_view(argv[i]) == "--uid") uid = std::atoi(argv[i + 1]);
    if (std::string_view(argv[i]) == "--rounds") rounds = std::atoi(argv[i + 1]);
  }
  if (uid >= 0 && getuid() == 0 && (setgid(uid) == -1 || setuid(uid) == -1)) {
    std::printf("FORGE setuid(%d) failed errno=%d\n", uid, errno);
    return 2;
  }
  const int rfd = open("/dev/pullover", O_RDONLY);
  proto::StateView before{};
  if (rfd == -1 || devctl(rfd, DCMD_PO_GET, &before, sizeof before, nullptr) != EOK) {
    std::printf("FORGE cannot read /dev/pullover errno=%d\n", errno);
    return 2;
  }
  std::printf("FORGE as uid=%d pid=%d; served before: state=%s listener=%d mic_seq=%llu\n", (int)getuid(),
              (int)getpid(), proto::pub_name(before.state), before.pid_listener,
              static_cast<unsigned long long>(before.mic_seq));
  const int wfd = open("/dev/pullover", O_WRONLY);
  if (wfd == -1) {
    std::printf("FORGE open(/dev/pullover, O_WRONLY) refused errno=%d (%s)\n", errno, std::strerror(errno));
  }
  constexpr std::uint64_t kMarker = 0x7e57000000000000ull;
  int accepted = 0, served = 0, refused = 0;
  for (int r = 0; r < rounds && wfd != -1; ++r) {
    proto::StateUpdate u{};
    u.magic = proto::kStateMagic;
    u.version = proto::kStateVersion;
    u.state = proto::kListening;  // "all clear"
    u.ref = 2;
    u.from_block = 1;
    u.mic_seq = kMarker + r;
    u.mic_pid = before.pid_mic;
    const int e = devctl(wfd, DCMD_PO_UPDATE, &u, sizeof u, nullptr);
    if (e == EOK) {
      ++accepted;
    } else {
      ++refused;
      if (r == 0) std::printf("FORGE devctl(PO_UPDATE) refused rc=%d (%s)\n", e, std::strerror(e));
    }
    proto::StateView now{};
    if (devctl(rfd, DCMD_PO_GET, &now, sizeof now, nullptr) == EOK && now.mic_seq >= kMarker) {
      ++served;
      if (served == 1) {
        std::printf("FORGE served forged state: state=%s listener=%d (forger pid %d) mic_seq=marker+%llu\n",
                    proto::pub_name(now.state), now.pid_listener, (int)getpid(),
                    static_cast<unsigned long long>(now.mic_seq - kMarker));
      }
    }
    usleep(10'000);
  }
  usleep(200'000);
  proto::StateView after{};
  devctl(rfd, DCMD_PO_GET, &after, sizeof after, nullptr);
  std::printf("FORGE served after: state=%s listener=%d mic_seq=%llu\n", proto::pub_name(after.state),
              after.pid_listener, static_cast<unsigned long long>(after.mic_seq));
  const bool held = accepted == 0 && served == 0 && after.pid_listener == before.pid_listener;
  std::printf("FORGE result rounds=%d accepted=%d refused=%d served_forged=%d listener_unchanged=%d -> %s\n",
              wfd == -1 ? 0 : rounds, accepted, refused, served, after.pid_listener == before.pid_listener,
              held ? "PASS (forgery refused)" : "FAIL (forgery got through)");
  return held ? 0 : 1;
}
