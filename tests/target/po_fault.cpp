// po_fault.so: makes one kernel or library call fail, for tests/target/fault.sh. A process
// started with LD_PRELOAD=<this file> and PO_FAULT=<name> sees:
//   thread   its first pthread_create fails with EAGAIN (mic: the network thread)
//   mutex    every pthread_mutexattr_setprotocol fails with ENOTSUP, so no po::qnx::PiMutex can
//            be made (mic: the network queue's mutex)
//   timeout  every TimerTimeout fails with EAGAIN
// Built by Makefile.qnx, pushed for tests only, never in the boot image.
#include <cerrno>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>
#include <pthread.h>
#include <sys/neutrino.h>

namespace {

bool fault(const char* name) noexcept {
  const char* want = std::getenv("PO_FAULT");
  return want && std::strcmp(want, name) == 0;
}


template <typename F>
F real(const char* name) noexcept {
  return reinterpret_cast<F>(dlsym(RTLD_NEXT, name));
}

}  // namespace

extern "C" {

int pthread_create(pthread_t* t, const pthread_attr_t* a, void* (*fn)(void*), void* arg) {
  static bool failed = false;
  if (fault("thread") && !failed) {
    failed = true;
    return EAGAIN;
  }
  return real<decltype(&pthread_create)>("pthread_create")(t, a, fn, arg);
}

int pthread_mutexattr_setprotocol(pthread_mutexattr_t* a, int protocol) {
  if (fault("mutex")) return ENOTSUP;
  return real<decltype(&pthread_mutexattr_setprotocol)>("pthread_mutexattr_setprotocol")(a, protocol);
}

int TimerTimeout(clockid_t id, std::uint32_t flags, const struct sigevent* notify, const std::uint64_t* ntime,
                 std::uint64_t* otime) {
  if (fault("timeout")) {
    errno = EAGAIN;
    return -1;
  }
  return real<decltype(&TimerTimeout)>("TimerTimeout")(id, flags, notify, ntime, otime);
}

}  // extern "C"
