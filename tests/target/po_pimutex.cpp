// po_pimutex: what po::qnx::PiMutex (PTHREAD_PRIO_INHERIT) does, shown by effect.
//
//   po_pimutex     (run as root, so a thread may run at 50)
//
// A holder thread at priority 10 takes the mutex and keeps it; a waiter thread at 50 then
// blocks on it. While the waiter waits, the holder reads its own running priority. With
// PiMutex it runs at the waiter's 50 (priority inheritance); with a mutex set to
// PTHREAD_PRIO_NONE (the control; QNX's default is inheritance) it stays at 10. Prints both; exit 0 when PiMutex raised the holder to 50 and the
// plain mutex did not.
#include <atomic>
#include <cstdio>
#include <pthread.h>
#include <sched.h>
#include <sys/neutrino.h>
#include <unistd.h>

#include "qnx/qnx.hpp"

namespace {

struct Lock {
  virtual void lock() = 0;
  virtual void unlock() = 0;
  virtual ~Lock() = default;
};
struct Pi final : Lock {
  po::qnx::PiMutex m;
  void lock() override { m.lock(); }
  void unlock() override { m.unlock(); }
};
struct Plain final : Lock {  // PTHREAD_PRIO_NONE: QNX's default protocol is inheritance
  pthread_mutex_t m{};
  Plain() {
    pthread_mutexattr_t a;
    pthread_mutexattr_init(&a);
    pthread_mutexattr_setprotocol(&a, PTHREAD_PRIO_NONE);
    pthread_mutex_init(&m, &a);
    pthread_mutexattr_destroy(&a);
  }
  void lock() override { pthread_mutex_lock(&m); }
  void unlock() override { pthread_mutex_unlock(&m); }
};

struct Run {
  Lock* lock;
  std::atomic<int> stage{0};  // 1: holder has the lock; 2: waiter is about to block
  int seen = -1;           // the holder's running priority while the waiter waits
};

void set_prio(int p) {
  sched_param s{};
  s.sched_priority = p;
  pthread_setschedparam(pthread_self(), SCHED_FIFO, &s);
}

void* holder(void* arg) {
  auto* r = static_cast<Run*>(arg);
  set_prio(10);
  r->lock->lock();
  r->stage = 1;
  while (r->stage != 2) usleep(1000);
  usleep(50000);  // the waiter is blocked on the lock by now
  int policy = 0;
  sched_param now{};
  pthread_getschedparam(pthread_self(), &policy, &now);
  r->seen = now.sched_curpriority;  // the running priority; sched_priority is the base one
  r->lock->unlock();
  return nullptr;
}

void* waiter(void* arg) {
  auto* r = static_cast<Run*>(arg);
  set_prio(50);
  while (r->stage != 1) usleep(1000);
  r->stage = 2;
  r->lock->lock();
  r->lock->unlock();
  return nullptr;
}

int run(Lock* l) {
  Run r{l};
  pthread_t h, w;
  pthread_create(&h, nullptr, holder, &r);
  pthread_create(&w, nullptr, waiter, &r);
  pthread_join(w, nullptr);
  pthread_join(h, nullptr);
  return r.seen;
}

}  // namespace

int main() {
  Pi pi;
  Plain plain;
  const int with_pi = run(&pi);
  const int with_plain = run(&plain);
  std::printf("holder at 10, waiter at 50: holder ran at %d with PiMutex, at %d with a plain mutex\n", with_pi,
              with_plain);
  const bool pass = with_pi == 50 && with_plain == 10;
  std::printf("po_pimutex verdict %s\n", pass ? "PASS" : "FAIL");
  return pass ? 0 : 1;
}
