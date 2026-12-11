#include "qnx/qnx.hpp"

#include <cerrno>
#include <ctime>
#include <sys/siginfo.h>

namespace po::qnx {

int PulseTimer::arm(int coid, int code, int prio, std::int64_t period_ns) noexcept {
  sigevent ev{};
  SIGEV_PULSE_INIT(&ev, coid, prio, code, 0);
  if (timer_create(CLOCK_MONOTONIC, &ev, &id_) == -1) return errno;
  armed_ = true;
  itimerspec its{};
  its.it_value.tv_sec = period_ns / 1'000'000'000;
  its.it_value.tv_nsec = period_ns % 1'000'000'000;
  its.it_interval = its.it_value;
  return timer_settime(id_, 0, &its, nullptr) == -1 ? errno : 0;
}

PulseTimer::~PulseTimer() {
  if (armed_) timer_delete(id_);
}

} // namespace po::qnx
