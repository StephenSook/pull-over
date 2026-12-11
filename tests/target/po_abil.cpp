// po_abil: the Rust gate's ability drop, applied to a process we can watch before and after.
//
//   po_abil <seconds before the drop> <seconds after the drop>
//
// The gate (pogate) drops its abilities a few milliseconds after it starts, so its own
// "before" cannot be captured. This helper compiles the gate's own flag word
// (gate/src/qnx_flags.c, included below, not copied) and applies it the same way, with
// pauses so `pidin -p <pid> abilities` can read the table on both sides of the drop.
// tests/target/gate.py checks that the gate's table equals this helper's table after the
// drop.
//
// After the drop it tries fork, which a qnxuser process may do before it (pidin shows
// "RN--"; the positive control runs first). Then it asks procmgr_ability to allow fork again
// and tries fork once more, then waits <seconds after> again so pidin can read the table.
// The lock is judged by its effect (fork still refused), not by the call's return code.
// Exit 0 when the control works and fork is refused both times after the drop.
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sys/procmgr.h>
#include <sys/wait.h>
#include <unistd.h>

#include "../../gate/src/qnx_flags.c"

namespace {

// fork, then reap the child. Returns 0 or the errno of the failed fork.
int try_fork() {
  const pid_t child = fork();
  if (child == 0) _exit(0);
  if (child == -1) return errno;
  int status = 0;
  waitpid(child, &status, 0);
  return 0;
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 3) {
    std::fprintf(stderr, "usage: po_abil <seconds before the drop> <seconds after the drop>\n");
    return 2;
  }
  const unsigned before = static_cast<unsigned>(std::atoi(argv[1]));
  const unsigned after = static_cast<unsigned>(std::atoi(argv[2]));
  std::printf("po_abil pid=%d uid=%d\n", getpid(), getuid());
  std::fflush(stdout);

  const int control = try_fork();
  std::printf("fork before drop: %s\n", control == 0 ? "ok" : std::strerror(control));
  std::fflush(stdout);
  sleep(before);

  // The gate calls procmgr_ability(0, pogate_deny_and_lock) and treats nonzero as failure.
  const int drop = procmgr_ability(0, pogate_deny_and_lock);
  std::printf("drop (gate flag word) rc=%d%s%s\n", drop, drop ? " " : "", drop ? std::strerror(drop) : "");
  std::fflush(stdout);
  sleep(after);

  const int forked = try_fork();
  std::printf("fork after drop: errno=%d (%s)\n", forked, forked ? std::strerror(forked) : "allowed");
  const int reallow =
      procmgr_ability(0, PROCMGR_ADN_NONROOT | PROCMGR_AOP_ALLOW | PROCMGR_AID_FORK, PROCMGR_AID_EOL);
  std::printf("re-allow fork: procmgr_ability rc=%d (%s)\n", reallow, reallow ? std::strerror(reallow) : "EOK");
  const int again = try_fork();
  std::printf("fork after re-allow: errno=%d (%s)\n", again, again ? std::strerror(again) : "allowed");
  std::fflush(stdout);
  sleep(after);
  const bool pass = control == 0 && drop == 0 && forked == EPERM && again == EPERM;
  std::printf("po_abil verdict %s\n", pass ? "PASS" : "FAIL");
  return pass ? 0 : 1;
}
