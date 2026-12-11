// po_busy: one thread spinning at SCHED_FIFO <priority> for <seconds>, then exit.
//
//   po_busy <priority> <seconds>
//
// Run as an ordinary user, it can take any priority up to the unprivileged maximum (63).
// tests/target/prio_busy.sh runs one per CPU to show what the warning path does when every
// CPU is busy at that priority. It checks the clock every pass, so it always ends.
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <pthread.h>
#include <sched.h>

int main(int argc, char** argv) {
  if (argc != 3) {
    std::fprintf(stderr, "usage: po_busy <priority> <seconds>\n");
    return 2;
  }
  sched_param p{};
  p.sched_priority = std::atoi(argv[1]);
  const int e = pthread_setschedparam(pthread_self(), SCHED_FIFO, &p);
  std::printf("po_busy priority=%d set rc=%d (%s)\n", p.sched_priority, e, e ? std::strerror(e) : "ok");
  std::fflush(stdout);
  if (e != 0) return 1;
  timespec t0{}, t{};
  clock_gettime(CLOCK_MONOTONIC, &t0);
  const long long end = t0.tv_sec * 1000000000LL + t0.tv_nsec + std::atoll(argv[2]) * 1000000000LL;
  do {
    clock_gettime(CLOCK_MONOTONIC, &t);
  } while (t.tv_sec * 1000000000LL + t.tv_nsec < end);
  return 0;
}
