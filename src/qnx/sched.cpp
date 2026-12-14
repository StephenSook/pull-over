#include "qnx/qnx.hpp"

#include <cerrno>
#include <ctime>
#include <sched.h>
#include <sys/neutrino.h>

namespace po::qnx {

int set_fifo(int prio) noexcept {
  sched_param sp{};
  sp.sched_priority = prio;
  return pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp);
}

int current_priority() noexcept {
  sched_param sp{};
  int policy = 0;
  pthread_getschedparam(pthread_self(), &policy, &sp);
  return sp.sched_curpriority;
}

std::int64_t now_ns() noexcept {
  timespec ts{};
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return static_cast<std::int64_t>(ts.tv_sec) * 1'000'000'000 + ts.tv_nsec;
}

int bound_next_call(std::int64_t ns) noexcept {
  const std::uint64_t t = static_cast<std::uint64_t>(ns);
  return TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY, nullptr, &t, nullptr) == -1 ? errno : 0;
}

PiMutex::PiMutex() noexcept {
  pthread_mutexattr_t a;
  if (pthread_mutexattr_init(&a) != 0) return;  // nothing to destroy
  ok_ = pthread_mutexattr_setprotocol(&a, PTHREAD_PRIO_INHERIT) == 0 && pthread_mutex_init(&m_, &a) == 0;
  pthread_mutexattr_destroy(&a);
}

PiMutex::~PiMutex() {
  if (ok_) pthread_mutex_destroy(&m_);
}

int start_thread(pthread_t& t, int prio, void* (*fn)(void*), void* arg) noexcept {
  pthread_attr_t a;
  pthread_attr_init(&a);
  pthread_attr_setinheritsched(&a, PTHREAD_EXPLICIT_SCHED);
  pthread_attr_setschedpolicy(&a, SCHED_FIFO);
  sched_param sp{};
  sp.sched_priority = prio;
  pthread_attr_setschedparam(&a, &sp);
  pthread_attr_setstacksize(&a, 256 * 1024);
  const int rc = pthread_create(&t, &a, fn, arg);
  pthread_attr_destroy(&a);
  return rc;
}

} // namespace po::qnx
