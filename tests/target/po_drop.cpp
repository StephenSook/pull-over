// po_drop: drop_privileges() must end with the target uid as the effective uid too, and must
// fail when the ability change fails (Codex review 5.2).
//
//   po_drop          (run as root)
//   po_drop --saved  (run by an ordinary user from a setuid-root copy)
//   po_drop --unpriv (run by an ordinary user, uid 1000, who has supplementary groups)
//
// Starts as root, sets the real uid to 1000 and keeps the effective uid at 0 (setreuid),
// then calls drop_privileges(1000). The old function skipped setuid() because the real uid
// already matched, so the process kept effective uid 0, and its success check (attaching a
// path now fails) passed anyway, because the PATHSPACE ability was denied to root too.
// --saved (Codex round 2): a setuid-root copy run by uid 1000 starts with real 1000, effective
// and saved 0; it sets its effective uid to 1000, so real and effective are already 1000
// while the saved uid is still 0. The old function then skipped the change, and the
// process could later take uid 0 back from its saved uid.
// --unpriv (Codex round 3): already uid 1000 in every id, so nothing needs root back, but the
// supplementary groups (qnxuser is in sudo, abuild, screen and sensor) give file access the
// stack must not keep. Pass when drop_privileges either clears them or refuses (nonzero).
// Pass (exit 0) when drop_privileges returns 0, the real and effective uid and gid are all
// 1000 afterwards, no supplementary group is left, and seteuid(0) is refused afterwards (no
// root left in any id).
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <unistd.h>
#include <grp.h>

#include "qnx/qnx.hpp"

int main(int argc, char** argv) {
  po::qnx::Log log;
  log.init("po_drop");
  const bool saved = argc == 2 && std::strcmp(argv[1], "--saved") == 0;
  const bool unpriv = argc == 2 && std::strcmp(argv[1], "--unpriv") == 0;
  if (unpriv) {
    if (getuid() != 1000 || geteuid() != 1000) {
      std::printf("po_drop --unpriv: run as uid 1000 (uid=%d euid=%d)\n", getuid(), geteuid());
      return 2;
    }
  } else if (saved) {
    if (getuid() != 1000 || geteuid() != 0) {
      std::printf("po_drop --saved: run by uid 1000 from a setuid-root copy (uid=%d euid=%d)\n", getuid(), geteuid());
      return 2;
    }
    if (seteuid(1000) != 0) {
      std::printf("seteuid(1000) failed errno=%d (%s)\n", errno, std::strerror(errno));
      return 2;
    }
  } else {
    if (getuid() != 0) {
      std::printf("po_drop: run as root\n");
      return 2;
    }
    if (setreuid(1000, 0) != 0) {
      std::printf("setreuid(1000, 0) failed errno=%d (%s)\n", errno, std::strerror(errno));
      return 2;
    }
  }
  std::printf("before: uid=%d euid=%d gid=%d egid=%d groups=%d\n", getuid(), geteuid(), getgid(), getegid(),
              getgroups(0, nullptr));
  const int rc = po::qnx::drop_privileges(1000, nullptr, "/dev/po_drop_probe", log);
  std::printf("drop_privileges rc=%d\n", rc);
  const int groups = getgroups(0, nullptr);
  std::printf("after: uid=%d euid=%d gid=%d egid=%d groups=%d\n", getuid(), geteuid(), getgid(), getegid(), groups);
  if (unpriv) {
    const bool pass = rc != 0 || (groups == 0 && getuid() == 1000 && geteuid() == 1000);
    std::printf("po_drop --unpriv: %s\n", rc != 0 ? "refused" : groups == 0 ? "groups cleared" : "groups kept");
    std::printf("po_drop verdict %s\n", pass ? "PASS" : "FAIL");
    return pass ? 0 : 1;
  }
  const int back = seteuid(0) == 0 ? 0 : errno;
  std::printf("seteuid(0) afterwards: %s\n", back == 0 ? "allowed (root left in a saved id)" : std::strerror(back));
  const bool pass = rc == 0 && getuid() == 1000 && geteuid() == 1000 && getgid() == 1000 && getegid() == 1000 &&
                    groups == 0 && back != 0;
  std::printf("po_drop verdict %s\n", pass ? "PASS" : "FAIL");
  return pass ? 0 : 1;
}
