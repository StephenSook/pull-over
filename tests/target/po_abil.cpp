// po_abil: the Rust gate's ability drop, applied to a process we can watch before and after.
//
//   po_abil <seconds before the drop> <seconds after the drop>
//
// The gate (pogate) drops its abilities a few milliseconds after it starts, so its own
// "before" cannot be captured. This helper compiles the gate's own drop
// (gate/src/qnx_flags.c, included below, not copied) and applies it the same way, with
// pauses so `pidin -p <pid> abilities` can read the table on both sides of the drop.
// tests/target/gate.py checks that the gate's table equals this helper's table after the
// drop, and runs the helper both as qnxuser (the gate's own uid) and as root.
//
// Each action is tried before the drop (the control) and after it. Actions whose effect
// would change this process (setuid, setgid, a priority raise) are tried in a forked child
// before the drop, so the control does not change the helper. After the drop:
//   fork, setuid, setgid, spawn, mmap with PROT_EXEC and a priority raise above 63 must be
//   refused; fork again after asking procmgr_ability to allow it (the lock) must be refused;
//   socket() must work as nonroot (network/jailroot kept) and be refused as root.
// Every result is judged by its effect, not by a call's return code.
// Exit 0 when every after-drop result is as above and the fork control worked.
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <pthread.h>
#include <spawn.h>
#include <sys/mman.h>
#include <sys/neutrino.h>
#include <sys/procmgr.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <sched.h>
#include <unistd.h>

#include "../../gate/src/qnx_flags.c"

namespace {

constexpr int kHighPriority = 64;  // one above the unprivileged maximum (63)

// fork, then reap the child. Returns 0 or the errno of the failed fork.
int try_fork() {
  const pid_t child = fork();
  if (child == 0) _exit(0);
  if (child == -1) return errno;
  int status = 0;
  waitpid(child, &status, 0);
  return 0;
}

int target_id() { return getuid() == 0 ? 1000 : 0; }

int try_setuid() { return setuid(static_cast<uid_t>(target_id())) == 0 ? 0 : errno; }
int try_setgid() { return setgid(static_cast<gid_t>(target_id())) == 0 ? 0 : errno; }

// Raise this thread's priority above 63 and read it back. 0 only when the raise took effect.
int try_raise() {
  sched_param p{};
  p.sched_priority = kHighPriority;
  const int r = pthread_setschedparam(pthread_self(), SCHED_RR, &p);
  if (r != 0) return r;
  int policy = 0;
  sched_param now{};
  pthread_getschedparam(pthread_self(), &policy, &now);
  return now.sched_priority == kHighPriority ? 0 : EPERM;
}

// Run one action in a forked child; returns its result (0 or an errno), or -1 if fork failed.
int in_child(int (*action)()) {
  const pid_t child = fork();
  if (child == 0) _exit(action() & 0xff);
  if (child == -1) return -1;
  int status = 0;
  waitpid(child, &status, 0);
  return WIFEXITED(status) ? WEXITSTATUS(status) : -1;
}

const char* self_path = nullptr;

int try_spawn() {
  pid_t child = -1;
  char* const args[] = {const_cast<char*>(self_path), const_cast<char*>("--child"), nullptr};
  const int r = posix_spawn(&child, self_path, nullptr, nullptr, args, nullptr);
  if (r != 0) return r;
  int status = 0;
  waitpid(child, &status, 0);
  return 0;
}

int try_mmap_exec() {
  void* p = mmap(nullptr, 4096, PROT_READ | PROT_EXEC, MAP_PRIVATE | MAP_ANON, NOFD, 0);
  if (p == MAP_FAILED) return errno;
  munmap(p, 4096);
  return 0;
}

int try_socket() {
  const int fd = socket(AF_INET, SOCK_STREAM, 0);
  if (fd == -1) return errno;
  close(fd);
  return 0;
}

const char* name(int e) { return e == 0 ? "allowed" : e < 0 ? "no result" : std::strerror(e); }

void line(const char* what, const char* when, int e) {
  std::printf("%s %s: errno=%d (%s)\n", what, when, e, name(e));
}

}  // namespace

int main(int argc, char** argv) {
  if (argc == 2 && std::strcmp(argv[1], "--child") == 0) return 0;
  if (argc != 3) {
    std::fprintf(stderr, "usage: po_abil <seconds before the drop> <seconds after the drop>\n");
    return 2;
  }
  self_path = argv[0];
  const unsigned before = static_cast<unsigned>(std::atoi(argv[1]));
  const unsigned after = static_cast<unsigned>(std::atoi(argv[2]));
  const bool root = getuid() == 0;
  std::printf("po_abil pid=%d uid=%d\n", getpid(), getuid());

  const int control = try_fork();
  std::printf("fork before drop: %s\n", control == 0 ? "ok" : std::strerror(control));
  line("setuid", "before drop (child)", in_child(try_setuid));
  line("setgid", "before drop (child)", in_child(try_setgid));
  line("priority raise", "before drop (child)", in_child(try_raise));
  line("spawn", "before drop", try_spawn());
  line("mmap exec", "before drop", try_mmap_exec());
  line("socket", "before drop", try_socket());
  std::fflush(stdout);
  sleep(before);

  // The gate calls pogate_drop_abilities() and treats nonzero as failure.
  const int drop = pogate_drop_abilities();
  std::printf("drop (gate) rc=%d%s%s\n", drop, drop ? " " : "", drop ? std::strerror(drop) : "");
  std::fflush(stdout);
  sleep(after);

  const int forked = try_fork();
  std::printf("fork after drop: errno=%d (%s)\n", forked, forked ? std::strerror(forked) : "allowed");
  const int reallow =
      procmgr_ability(0, PROCMGR_ADN_NONROOT | PROCMGR_ADN_ROOT | PROCMGR_AOP_ALLOW | PROCMGR_AID_FORK,
                      PROCMGR_AID_EOL);
  std::printf("re-allow fork: procmgr_ability rc=%d (%s)\n", reallow, reallow ? std::strerror(reallow) : "EOK");
  const int again = try_fork();
  std::printf("fork after re-allow: errno=%d (%s)\n", again, again ? std::strerror(again) : "allowed");
  const int spawned = try_spawn();
  line("spawn", "after drop", spawned);
  const int mapped = try_mmap_exec();
  line("mmap exec", "after drop", mapped);
  const int sock = try_socket();
  line("socket", "after drop", sock);
  const int raised = try_raise();
  line("priority raise", "after drop", raised);
  const int gid = try_setgid();  // last: if the drop failed, these would change this process
  line("setgid", "after drop", gid);
  const int uid = try_setuid();
  line("setuid", "after drop", uid);
  std::fflush(stdout);
  sleep(after);
  const bool pass = control == 0 && drop == 0 && forked == EPERM && again == EPERM && spawned != 0 &&
                    mapped != 0 && raised != 0 && gid != 0 && uid != 0 && (root ? sock != 0 : sock == 0);
  std::printf("po_abil verdict %s\n", pass ? "PASS" : "FAIL");
  return pass ? 0 : 1;
}
