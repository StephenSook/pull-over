#include "qnx/qnx.hpp"

#include <cerrno>
#include <csignal>
#include <ctime>
#include <fcntl.h>
#include <sys/neutrino.h>
#include <sys/siginfo.h>
#include <unistd.h>

namespace po::qnx {

namespace {

// After the deadline the signal repeats at this interval until the Deadline is destroyed.
// A signal that lands while the caller is not yet blocked is followed by another, so the
// deadline cannot be lost (deadline-red.log shows a one-shot signal lost this way).
constexpr std::int64_t kRepeatNs = 5'000'000;

void on_deadline(int) {}

} // namespace

Deadline::Deadline(std::int64_t ns) noexcept : end_(now_ns() + ns) {
  static const bool installed = [] {
    struct sigaction sa {};
    sa.sa_handler = on_deadline;
    sigemptyset(&sa.sa_mask);
    sa.sa_flags = 0;  // no SA_RESTART: the blocked call must return
    return sigaction(SIGALRM, &sa, nullptr) == 0;
  }();
  if (!installed) return;
  sigevent ev{};
  SIGEV_SIGNAL_THREAD_INIT(&ev, SIGALRM, 0, SI_MINAVAIL);
  if (timer_create(CLOCK_MONOTONIC, &ev, &id_) == -1) return;
  itimerspec its{};
  its.it_value.tv_sec = static_cast<time_t>(ns / 1'000'000'000);
  its.it_value.tv_nsec = static_cast<long>(ns % 1'000'000'000);
  if (ns <= 0) its.it_value.tv_nsec = 1;  // zero would disarm the timer
  its.it_interval.tv_sec = 0;
  its.it_interval.tv_nsec = kRepeatNs;
  armed_ = timer_settime(id_, 0, &its, nullptr) == 0;
  if (!armed_) timer_delete(id_);
}

Deadline::~Deadline() {
  if (armed_) timer_delete(id_);
}

bool Deadline::expired() const noexcept { return now_ns() >= end_; }

namespace {

// After the call: an EINTR once the deadline has passed is the deadline; re-checked here
// rather than assumed.
int finish(const Deadline& d, int r, int e) noexcept {
  errno = (r == -1 && e == EINTR && d.expired()) ? ETIMEDOUT : e;
  return r;
}

} // namespace

int open_bounded(const char* path, int flags, std::int64_t ns) noexcept {
  Deadline d(ns);
  if (!d.armed()) {
    errno = EAGAIN;
    return -1;
  }
  const int fd = open(path, flags);
  return finish(d, fd, errno);
}

int open_name_bounded(const char* name, std::int64_t ns) noexcept {
  Deadline d(ns);
  if (!d.armed()) {
    errno = EAGAIN;
    return -1;
  }
  const int coid = name_open(name, 0);
  return finish(d, coid, errno);
}

int close_bounded(int fd, std::int64_t ns) noexcept {
  // No _IO_CLOSE message, so nothing to wait for: ConnectDetach never blocks. The server
  // gets _PULSE_CODE_DISCONNECT when this was our last connection to it, and its resource
  // manager layer closes the open control block then.
  (void)ns;
  return ConnectDetach(fd) == -1 ? -1 : 0;
}

} // namespace po::qnx
