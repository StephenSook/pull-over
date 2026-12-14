// po_side: who may change the pull-over side through /dev/pullover (Codex review 3.2).
//
//   po_side left|right|other [--wait <seconds>] [--key <32 hex digits>]
//
// other: side 2, which is neither (nothing may accept it).
// --wait: open, print the pid, wait, then send (so a test can rename this pid in /po_dir).
// --key: send this bridge key with the request (a copied key; the key is never printed).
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
  const char* wait_s = nullptr;
  const char* key_hex = nullptr;
  bool ok = argc >= 2 && (std::strcmp(argv[1], "left") == 0 || std::strcmp(argv[1], "right") == 0 ||
                          std::strcmp(argv[1], "other") == 0);
  for (int i = 2; ok && i < argc; i += 2) {
    if (i + 1 >= argc) {
      ok = false;
    } else if (std::strcmp(argv[i], "--wait") == 0) {
      wait_s = argv[i + 1];
    } else if (std::strcmp(argv[i], "--key") == 0 && std::strlen(argv[i + 1]) == 2 * po::proto::kKeyLen) {
      key_hex = argv[i + 1];
    } else {
      ok = false;
    }
  }
  if (!ok) {
    std::fprintf(stderr, "usage: po_side left|right|other [--wait <seconds>] [--key <32 hex digits>]\n");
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
  if (wait_s) {
    std::printf("po_side pid=%d waiting %s s\n", getpid(), wait_s);
    std::fflush(stdout);
    sleep(static_cast<unsigned>(std::atoi(wait_s)));
  }
  po::proto::SideRequest r{};
  r.side = std::strcmp(argv[1], "left") == 0 ? 1 : std::strcmp(argv[1], "other") == 0 ? 2 : 0;
  for (std::size_t i = 0; key_hex && i < po::proto::kKeyLen; ++i) {
    const char two[3] = {key_hex[2 * i], key_hex[2 * i + 1], 0};
    r.key[i] = static_cast<std::uint8_t>(std::strtoul(two, nullptr, 16));
  }
  if (key_hex) std::printf("po_side sends a copied key\n");
  const int e = devctl(fd, DCMD_PO_SIDE, &r, sizeof r, nullptr);
  r.reason[sizeof r.reason - 1] = '\0';
  std::printf("po_side uid=%d opened for %s: DCMD_PO_SIDE rc=%d (%s) accepted=%u reason=%s\n", getuid(), how, e,
              std::strerror(e), e == EOK ? r.accepted : 0, e == EOK ? r.reason : "-");
  close(fd);
  return e == EOK && r.accepted ? 0 : 1;
}
