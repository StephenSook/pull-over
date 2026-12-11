// S0 probe 1: channels, messages, pulses, and whether a fixed-priority channel
// keeps the receiving thread at its own priority.
//
//   p1_channel flags                  which ChannelCreate flag sets are accepted
//   p1_channel thread fixed|plain     same-process MsgSend/MsgReceive/MsgReply + pulse
//   p1_channel server fixed|plain [UID]  cross-process server (name_attach, else pid/chid
//                                     file); UID: after attach, setuid to UID (root only)
//   p1_channel client                 cross-process client (name_open, else ConnectAttach)
#include "s0.h"

#include <array>
#include <atomic>
#include <cstdint>
#include <cstdlib>
#include <string_view>
#include <sys/dispatch.h>
#include <sys/iomsg.h>
#include <sys/neutrino.h>

namespace {

constexpr int kRxPrio = 12;      // receiver's own priority
constexpr int kTxPrio = 40;      // sender's priority (inside the unprivileged range)
constexpr int kRounds = 1000;    // round trips per run
constexpr int kPulseProbe = _PULSE_CODE_MINAVAIL + 1;
constexpr int kPulseQuit = _PULSE_CODE_MINAVAIL + 2;
constexpr std::uint16_t kMsgType = _IO_MAX + 0x101;  // outside system message types
constexpr const char* kName = "potest_p1";
constexpr const char* kChanFile = "/tmp/s0/p1.chan";

struct Msg {
    std::uint16_t type;
    std::uint16_t want_pidin;
    std::int32_t n;
};

struct Reply {
    std::int32_t n;
    std::int32_t policy;
    std::int32_t prio;
    std::int32_t curprio;
    std::int32_t info_prio;  // sender priority as the kernel reports it
};

union RxBuf {
    Msg msg;
    _pulse pulse;
    std::uint16_t type;
    char raw[256];
};

unsigned chan_flags(std::string_view mode) {
    unsigned f = _NTO_CHF_DISCONNECT | _NTO_CHF_UNBLOCK;
    if (mode == "fixed") f |= _NTO_CHF_FIXED_PRIORITY;
    return f;
}

int cmd_flags() {
    struct Combo {
        const char* name;
        unsigned flags;
    };
    const std::array combos{
        Combo{"0", 0u},
        Combo{"FIXED_PRIORITY", _NTO_CHF_FIXED_PRIORITY},
        Combo{"DISCONNECT", _NTO_CHF_DISCONNECT},
        Combo{"UNBLOCK", _NTO_CHF_UNBLOCK},
        Combo{"COID_DISCONNECT", _NTO_CHF_COID_DISCONNECT},
        Combo{"PRIVATE", _NTO_CHF_PRIVATE},
        Combo{"FIXED_PRIORITY|DISCONNECT|UNBLOCK",
              _NTO_CHF_FIXED_PRIORITY | _NTO_CHF_DISCONNECT | _NTO_CHF_UNBLOCK},
        Combo{"FIXED_PRIORITY|DISCONNECT|UNBLOCK|PRIVATE",
              _NTO_CHF_FIXED_PRIORITY | _NTO_CHF_DISCONNECT | _NTO_CHF_UNBLOCK | _NTO_CHF_PRIVATE},
        Combo{"FIXED_PRIORITY|DISCONNECT|UNBLOCK|COID_DISCONNECT",
              _NTO_CHF_FIXED_PRIORITY | _NTO_CHF_DISCONNECT | _NTO_CHF_UNBLOCK | _NTO_CHF_COID_DISCONNECT},
    };
    bool design_ok = false;
    for (const auto& c : combos) {
        const int chid = ChannelCreate(c.flags);
        if (chid == -1) {
            s0::info("CHANFLAGS uid=%d flags=%s value=0x%x accepted=no errno=%s", (int)getuid(), c.name,
                     c.flags, s0::en(errno));
        } else {
            s0::info("CHANFLAGS uid=%d flags=%s value=0x%x accepted=yes", (int)getuid(), c.name, c.flags);
            if (c.flags == (_NTO_CHF_FIXED_PRIORITY | _NTO_CHF_DISCONNECT | _NTO_CHF_UNBLOCK)) design_ok = true;
            ChannelDestroy(chid);
        }
    }
    s0::check(design_ok, "p1.flags.design_set", "FIXED_PRIORITY|DISCONNECT|UNBLOCK accepted=%s",
              design_ok ? "yes" : "no");
    return s0::exit_code();
}

// Receiver body shared by the thread and server modes. Returns when a quit pulse
// arrives or (server) when the client disconnects.
struct RxResult {
    int msgs = 0;
    int bad = 0;
    int probe_pulses = 0;
    int pulse_prio = -1;
    int pulse_curprio = -1;
    int first_prio = -1;
    int first_curprio = -1;
    int first_info_prio = -1;
    bool disconnect_seen = false;
};

void rx_loop(int chid, bool stop_on_disconnect, RxResult& r) {
    RxBuf buf{};
    _msg_info info{};
    for (;;) {
        if (r.disconnect_seen && stop_on_disconnect) {
            // Drain anything still queued (a pulse can be ordered after the disconnect).
            const std::uint64_t ns = 500'000'000ULL;
            TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_RECEIVE, nullptr, &ns, nullptr);
        }
        const rcvid_t rcvid = MsgReceive(chid, &buf, sizeof buf, &info);
        if (rcvid == -1) {
            if (errno == ETIMEDOUT && r.disconnect_seen) return;
            s0::info("MsgReceive failed errno=%s", s0::en(errno));
            ++r.bad;
            return;
        }
        if (rcvid == 0) {  // pulse
            const auto now = s0::prio_now();
            if (buf.pulse.code == kPulseProbe) {
                ++r.probe_pulses;
                r.pulse_prio = now.prio;
                r.pulse_curprio = now.curprio;
                s0::info("PULSE probe value=%ld rx sched_priority=%d sched_curpriority=%d",
                         (long)buf.pulse.value.sival_long, now.prio, now.curprio);
            } else if (buf.pulse.code == kPulseQuit) {
                return;
            } else if (buf.pulse.code == _PULSE_CODE_DISCONNECT) {
                r.disconnect_seen = true;
                s0::info("PULSE disconnect scoid=%d", (int)buf.pulse.scoid);
                ConnectDetach(buf.pulse.scoid);
            } else {
                s0::info("PULSE other code=%d", (int)buf.pulse.code);
            }
            continue;
        }
        if (buf.type == _IO_CONNECT) {  // from name_open()
            MsgReply(rcvid, EOK, nullptr, 0);
            continue;
        }
        if (buf.type != kMsgType) {
            MsgError(rcvid, ENOSYS);
            continue;
        }
        const auto now = s0::prio_now();
        if (r.msgs == 0) {
            r.first_prio = now.prio;
            r.first_curprio = now.curprio;
            r.first_info_prio = info.priority;
        }
        if (buf.msg.want_pidin) {
            char cmd[128];
            std::snprintf(cmd, sizeof cmd, "pidin -p %d -F \"%%a %%b %%h %%p %%J\"", (int)getpid());
            s0::info("PIDIN in handler (rx tid=%d):", (int)pthread_self());
            std::fflush(stdout);
            std::system(cmd);
            std::fflush(stdout);
        }
        Reply rep{buf.msg.n + 1, now.policy, now.prio, now.curprio, info.priority};
        if (MsgReply(rcvid, EOK, &rep, sizeof rep) == -1) ++r.bad;
        ++r.msgs;
    }
}

struct ThreadArgs {
    int chid;
    RxResult res;
};

void* rx_thread(void* p) {
    auto* a = static_cast<ThreadArgs*>(p);
    pthread_setname_np(pthread_self(), "p1rx");
    rx_loop(a->chid, false, a->res);
    return nullptr;
}

// Send kRounds messages; check each echo. Returns the first reply.
Reply tx_rounds(int coid, int& bad) {
    Reply first{};
    for (int i = 0; i < kRounds; ++i) {
        Msg m{kMsgType, static_cast<std::uint16_t>(i == 0 ? 1 : 0), i};
        Reply rep{};
        if (MsgSend(coid, &m, sizeof m, &rep, sizeof rep) == -1) {
            s0::info("MsgSend failed at %d errno=%s", i, s0::en(errno));
            ++bad;
            break;
        }
        if (rep.n != i + 1) ++bad;
        if (i == 0) first = rep;
    }
    return first;
}

int cmd_thread(std::string_view mode) {
    const unsigned flags = chan_flags(mode);
    const int chid = ChannelCreate(flags);
    s0::check(chid != -1, "p1.thread.channel", "mode=%.*s flags=0x%x errno=%s", (int)mode.size(), mode.data(),
              flags, chid == -1 ? s0::en(errno) : "0");
    if (chid == -1) return s0::exit_code();

    int e = s0::set_prio(SCHED_RR, kTxPrio);
    s0::check(e == 0, "p1.thread.tx_prio", "SCHED_RR %d rc=%s", kTxPrio, s0::en(e));

    ThreadArgs args{chid, {}};
    pthread_attr_t at;
    pthread_attr_init(&at);
    pthread_attr_setinheritsched(&at, PTHREAD_EXPLICIT_SCHED);
    pthread_attr_setschedpolicy(&at, SCHED_RR);
    sched_param sp{};
    sp.sched_priority = kRxPrio;
    pthread_attr_setschedparam(&at, &sp);
    pthread_t th;
    e = pthread_create(&th, &at, rx_thread, &args);
    s0::check(e == 0, "p1.thread.rx_create", "rx at SCHED_RR %d rc=%s", kRxPrio, s0::en(e));
    if (e != 0) return s0::exit_code();

    const int coid = ConnectAttach(0, 0, chid, _NTO_SIDE_CHANNEL, 0);
    s0::check(coid != -1, "p1.thread.connect", "coid=%d", coid);
    int bad = 0;
    const Reply first = tx_rounds(coid, bad);
    s0::check(bad == 0, "p1.thread.roundtrip", "rounds=%d bad=%d", kRounds, bad);

    const int pe = MsgSendPulse(coid, -1, kPulseProbe, 7);
    s0::check(pe != -1, "p1.thread.pulse_send", "MsgSendPulse rc=%d errno=%s", pe, pe == -1 ? s0::en(errno) : "0");
    MsgSendPulse(coid, -1, kPulseQuit, 0);
    pthread_join(th, nullptr);

    s0::info("RXPRIO mode=%.*s rx_own=%d tx=%d handler sched_priority=%d sched_curpriority=%d msg_info.priority=%d",
             (int)mode.size(), mode.data(), kRxPrio, kTxPrio, first.prio, first.curprio, first.info_prio);
    s0::info("RXPRIO_PULSE mode=%.*s handler sched_priority=%d sched_curpriority=%d", (int)mode.size(),
             mode.data(), args.res.pulse_prio, args.res.pulse_curprio);
    const int want = (mode == "fixed") ? kRxPrio : kTxPrio;
    s0::check(first.curprio == want, "p1.thread.msg_prio_expected",
              "mode=%.*s want curprio=%d got=%d", (int)mode.size(), mode.data(), want, first.curprio);
    s0::check(args.res.pulse_curprio == want, "p1.thread.pulse_prio_expected",
              "mode=%.*s want curprio=%d got=%d", (int)mode.size(), mode.data(), want, args.res.pulse_curprio);
    ConnectDetach(coid);
    ChannelDestroy(chid);
    return s0::exit_code();
}

int cmd_server(std::string_view mode, int drop_uid) {
    alarm(30);  // backstop: never outlive the scenario
    int e = s0::set_prio(SCHED_RR, kRxPrio);
    s0::check(e == 0, "p1.server.own_prio", "SCHED_RR %d rc=%s", kRxPrio, s0::en(e));
    const unsigned flags = chan_flags(mode);
    const int chid = ChannelCreate(flags);
    s0::check(chid != -1, "p1.server.channel", "flags=0x%x errno=%s", flags, chid == -1 ? s0::en(errno) : "0");
    if (chid == -1) return s0::exit_code();
    dispatch_t* dpp = dispatch_create_channel(chid, DISPATCH_FLAG_NOLOCK);
    name_attach_t* att = dpp ? name_attach(dpp, kName, 0) : nullptr;
    const int ne = errno;
    s0::info("NAME_ATTACH uid=%d name=%s result=%s errno=%s", (int)getuid(), kName, att ? "ok" : "fail",
             att ? "0" : s0::en(ne));
    if (FILE* f = std::fopen(kChanFile, "w")) {
        std::fprintf(f, "%d %d\n", (int)getpid(), chid);
        std::fclose(f);
    }
    if (drop_uid >= 0) {  // started as root: attach first, then become drop_uid
        const int ge = setgid(drop_uid);
        const int ue = setuid(drop_uid);
        s0::info("SERVER dropped setgid=%d setuid=%d now uid=%d", ge, ue, (int)getuid());
    }
    std::printf("READY\n");
    std::fflush(stdout);
    RxResult r;
    rx_loop(chid, true, r);
    s0::info("SERVER uid=%d mode=%.*s msgs=%d bad=%d probe_pulses=%d disconnect_seen=%d", (int)getuid(),
             (int)mode.size(), mode.data(), r.msgs, r.bad, r.probe_pulses, (int)r.disconnect_seen);
    s0::info("RXPRIO_XPROC mode=%.*s rx_own=%d handler sched_priority=%d sched_curpriority=%d msg_info.priority=%d",
             (int)mode.size(), mode.data(), kRxPrio, r.first_prio, r.first_curprio, r.first_info_prio);
    s0::check(r.msgs == kRounds && r.bad == 0, "p1.server.messages", "msgs=%d want=%d bad=%d", r.msgs, kRounds,
              r.bad);
    s0::check(r.probe_pulses == 1, "p1.server.pulse", "probe_pulses=%d", r.probe_pulses);
    s0::check(r.disconnect_seen, "p1.server.disconnect_pulse", "seen=%d", (int)r.disconnect_seen);
    if (att) name_detach(att, 0);
    return s0::exit_code();
}

int cmd_client() {
    int e = s0::set_prio(SCHED_RR, kTxPrio);
    s0::check(e == 0, "p1.client.own_prio", "SCHED_RR %d rc=%s", kTxPrio, s0::en(e));
    int coid = name_open(kName, 0);
    const char* how = "name_open";
    if (coid == -1) {
        s0::info("NAME_OPEN uid=%d result=fail errno=%s; falling back to pid/chid file", (int)getuid(),
                 s0::en(errno));
        int pid = 0, chid = 0;
        if (FILE* f = std::fopen(kChanFile, "r")) {
            if (std::fscanf(f, "%d %d", &pid, &chid) != 2) pid = 0;
            std::fclose(f);
        }
        coid = pid ? ConnectAttach(0, pid, chid, _NTO_SIDE_CHANNEL, 0) : -1;
        how = "ConnectAttach";
    } else {
        s0::info("NAME_OPEN uid=%d result=ok", (int)getuid());
    }
    s0::check(coid != -1, "p1.client.connect", "via=%s errno=%s", how, coid == -1 ? s0::en(errno) : "0");
    if (coid == -1) return s0::exit_code();
    int bad = 0;
    const Reply first = tx_rounds(coid, bad);
    s0::check(bad == 0, "p1.client.roundtrip", "via=%s rounds=%d bad=%d", how, kRounds, bad);
    s0::info("CLIENT saw server handler sched_priority=%d sched_curpriority=%d (server own=%d, client=%d)",
             first.prio, first.curprio, kRxPrio, kTxPrio);
    const int pe = MsgSendPulse(coid, -1, kPulseProbe, 42);
    s0::check(pe != -1, "p1.client.pulse_send", "rc=%d errno=%s", pe, pe == -1 ? s0::en(errno) : "0");
    if (std::string_view(how) == "name_open") {
        name_close(coid);
    } else {
        ConnectDetach(coid);
    }
    return s0::exit_code();
}

}  // namespace

int main(int argc, char** argv) {
    const std::string_view cmd = argc > 1 ? argv[1] : "";
    const std::string_view mode = argc > 2 ? argv[2] : "fixed";
    if (cmd == "flags") return cmd_flags();
    if (cmd == "thread") return cmd_thread(mode);
    if (cmd == "server") return cmd_server(mode, argc > 3 ? std::atoi(argv[3]) : -1);
    if (cmd == "client") return cmd_client();
    std::fprintf(stderr, "usage: p1_channel flags | thread fixed|plain | server fixed|plain | client\n");
    return 125;
}
