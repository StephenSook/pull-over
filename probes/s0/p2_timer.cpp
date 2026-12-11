// S0 probe 2: a periodic 64 ms timer that delivers a pulse, counted over 10 s.
// Reports our software's pulse count and the expected count only (no latency or
// jitter figures).
#include "s0.h"

#include <cstdint>
#include <ctime>
#include <sys/neutrino.h>

namespace {
constexpr int kPeriodMs = 64;
constexpr int kRunMs = 10'000;
constexpr int kPulseTick = _PULSE_CODE_MINAVAIL + 3;
constexpr int kPulsePrio = 40;

std::int64_t mono_ms() {
    timespec ts{};
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return static_cast<std::int64_t>(ts.tv_sec) * 1000 + ts.tv_nsec / 1'000'000;
}
}  // namespace

int main() {
    const int chid = ChannelCreate(_NTO_CHF_PRIVATE);
    s0::check(chid != -1, "p2.channel", "errno=%s", chid == -1 ? s0::en(errno) : "0");
    const int coid = ConnectAttach(0, 0, chid, _NTO_SIDE_CHANNEL, 0);
    s0::check(coid != -1, "p2.connect", "errno=%s", coid == -1 ? s0::en(errno) : "0");
    if (chid == -1 || coid == -1) return s0::exit_code();

    sigevent ev{};
    SIGEV_PULSE_INIT(&ev, coid, kPulsePrio, kPulseTick, 0);
    timer_t tid{};
    int rc = timer_create(CLOCK_MONOTONIC, &ev, &tid);
    s0::check(rc == 0, "p2.timer_create", "uid=%d SIGEV_PULSE rc=%d errno=%s", (int)getuid(), rc,
              rc ? s0::en(errno) : "0");
    if (rc != 0) return s0::exit_code();

    itimerspec its{};
    its.it_value.tv_nsec = kPeriodMs * 1'000'000L;
    its.it_interval.tv_nsec = kPeriodMs * 1'000'000L;
    rc = timer_settime(tid, 0, &its, nullptr);
    s0::check(rc == 0, "p2.timer_settime", "period_ms=%d rc=%d errno=%s", kPeriodMs, rc, rc ? s0::en(errno) : "0");
    if (rc != 0) return s0::exit_code();

    int count = 0, other = 0, errors = 0;
    const std::int64_t start = mono_ms();
    while (mono_ms() - start < kRunMs) {
        _pulse p{};
        if (MsgReceivePulse(chid, &p, sizeof p, nullptr) == -1) {
            ++errors;
            break;
        }
        if (p.code == kPulseTick) {
            ++count;
        } else {
            ++other;
        }
    }
    timer_delete(tid);
    const int expected = kRunMs / kPeriodMs;  // 156 whole periods in 10 s
    s0::info("TIMER uid=%d period_ms=%d window_ms=%d pulses_counted=%d expected=%d other_pulses=%d errors=%d",
             (int)getuid(), kPeriodMs, kRunMs, count, expected, other, errors);
    s0::check(errors == 0 && count > 0, "p2.pulses_arrive", "counted=%d expected=%d", count, expected);
    ConnectDetach(coid);
    ChannelDestroy(chid);
    return s0::exit_code();
}
