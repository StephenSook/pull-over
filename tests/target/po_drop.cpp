// po_drop: drop_privileges() must end with the target uid as the effective uid too, and must
// fail when the ability change fails (Codex review 5.2).
//
//   po_drop        (run as root)
//
// Starts as root, sets the real uid to 1000 and keeps the effective uid at 0 (setreuid),
// then calls drop_privileges(1000). The old function skipped setuid() because the real uid
// already matched, so the process kept effective uid 0, and its success check (attaching a
// path now fails) passed anyway, because the PATHSPACE ability was denied to root too.
// Pass (exit 0) when drop_privileges returns 0 and the real and effective uid and gid are
// all 1000 afterwards.
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <unistd.h>

#include "qnx/qnx.hpp"

int main() {
  po::qnx::Log log;
  log.init("po_drop");
  if (getuid() != 0) {
    std::printf("po_drop: run as root\n");
    return 2;
  }
  if (setreuid(1000, 0) != 0) {
    std::printf("setreuid(1000, 0) failed errno=%d (%s)\n", errno, std::strerror(errno));
    return 2;
  }
  std::printf("before: uid=%d euid=%d gid=%d egid=%d\n", getuid(), geteuid(), getgid(), getegid());
  const int rc = po::qnx::drop_privileges(1000, nullptr, "/dev/po_drop_probe", log);
  std::printf("drop_privileges rc=%d\n", rc);
  std::printf("after: uid=%d euid=%d gid=%d egid=%d\n", getuid(), geteuid(), getgid(), getegid());
  const bool pass = rc == 0 && getuid() == 1000 && geteuid() == 1000 && getgid() == 1000 && getegid() == 1000;
  std::printf("po_drop verdict %s\n", pass ? "PASS" : "FAIL");
  return pass ? 0 : 1;
}
