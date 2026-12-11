#include "qnx/qnx.hpp"

#include <cerrno>
#include <csignal>
#include <ctime>
#include <fcntl.h>
#include <sys/siginfo.h>
#include <unistd.h>

namespace po::qnx {

namespace {

void on_deadline(int) {}

// A one-shot timer that sends SIGALRM to the calling thread after `ns`. A thread blocked
// sending to a server that does not receive (a stopped process) returns EINTR. The
// handler does nothing and stays installed, so a signal that arrives after the call
// returned is harmless.
class Deadline {
 public:
  explicit Deadline(std::int64_t ns) noexcept {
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
    armed_ = timer_settime(id_, 0, &its, nullptr) == 0;
    if (!armed_) timer_delete(id_);
  }
  ~Deadline() {
    if (armed_) timer_delete(id_);
  }
  bool armed() const noexcept { return armed_; }

 private:
  timer_t id_{};
  bool armed_ = false;
};

int finish(int r, int e) noexcept {
  errno = (r == -1 && e == EINTR) ? ETIMEDOUT : e;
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
  return finish(fd, errno);
}

int open_name_bounded(const char* name, std::int64_t ns) noexcept {
  Deadline d(ns);
  if (!d.armed()) {
    errno = EAGAIN;
    return -1;
  }
  const int coid = name_open(name, 0);
  return finish(coid, errno);
}

int close_bounded(int fd, std::int64_t ns) noexcept {
  Deadline d(ns);
  const int r = close(fd);
  return finish(r, errno);
}

} // namespace po::qnx
