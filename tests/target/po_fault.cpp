// po_fault.so: makes one kernel or library call fail, for tests/target/fault.sh. A process
// started with LD_PRELOAD=<this file> and PO_FAULT=<name> sees:
//   thread   its first pthread_create fails with EAGAIN (mic: the network thread)
//   mutex    every pthread_mutexattr_setprotocol fails with ENOTSUP, so no po::qnx::PiMutex can
//            be made (mic: the network queue's mutex)
//   timeout  every TimerTimeout fails with EAGAIN
// The first call it fails is written to stderr ("po_fault: <name> failed"), so a test can tell
// that its fault happened. With "mutex", so is the first lock of a mutex of the program itself
// (not of a library) that was never made ("po_fault: lock of a mutex that was never made"): all
// its bytes are still zero.
// Built by Makefile.qnx, pushed for tests only, never in the boot image.
#include <cerrno>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>
#include <pthread.h>
#include <sys/link.h>
#include <sys/neutrino.h>
#include <unistd.h>

namespace {

const char* g_want = nullptr;  // PO_FAULT

bool fault(const char* name) noexcept { return g_want && std::strcmp(g_want, name) == 0; }


void once(bool& done, const char* line) noexcept {
  if (!done) (void)!write(STDERR_FILENO, line, std::strlen(line));
  done = true;
}

template <typename F>
F real(const char* name) noexcept {
  return reinterpret_cast<F>(dlsym(RTLD_NEXT, name));
}

int (*g_lock)(pthread_mutex_t*) = nullptr;  // the real pthread_mutex_lock
std::uintptr_t g_from = 0, g_to = 0;        // the program's own writable data

int first_object(const dl_phdr_info* info, std::size_t, void*) noexcept {  // the program itself
  for (int i = 0; i < info->dlpi_phnum; ++i) {
    const auto& h = info->dlpi_phdr[i];
    if (h.p_type != PT_LOAD || (h.p_flags & PF_W) == 0) continue;
    g_from = info->dlpi_addr + h.p_vaddr;
    g_to = g_from + h.p_memsz;
  }
  return 1;  // no further object
}

// All looked up once, before the program's own start: these calls take a mutex themselves, so
// making them inside pthread_mutex_lock() would call it again.
__attribute__((constructor)) void look_up() noexcept {
  dl_iterate_phdr(first_object, nullptr);
  g_want = std::getenv("PO_FAULT");
  g_lock = real<int (*)(pthread_mutex_t*)>("pthread_mutex_lock");
}

}  // namespace

extern "C" {

int pthread_create(pthread_t* t, const pthread_attr_t* a, void* (*fn)(void*), void* arg) {
  static bool failed = false;
  if (fault("thread") && !failed) {
    once(failed, "po_fault: thread failed\n");
    return EAGAIN;
  }
  return real<decltype(&pthread_create)>("pthread_create")(t, a, fn, arg);
}

int pthread_mutexattr_setprotocol(pthread_mutexattr_t* a, int protocol) {
  static bool told = false;
  if (fault("mutex")) {
    once(told, "po_fault: mutex failed\n");
    return ENOTSUP;
  }
  return real<decltype(&pthread_mutexattr_setprotocol)>("pthread_mutexattr_setprotocol")(a, protocol);
}

int pthread_mutex_lock(pthread_mutex_t* m) {
  static const pthread_mutex_t never_made{};
  static bool told = false;
  if (g_lock == nullptr) return pthread_mutex_trylock(m);  // in look_up(): one thread, so it is free
  const auto at = reinterpret_cast<std::uintptr_t>(m);
  if (!told && fault("mutex") && at >= g_from && at < g_to && std::memcmp(m, &never_made, sizeof *m) == 0) {
    once(told, "po_fault: lock of a mutex that was never made\n");
  }
  return g_lock(m);
}

int TimerTimeout(clockid_t id, std::uint32_t flags, const struct sigevent* notify, const std::uint64_t* ntime,
                 std::uint64_t* otime) {
  static bool told = false;
  if (fault("timeout")) {
    once(told, "po_fault: timeout failed\n");
    errno = EAGAIN;
    return -1;
  }
  return real<decltype(&TimerTimeout)>("TimerTimeout")(id, flags, notify, ntime, otime);
}

}  // extern "C"
