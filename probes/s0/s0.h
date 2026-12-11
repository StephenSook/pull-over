// Shared helpers for the S0 QNX API probes. Spike code, not product code.
#pragma once

#include <cerrno>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <pthread.h>
#include <sched.h>
#include <unistd.h>

namespace s0 {

inline int g_fail = 0;

// One line per fact: "INFO <text>".
inline void info(const char* fmt, ...) __attribute__((format(printf, 1, 2)));
inline void info(const char* fmt, ...) {
    std::va_list ap;
    va_start(ap, fmt);
    std::fputs("INFO ", stdout);
    std::vprintf(fmt, ap);
    std::fputc('\n', stdout);
    va_end(ap);
    std::fflush(stdout);
}

// One line per check: "CHECK <name> OK|FAIL <detail>". Failures are counted.
inline void check(bool ok, const char* name, const char* fmt, ...) __attribute__((format(printf, 3, 4)));
inline void check(bool ok, const char* name, const char* fmt, ...) {
    std::va_list ap;
    va_start(ap, fmt);
    std::printf("CHECK %s %s ", name, ok ? "OK" : "FAIL");
    std::vprintf(fmt, ap);
    std::fputc('\n', stdout);
    va_end(ap);
    std::fflush(stdout);
    if (!ok) ++g_fail;
}

inline int exit_code() { return g_fail > 100 ? 100 : g_fail; }

// errno as "NUM(NAME)" for the log.
inline const char* en(int e) {
    static thread_local char buf[64];
    std::snprintf(buf, sizeof buf, "%d(%s)", e, std::strerror(e));
    return buf;
}

// Set the calling thread's policy and priority. Returns 0 or an errno value.
inline int set_prio(int policy, int prio) {
    sched_param sp{};
    sp.sched_priority = prio;
    return pthread_setschedparam(pthread_self(), policy, &sp);
}

struct PrioNow {
    int policy;
    int prio;     // sched_priority
    int curprio;  // sched_curpriority (QNX field: priority right now, boosts included)
};

inline PrioNow prio_now() {
    sched_param sp{};
    int pol = -1;
    pthread_getschedparam(pthread_self(), &pol, &sp);
    return PrioNow{pol, sp.sched_priority, sp.sched_curpriority};
}

}  // namespace s0
