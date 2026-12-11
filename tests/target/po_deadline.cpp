// Planted test for the bounded calls in src/qnx/deadline.cpp (tests/target/deadline.sh).
// The script stops pullover with SIGSTOP, so any message to /dev/pullover blocks.
//
//   po_deadline late    A deadline that expires while we are still busy, before the call
//                       blocks, must still end the blocked open(). (The first signal comes
//                       and goes before the call starts.)
//   po_deadline short   open_bounded with a 1 ms bound, 20 times: each must give ETIMEDOUT.
//   po_deadline drop    A connection opened while pullover ran must be dropped without
//                       blocking after pullover is stopped. It opens first, writes
//                       /tmp/po/log/dl_opened, then waits for /tmp/po/log/dl_go.
//
// Exit 0 when the case passed. A call that never returns is caught by the script's
// watchdog (the red case). No timing figures are printed (QNX licence 4.6(i)).
#include "qnx/qnx.hpp"

#include <cerrno>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <string_view>
#include <unistd.h>

namespace {

constexpr char kPath[] = "/dev/pullover";

int late() {
  po::qnx::Deadline d(5'000'000);
  if (!d.armed()) {
    std::printf("late: deadline could not be armed\n");
    return 1;
  }
  const std::int64_t t0 = po::qnx::now_ns();
  while (po::qnx::now_ns() - t0 < 50'000'000) {
  }  // busy past the deadline: its first signal arrives before the call
  const int fd = open(kPath, O_RDONLY);
  const int e = errno;
  std::printf("late: open returned fd=%d errno=%d (%s) expired=%d\n", fd, fd == -1 ? e : 0,
              fd == -1 ? std::strerror(e) : "-", d.expired());
  return fd == -1 ? 0 : 1;
}

int short_bound() {
  int ok = 0;
  for (int i = 0; i < 20; ++i) {
    const int fd = po::qnx::open_bounded(kPath, O_RDONLY, 1'000'000);
    if (fd == -1 && errno == ETIMEDOUT) ++ok;
    if (fd != -1) close(fd);
  }
  std::printf("short: %d of 20 bounded opens gave ETIMEDOUT\n", ok);
  return ok == 20 ? 0 : 1;
}

int drop() {
  const int fd = open(kPath, O_RDONLY);
  if (fd == -1) {
    std::printf("drop: open while running failed errno=%d\n", errno);
    return 1;
  }
  FILE* f = std::fopen("/tmp/po/log/dl_opened", "w");
  if (f) std::fclose(f);
  for (int i = 0; i < 200 && access("/tmp/po/log/dl_go", F_OK) != 0; ++i) usleep(50'000);
  const int r = po::qnx::close_bounded(fd, 50'000'000);
  std::printf("drop: close_bounded returned %d errno=%d\n", r, r == -1 ? errno : 0);
  return 0;
}

} // namespace

int main(int argc, char** argv) {
  const std::string_view c = argc > 1 ? argv[1] : "";
  if (c == "late") return late();
  if (c == "short") return short_bound();
  if (c == "drop") return drop();
  std::fprintf(stderr, "usage: po_deadline late|short|drop\n");
  return 2;
}
