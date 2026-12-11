// po_dial: which ability a process needs to open a TCP socket in the guest.
//
//   po_dial none | gate | deny:<ability> | allow:<ability>
//
// none          no change (the control)
// gate          the Rust gate's flag word (gate/src/qnx_flags.c): deny every ability, lock
// deny:<name>   deny and lock one ability, keep the rest
// allow:<name>  allow that one to nonroot, deny and lock every other
// Then socket() and connect() to 10.0.2.2:7071, where nothing listens during the test:
// "Connection refused" means the dial was allowed and reached the Mac; EPERM from socket()
// means the ability set forbids it. Static abilities use their PROCMGR_AID_* number;
// other names are looked up with procmgr_ability_lookup (dynamic abilities such as io-sock's
// network/jailroot). Exit 0 dialled, 1 EPERM, 2 usage or a procmgr_ability error.
#include <arpa/inet.h>
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <netinet/in.h>
#include <string_view>
#include <sys/procmgr.h>
#include <sys/socket.h>
#include <unistd.h>

#include "../../gate/src/qnx_flags.c"

namespace {

struct Static {
  const char* name;
  unsigned id;
};
constexpr Static kStatic[] = {
    {"spawn", PROCMGR_AID_SPAWN},           {"fork", PROCMGR_AID_FORK},
    {"prot_exec", PROCMGR_AID_PROT_EXEC},   {"pgrp", PROCMGR_AID_PGRP},
    {"map_fixed", PROCMGR_AID_MAP_FIXED},   {"rconstraint", PROCMGR_AID_RCONSTRAINT},
    {"public_channel", PROCMGR_AID_PUBLIC_CHANNEL}, {"runstate_burst", PROCMGR_AID_RUNSTATE_BURST},
    {"prot_write_and_exec", PROCMGR_AID_PROT_WRITE_AND_EXEC}, {"untrusted_exec", PROCMGR_AID_UNTRUSTED_EXEC},
    {"sigev_thread", PROCMGR_AID_SIGEV_THREAD}, {"channel_connect", PROCMGR_AID_CHANNEL_CONNECT},
    {"connection", PROCMGR_AID_CONNECTION},
};

constexpr unsigned kDenyLock = PROCMGR_ADN_ROOT | PROCMGR_ADN_NONROOT | PROCMGR_AOP_DENY | PROCMGR_AOP_LOCK;

int dial() {
  const int fd = socket(AF_INET, SOCK_STREAM, 0);
  if (fd == -1) {
    const int e = errno;
    std::printf("  socket: errno=%d (%s)\n", e, std::strerror(e));
    return e;
  }
  sockaddr_in sa{};
  sa.sin_family = AF_INET;
  sa.sin_port = htons(7071);
  inet_pton(AF_INET, "10.0.2.2", &sa.sin_addr);
  const int r = connect(fd, reinterpret_cast<sockaddr*>(&sa), sizeof sa);
  const int e = r == -1 ? errno : 0;
  std::printf("  socket: ok; connect: %s\n", e ? std::strerror(e) : "connected");
  close(fd);
  return e;
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 2) {
    std::fprintf(stderr, "usage: po_dial none | gate | deny:<ability> | allow:<ability>\n");
    return 2;
  }
  const std::string_view what = argv[1];
  int rc = 0;
  if (what == "gate") {
    rc = procmgr_ability(0, pogate_deny_and_lock);
  } else if (what.starts_with("deny:") || what.starts_with("allow:")) {
    const bool allow = what.starts_with("allow:");
    const char* name = argv[1] + (allow ? 6 : 5);
    int id = -1;
    for (const Static& st : kStatic) {
      if (std::strcmp(name, st.name) == 0) id = static_cast<int>(st.id);
    }
    if (id < 0) id = procmgr_ability_lookup(name);
    if (id < 0) {
      std::printf("po_dial %s: unknown ability (%s)\n", argv[1], std::strerror(-id));
      return 2;
    }
    const unsigned aid = static_cast<unsigned>(id);
    rc = allow ? procmgr_ability(0, PROCMGR_ADN_NONROOT | PROCMGR_AOP_ALLOW | aid, kDenyLock | PROCMGR_AID_EOL)
               : procmgr_ability(0, kDenyLock | aid, PROCMGR_AID_EOL);
  } else if (what != "none") {
    return 2;
  }
  std::printf("po_dial %s uid=%d procmgr_ability rc=%d\n", argv[1], getuid(), rc);
  if (rc != 0) return 2;
  return dial() == EPERM ? 1 : 0;
}
