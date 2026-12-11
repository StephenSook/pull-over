// po_side: who may change the pull-over side through /dev/pullover (Codex review 3.2).
//
//   po_side left|right [--wait <seconds>]
//
// --wait: open, print the pid, wait, then send (so a test can rename this pid in /po_dir).
// Opens /dev/pullover for writing if it may (else for reading) and sends DCMD_PO_SIDE.
// Prints how it opened and the result. tests/target/side.sh runs it as an ordinary user
// (uid 1000), which must be refused: only the bridge (its pid is in /po_dir) and root may.
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <devctl.h>
#include <fcntl.h>
#include <unistd.h>

#include "common/proto.h"

int main(int argc, char** argv) {
  const bool wait = argc == 4 && std::strcmp(argv[2], "--wait") == 0;
  if ((argc != 2 && !wait) || (std::strcmp(argv[1], "left") != 0 && std::strcmp(argv[1], "right") != 0)) {
    std::fprintf(stderr, "usage: po_side left|right [--wait <seconds>]\n");
    return 2;
  }
  int fd = open("/dev/pullover", O_RDWR);
  const char* how = "write";
  if (fd == -1) {
    std::printf("open for writing: errno=%d (%s)\n", errno, std::strerror(errno));
    fd = open("/dev/pullover", O_RDONLY);
    how = "read";
  }
  if (fd == -1) {
    std::printf("open failed errno=%d (%s)\n", errno, std::strerror(errno));
    return 2;
  }
  if (wait) {
    std::printf("po_side pid=%d waiting %s s\n", getpid(), argv[3]);
    std::fflush(stdout);
    sleep(static_cast<unsigned>(std::atoi(argv[3])));
  }
  po::proto::SideRequest r{};
  r.side = std::strcmp(argv[1], "left") == 0 ? 1 : 0;
  const int e = devctl(fd, DCMD_PO_SIDE, &r, sizeof r, nullptr);
  r.reason[sizeof r.reason - 1] = '\0';
  std::printf("po_side uid=%d opened for %s: DCMD_PO_SIDE rc=%d (%s) accepted=%u reason=%s\n", getuid(), how, e,
              std::strerror(e), e == EOK ? r.accepted : 0, e == EOK ? r.reason : "-");
  close(fd);
  return e == EOK && r.accepted ? 0 : 1;
}
