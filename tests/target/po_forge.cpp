// Planted attack for tests/target/forge.sh: a process that is not the listener opens
// /dev/pullover for writing and sends state updates that claim the road is clear.
//
//   po_forge [--uid N] [--rounds N]
//   po_forge --plant-dir [--rounds N]   (as root; see below)
//   po_forge --unlink-dir               (as root; test cleanup)
//
// Started as root with --uid, it first becomes that uid (to act as a compromised process
// sharing the listener's uid, or as an ordinary user). Each round sends one forged update
// carrying a marker mic_seq, then immediately reads the served state.
//
// --plant-dir: the name /po_dir is freed (as at boot before root's init), a child running
// as uid 1000 creates /po_dir naming this process as the listener, and this process then
// becomes uid 1001 and forges updates. A directory from the wrong owner must not bind it.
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
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>

namespace proto = po::proto;

// A child at uid 1000 creates /po_dir naming `listener_pid`. Returns 0 on success.
int plant_dir(int listener_pid) {
  shm_unlink(proto::kDir);
  const pid_t child = fork();
  if (child == 0) {
    if (setgid(1000) == -1 || setuid(1000) == -1) _exit(2);
    const int fd = shm_open(proto::kDir, O_RDWR | O_CREAT | O_EXCL, 0666);
    if (fd == -1 || ftruncate(fd, sizeof(proto::Dir)) == -1) _exit(3);
    void* m = mmap(nullptr, sizeof(proto::Dir), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (m == MAP_FAILED) _exit(4);
    auto* d = static_cast<proto::Dir*>(m);
    d->magic = proto::kDirMagic;
    d->listener.chid.store(1);
    d->listener.pid.store(listener_pid);
    _exit(0);
  }
  int st = 0;
  waitpid(child, &st, 0);
  const int rc = WIFEXITED(st) ? WEXITSTATUS(st) : 9;
  std::printf("FORGE planted /po_dir as uid 1000 naming pid %d as the listener: rc=%d\n", listener_pid, rc);
  return rc;
}

int main(int argc, char** argv) {
  int uid = -1, rounds = 20;
  bool plant = false;
  for (int i = 1; i < argc; ++i) {
    const std::string_view a = argv[i];
    if (a == "--uid" && i + 1 < argc) uid = std::atoi(argv[++i]);
    if (a == "--rounds" && i + 1 < argc) rounds = std::atoi(argv[++i]);
    if (a == "--plant-dir") plant = true;
    if (a == "--unlink-dir") {
      const int r = shm_unlink(proto::kDir);
      std::printf("FORGE cleanup shm_unlink(/po_dir) rc=%d errno=%d\n", r, r ? errno : 0);
      return 0;
    }
  }
  if (plant) {
    if (getuid() != 0 || plant_dir(getpid()) != 0) {
      std::printf("FORGE could not plant /po_dir (run as root)\n");
      return 2;
    }
    uid = static_cast<int>(proto::kWarnUid);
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
