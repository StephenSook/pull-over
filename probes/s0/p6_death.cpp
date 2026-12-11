// S0 probe 6: learn that another process died, without polling.
//
//   p6_death watch               channel with _NTO_CHF_DISCONNECT + procmgr
//                                PROCESS_DEATH pulse; waits for the victim's death
//   p6_death victim              connects to the watcher, says hello, then waits
//   p6_death server              plain server for the reverse test
//   p6_death cwatch              client whose own channel has _NTO_CHF_COID_DISCONNECT;
//                                told when the server it is connected to dies
//   p6_death deathmodes          procmgr PROCESS_DEATH delivery variants (fork a child each)
#include "s0.h"

#include <cstdint>
#include <cstdlib>
#include <string_view>
#include <sys/neutrino.h>
#include <sys/procmgr.h>
#include <sys/wait.h>

namespace {

constexpr int kCodeDeath = _PULSE_CODE_MINAVAIL + 5;
constexpr const char* kWatchFile = "/tmp/s0/p6.watch";
constexpr const char* kVictimFile = "/tmp/s0/p6.victim";
constexpr const char* kServerFile = "/tmp/s0/p6.server";
constexpr std::uint64_t kWaitNs = 20'000'000'000ULL;  // per-receive timeout

void write_pair(const char* path, int a, int b) {
    if (FILE* f = std::fopen(path, "w")) {
        std::fprintf(f, "%d %d\n", a, b);
        std::fclose(f);
    }
}

bool read_pair(const char* path, int& a, int& b) {
    for (int i = 0; i < 100; ++i) {  // wait up to about 10 s for the file
        if (FILE* f = std::fopen(path, "r")) {
            const bool ok = std::fscanf(f, "%d %d", &a, &b) == 2;
            std::fclose(f);
            if (ok) return true;
        }
        usleep(100'000);
    }
    return false;
}

union Buf {
    _pulse pulse;
    char raw[64];
};

int cmd_watch() {
    const int uid = (int)getuid();
    const int chid = ChannelCreate(_NTO_CHF_DISCONNECT);
    const int self = ConnectAttach(0, 0, chid, _NTO_SIDE_CHANNEL, 0);
    s0::check(chid != -1 && self != -1, "p6.watch.channel", "chid=%d coid=%d", chid, self);
    if (chid == -1 || self == -1) return s0::exit_code();

    // The mode deathmodes showed to work: registered with the process manager and
    // updateable, so the pulse value carries the dead process's pid.
    sigevent ev{};
    SIGEV_PULSE_INIT(&ev, self, 10, kCodeDeath, 0);
    SIGEV_MAKE_UPDATEABLE(&ev);
    const int rr = MsgRegisterEvent(&ev, SYSMGR_COID);
    s0::info("MsgRegisterEvent(SYSMGR_COID) rc=%d errno=%s", rr, rr == -1 ? s0::en(errno) : "0");
    const int nid = procmgr_event_notify_add(PROCMGR_EVENT_PROCESS_DEATH, &ev);
    s0::info("NOTIFY_ADD uid=%d PROCESS_DEATH registered+updateable result=%d errno=%s", uid, nid,
             nid == -1 ? s0::en(errno) : "0");
    const bool have_procmgr = nid != -1;

    write_pair(kWatchFile, (int)getpid(), chid);
    int victim = -1, dummy = 0;
    if (!read_pair(kVictimFile, victim, dummy)) {
        s0::check(false, "p6.watch.victim_file", "no victim pid");
        return s0::exit_code();
    }
    s0::info("WATCH uid=%d victim pid=%d", uid, victim);

    bool hello = false, disc = false, death = false;
    int victim_scoid = -1, death_events = 0;
    while (!(disc && (death || !have_procmgr))) {
        Buf b{};
        _msg_info info{};
        TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_RECEIVE, nullptr, &kWaitNs, nullptr);
        const rcvid_t rcvid = MsgReceive(chid, &b, sizeof b, &info);
        if (rcvid == -1) {
            s0::info("MsgReceive ended errno=%s", s0::en(errno));
            break;
        }
        if (rcvid > 0) {  // the victim's hello
            hello = true;
            victim_scoid = info.scoid;
            s0::info("HELLO from pid=%d scoid=%d", (int)info.pid, (int)info.scoid);
            MsgReply(rcvid, EOK, nullptr, 0);
            continue;
        }
        if (b.pulse.code == _PULSE_CODE_DISCONNECT) {
            s0::info("NOTICE disconnect pulse scoid=%d (victim scoid=%d)", (int)b.pulse.scoid, victim_scoid);
            if (b.pulse.scoid == victim_scoid) disc = true;
            ConnectDetach(b.pulse.scoid);
        } else if (b.pulse.code == kCodeDeath) {
            ++death_events;
            const int dead = b.pulse.value.sival_int;
            if (dead == victim) {
                death = true;
                s0::info("NOTICE procmgr PROCESS_DEATH pulse value=%d (matches victim)", dead);
            }
        } else {
            s0::info("PULSE other code=%d", (int)b.pulse.code);
        }
    }
    s0::info("WATCH uid=%d death_pulses_total=%d (any process)", uid, death_events);
    s0::check(hello, "p6.watch.hello", "victim connected=%d", (int)hello);
    s0::check(disc, "p6.watch.disconnect_notice", "uid=%d disconnect pulse for victim=%d", uid, (int)disc);
    s0::info("PROCMGR_DEATH uid=%d registered=%d notice_for_victim=%d", uid, (int)have_procmgr, (int)death);
    if (have_procmgr) procmgr_event_notify_delete(nid);
    return s0::exit_code();
}

int cmd_victim() {
    int pid = 0, chid = 0;
    write_pair(kVictimFile, (int)getpid(), 0);
    if (!read_pair(kWatchFile, pid, chid)) return 2;
    const int coid = ConnectAttach(0, pid, chid, _NTO_SIDE_CHANNEL, 0);
    if (coid == -1) {
        s0::info("VICTIM ConnectAttach errno=%s", s0::en(errno));
        return 3;
    }
    char m[8] = "hello";
    MsgSend(coid, m, sizeof m, nullptr, 0);
    s0::info("VICTIM pid=%d connected; waiting to be killed", (int)getpid());
    for (;;) pause();
}

int cmd_server() {
    alarm(30);
    const int chid = ChannelCreate(0);
    write_pair(kServerFile, (int)getpid(), chid);
    for (;;) {
        Buf b{};
        const rcvid_t r = MsgReceive(chid, &b, sizeof b, nullptr);
        if (r > 0) MsgReply(r, EOK, nullptr, 0);
    }
}

int cmd_cwatch() {
    const int uid = (int)getuid();
    const int mychid = ChannelCreate(_NTO_CHF_COID_DISCONNECT);
    s0::check(mychid != -1, "p6.cwatch.channel", "COID_DISCONNECT chid=%d errno=%s", mychid,
              mychid == -1 ? s0::en(errno) : "0");
    int pid = 0, chid = 0;
    if (mychid == -1 || !read_pair(kServerFile, pid, chid)) return s0::exit_code() + 1;
    const int coid = ConnectAttach(0, pid, chid, _NTO_SIDE_CHANNEL, 0);
    char m[8] = "hi";
    const long sr = coid == -1 ? -1 : MsgSend(coid, m, sizeof m, nullptr, 0);
    s0::check(sr != -1, "p6.cwatch.connect", "server pid=%d coid=%d", pid, coid);
    write_pair("/tmp/s0/p6.cwatch.ready", (int)getpid(), coid);
    Buf b{};
    TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_RECEIVE, nullptr, &kWaitNs, nullptr);
    const rcvid_t r = MsgReceive(mychid, &b, sizeof b, nullptr);
    const bool got = r == 0 && b.pulse.code == _PULSE_CODE_COIDDEATH;
    s0::info("NOTICE cwatch rcvid=%ld code=%d value=%d (our coid=%d)", (long)r, r == 0 ? (int)b.pulse.code : 0,
             r == 0 ? b.pulse.value.sival_int : 0, coid);
    s0::check(got && b.pulse.value.sival_int == coid, "p6.cwatch.coiddeath_notice",
              "uid=%d server death seen=%d", uid, (int)got);
    return s0::exit_code();
}

// Try procmgr PROCESS_DEATH delivery variants; each forks one child that exits.
struct DeathMode {
    const char* name;
    bool legacy;      // procmgr_event_notify() instead of _add()
    bool updateable;  // SIGEV_MAKE_UPDATEABLE
    int reg_coid;     // MsgRegisterEvent coid, or 0 for none
    int prio;         // pulse priority
};

void try_death_mode(const DeathMode& m) {
    const int chid = ChannelCreate(0);
    const int coid = ConnectAttach(0, 0, chid, _NTO_SIDE_CHANNEL, 0);
    sigevent ev{};
    SIGEV_PULSE_INIT(&ev, coid, m.prio, kCodeDeath, 0);
    if (m.updateable) SIGEV_MAKE_UPDATEABLE(&ev);
    int rr = 0;
    if (m.reg_coid != 0) rr = MsgRegisterEvent(&ev, m.reg_coid);
    const int id = m.legacy ? procmgr_event_notify(PROCMGR_EVENT_PROCESS_DEATH, &ev)
                            : procmgr_event_notify_add(PROCMGR_EVENT_PROCESS_DEATH, &ev);
    const int ie = errno;
    const pid_t child = fork();
    if (child == 0) _exit(0);
    int pulses = 0, match = 0, first_value = 0;
    for (;;) {
        _pulse p{};
        const std::uint64_t ns = 5'000'000'000ULL;
        TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_RECEIVE, nullptr, &ns, nullptr);
        if (MsgReceivePulse(chid, &p, sizeof p, nullptr) == -1) break;
        if (p.code != kCodeDeath) continue;
        if (pulses++ == 0) first_value = p.value.sival_int;
        if (p.value.sival_int == child) {
            match = 1;
            break;
        }
    }
    int st = 0;
    waitpid(child, &st, 0);
    s0::info("DEATHMODE uid=%d mode=%s register_rc=%d notify_rc=%d errno=%s child=%d pulses=%d first_value=%d "
             "value_matches_child=%d",
             (int)getuid(), m.name, rr, id, id == -1 ? s0::en(ie) : "0", (int)child, pulses, first_value, match);
    if (m.legacy) {
        procmgr_event_notify(0, &ev);  // flags 0 removes it; a null event pointer crashed in S0
    } else if (id != -1) {
        procmgr_event_notify_delete(id);
    }
    ConnectDetach(coid);
    ChannelDestroy(chid);
}

int cmd_deathmodes() {
    const DeathMode modes[] = {
        {"add_plain", false, false, 0, 10},
        {"add_updateable", false, true, 0, 10},
        {"add_reg_sysmgr", false, false, SYSMGR_COID, 10},
        {"add_reg_sysmgr_updateable", false, true, SYSMGR_COID, 10},
        {"add_reg_any_server", false, false, _NTO_REGEVENT_ALLOW_ANY_SERVER, 10},
        {"legacy_plain", true, false, 0, 10},
        {"legacy_reg_sysmgr", true, false, SYSMGR_COID, 10},
    };
    for (const auto& m : modes) try_death_mode(m);
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    const std::string_view cmd = argc > 1 ? argv[1] : "";
    if (cmd == "deathmodes") return cmd_deathmodes();
    if (cmd == "watch") return cmd_watch();
    if (cmd == "victim") return cmd_victim();
    if (cmd == "server") return cmd_server();
    if (cmd == "cwatch") return cmd_cwatch();
    std::fprintf(stderr, "usage: p6_death watch|victim|server|cwatch\n");
    return 125;
}
