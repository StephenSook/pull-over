// S0 probe 4: which SCHED_FIFO priorities this user may set, and a
// priority-inheritance mutex (init, plus the holder's boost while a higher
// thread waits).
#include "s0.h"

#include <array>
#include <atomic>
#include <ctime>

namespace {

pthread_mutex_t g_mx;
std::atomic<int> g_stage{0};
int g_low_seen_cur = -1;

void sleep_ms(long ms) {
    timespec ts{ms / 1000, (ms % 1000) * 1'000'000L};
    nanosleep(&ts, nullptr);
}

void* low_thread(void*) {
    pthread_mutex_lock(&g_mx);
    g_stage = 1;                                  // holding
    while (g_stage.load() < 2) sleep_ms(5);       // wait until high has started
    sleep_ms(300);                                // give high time to block on the mutex
    g_low_seen_cur = s0::prio_now().curprio;      // boosted priority, if inheritance works
    pthread_mutex_unlock(&g_mx);
    return nullptr;
}

void* high_thread(void*) {
    g_stage = 2;
    pthread_mutex_lock(&g_mx);
    pthread_mutex_unlock(&g_mx);
    return nullptr;
}

pthread_t spawn(void* (*fn)(void*), int prio) {
    pthread_attr_t at;
    pthread_attr_init(&at);
    pthread_attr_setinheritsched(&at, PTHREAD_EXPLICIT_SCHED);
    pthread_attr_setschedpolicy(&at, SCHED_FIFO);
    sched_param sp{};
    sp.sched_priority = prio;
    pthread_attr_setschedparam(&at, &sp);
    pthread_t t{};
    const int e = pthread_create(&t, &at, fn, nullptr);
    if (e != 0) s0::info("pthread_create prio=%d rc=%s", prio, s0::en(e));
    return t;
}

}  // namespace

int main() {
    const int uid = (int)getuid();
    s0::info("PRIO uid=%d sched_get_priority_min(FIFO)=%d sched_get_priority_max(FIFO)=%d", uid,
             sched_get_priority_min(SCHED_FIFO), sched_get_priority_max(SCHED_FIFO));
    const auto orig = s0::prio_now();
    s0::info("PRIO uid=%d start policy=%d prio=%d", uid, orig.policy, orig.prio);

    constexpr std::array prios{59, 60, 61, 63, 64, 100, 254};
    for (const int p : prios) {
        const int e = s0::set_prio(SCHED_FIFO, p);
        const auto now = s0::prio_now();
        s0::info("SETPRIO uid=%d SCHED_FIFO %d rc=%s readback policy=%d prio=%d", uid, p, s0::en(e), now.policy,
                 now.prio);
        s0::set_prio(orig.policy, orig.prio);
    }
    for (const int p : {59, 60, 61, 63}) {
        const int e = s0::set_prio(SCHED_FIFO, p);
        s0::check(e == 0, "p4.fifo_design_range", "uid=%d prio=%d rc=%s", uid, p, s0::en(e));
        s0::set_prio(orig.policy, orig.prio);
    }

    pthread_mutexattr_t ma;
    pthread_mutexattr_init(&ma);
    int e = pthread_mutexattr_setprotocol(&ma, PTHREAD_PRIO_INHERIT);
    s0::check(e == 0, "p4.pi_attr", "pthread_mutexattr_setprotocol(PTHREAD_PRIO_INHERIT) rc=%s", s0::en(e));
    e = pthread_mutex_init(&g_mx, &ma);
    s0::check(e == 0, "p4.pi_init", "pthread_mutex_init rc=%s", s0::en(e));
    int proto = -1;
    pthread_mutexattr_getprotocol(&ma, &proto);
    s0::info("PI attr protocol readback=%d (PTHREAD_PRIO_INHERIT=%d)", proto, PTHREAD_PRIO_INHERIT);

    constexpr int kLow = 10, kHigh = 50;
    pthread_t lo = spawn(low_thread, kLow);
    while (g_stage.load() < 1) sleep_ms(5);
    pthread_t hi = spawn(high_thread, kHigh);
    pthread_join(lo, nullptr);
    pthread_join(hi, nullptr);
    s0::info("PI holder base=%d waiter=%d holder sched_curpriority while waiter blocked=%d", kLow, kHigh,
             g_low_seen_cur);
    s0::check(g_low_seen_cur == kHigh, "p4.pi_boost", "want=%d got=%d", kHigh, g_low_seen_cur);
    pthread_mutex_destroy(&g_mx);
    return s0::exit_code();
}
