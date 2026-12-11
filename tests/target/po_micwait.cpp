// po_micwait: asks /dev/mic to play a WAV, then gives the request up before mic answers it
// (Codex round 4). mic answers a WAV request on its next 64 ms tick, after its loader thread
// has read the file, so a client that gives up within 2 ms has always gone first.
//
//   po_micwait timeout <clip.wav>   the request carries a 2 ms kernel timeout
//   po_micwait close <clip.wav>     a second thread closes the descriptor 2 ms after the
//                                   request is sent
//
// Prints "po_micwait <mode> devctl rc=<errno> (<text>)". Run as root (the source needs a
// writable open). Exit 0 when the request did not succeed (it was given up), 1 when it did.
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <devctl.h>
#include <fcntl.h>
#include <pthread.h>
#include <string_view>
#include <unistd.h>

#include "common/proto.h"
#include "qnx/qnx.hpp"

namespace proto = po::proto;

namespace {

int g_fd = -1;

void* closer(void*) {
  usleep(2000);
  close(g_fd);
  return nullptr;
}

}  // namespace

int main(int argc, char** argv) {
  const std::string_view mode = argc == 3 ? argv[1] : "";
  if (mode != "timeout" && mode != "close") {
    std::fprintf(stderr, "usage: po_micwait timeout|close <clip.wav>\n");
    return 2;
  }
  proto::MicSource s{};
  s.kind = proto::kMicWav;
  std::snprintf(s.path, sizeof s.path, "%s", argv[2]);
  g_fd = open("/dev/mic", O_RDWR);
  if (g_fd == -1) {
    std::printf("po_micwait: open /dev/mic: %s\n", std::strerror(errno));
    return 2;
  }
  pthread_t t{};
  if (mode == "timeout") {
    po::qnx::bound_next_call(2'000'000);
  } else {
    pthread_create(&t, nullptr, closer, nullptr);
  }
  const int e = devctl(g_fd, DCMD_MIC_SOURCE, &s, sizeof s, nullptr);
  if (mode == "close") {
    pthread_join(t, nullptr);
  } else {
    close(g_fd);
  }
  std::printf("po_micwait %s devctl rc=%d (%s)\n", argv[1], e, std::strerror(e));
  return e == EOK ? 1 : 0;
}
