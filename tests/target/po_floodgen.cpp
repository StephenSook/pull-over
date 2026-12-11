// po_floodgen: the fixed CPU load for the PREREG runs (docs/PREREG.md, "floodgen runs at its
// fixed load in every condition"; priority in src/common/priorities.h, kFloodgen).
//
//   po_floodgen <threads> <busy ms> <idle ms> <seconds>
//
// Each thread runs SCHED_FIFO at po::prio::pick(kFloodgen) (30, or 10 under PULLOVER_FLAT=1,
// like every process in the FLAT condition) and repeats: spin for <busy ms>, sleep for
// <idle ms>, until <seconds> have passed. It checks the clock every pass, so it always ends.
// Prints only its settings and how many cycles it ran, never a time measurement.
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <pthread.h>
#include <sched.h>
#include <unistd.h>
#include <vector>

#include "common/priorities.h"

namespace {

long long now_ns() {
  timespec t{};
  clock_gettime(CLOCK_MONOTONIC, &t);
  return t.tv_sec * 1000000000LL + t.tv_nsec;
}

struct Job {
  long long busy_ns, idle_ns, end_ns;
  unsigned long long cycles = 0;
};

void* run(void* arg) {
  auto* j = static_cast<Job*>(arg);
  while (now_ns() < j->end_ns) {
    const long long stop = now_ns() + j->busy_ns;
    while (now_ns() < stop) {
    }
    timespec idle{0, static_cast<long>(j->idle_ns)};
    nanosleep(&idle, nullptr);
    ++j->cycles;
  }
  return nullptr;
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 5) {
    std::fprintf(stderr, "usage: po_floodgen <threads> <busy ms> <idle ms> <seconds>\n");
    return 2;
  }
  const int threads = std::atoi(argv[1]);
  const int prio = po::prio::pick(po::prio::kFloodgen);
  const long long end = now_ns() + std::atoll(argv[4]) * 1000000000LL;
  std::vector<Job> jobs(static_cast<std::size_t>(threads),
                        Job{std::atoll(argv[2]) * 1000000LL, std::atoll(argv[3]) * 1000000LL, end});
  std::vector<pthread_t> ids(jobs.size());
  for (std::size_t i = 0; i < jobs.size(); ++i) {
    pthread_attr_t a;
    pthread_attr_init(&a);
    pthread_attr_setinheritsched(&a, PTHREAD_EXPLICIT_SCHED);
    pthread_attr_setschedpolicy(&a, SCHED_FIFO);
    sched_param p{};
    p.sched_priority = prio;
    pthread_attr_setschedparam(&a, &p);
    if (pthread_create(&ids[i], &a, run, &jobs[i]) != 0) {
      std::fprintf(stderr, "po_floodgen: thread %zu not started\n", i);
      return 1;
    }
  }
  std::printf("po_floodgen threads=%d priority=%d busy_ms=%s idle_ms=%s seconds=%s\n", threads, prio, argv[2], argv[3],
              argv[4]);
  std::fflush(stdout);
  unsigned long long cycles = 0;
  for (std::size_t i = 0; i < jobs.size(); ++i) {
    pthread_join(ids[i], nullptr);
    cycles += jobs[i].cycles;
  }
  std::printf("po_floodgen done cycles=%llu\n", cycles);
  return 0;
}
