// S0 probe 5: as root, register a slog2 buffer, prove two privileged actions
// work (positive control), drop and lock every ability with procmgr_ability(),
// then show the same actions fail with EPERM and log the EPERM line to slog2.
#include "s0.h"

#include <cstdio>
#include <cstdlib>
#include <sys/iofunc.h>  // before dispatch.h so RESMGR_OCB_T is iofunc_ocb_t
#include <sys/dispatch.h>
#include <sys/procmgr.h>
#include <sys/slog2.h>

namespace {

resmgr_connect_funcs_t g_connect;
resmgr_io_funcs_t g_io;
iofunc_attr_t g_attr;

// Returns 0 on success, else errno. Detaches again on success.
int try_attach(dispatch_t* dpp, const char* path) {
    resmgr_attr_t rattr{};
    rattr.nparts_max = 1;
    rattr.msg_max_size = 512;
    const int id = resmgr_attach(dpp, &rattr, path, _FTYPE_ANY, 0, &g_connect, &g_io, &g_attr);
    if (id == -1) return errno;
    resmgr_detach(dpp, id, 0);
    return 0;
}

int try_prio(int p) {
    const auto orig = s0::prio_now();
    const int e = s0::set_prio(SCHED_FIFO, p);
    if (e == 0) s0::set_prio(orig.policy, orig.prio);
    return e;
}

}  // namespace

int main() {
    const int uid = (int)getuid();
    s0::info("ABILITY start uid=%d euid=%d pid=%d", uid, (int)geteuid(), (int)getpid());

    slog2_buffer_set_config_t cfg{};
    slog2_buffer_t buf[1]{};
    cfg.num_buffers = 1;
    cfg.buffer_set_name = "pullover_s0";
    cfg.verbosity_level = SLOG2_INFO;
    cfg.buffer_config[0].buffer_name = "main";
    cfg.buffer_config[0].num_pages = 1;
    const int sr = slog2_register(&cfg, buf, 0);
    s0::check(sr == 0, "p5.slog2_register", "rc=%d errno=%s", sr, sr ? s0::en(errno) : "0");
    if (sr == 0) slog2f(buf[0], 0, SLOG2_INFO, "S0 p5 start uid=%d pid=%d", uid, (int)getpid());

    dispatch_t* dpp = dispatch_create();
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &g_connect, _RESMGR_IO_NFUNCS, &g_io);
    iofunc_attr_init(&g_attr, S_IFNAM | 0666, nullptr, nullptr);

    // Positive controls: these must work before the drop, or the EPERM after it proves nothing.
    const int a0 = try_attach(dpp, "/dev/po_able_ctl");
    s0::check(a0 == 0, "p5.control.attach_before_drop", "uid=%d resmgr_attach /dev/po_able_ctl rc=%s", uid,
              s0::en(a0));
    const int p0 = try_prio(70);
    s0::check(p0 == 0, "p5.control.prio70_before_drop", "uid=%d SCHED_FIFO 70 rc=%s", uid, s0::en(p0));

    // Drop and lock every ability, root and non-root domains (keep none).
    const int dr = procmgr_ability(0, PROCMGR_ADN_ROOT | PROCMGR_ADN_NONROOT | PROCMGR_AOP_DENY |
                                          PROCMGR_AOP_LOCK | PROCMGR_AID_EOL);
    s0::check(dr == EOK, "p5.drop_all", "procmgr_ability(deny|lock all) rc=%s", s0::en(dr));

    const int a1 = try_attach(dpp, "/dev/po_able");
    s0::check(a1 == EPERM, "p5.attach_after_drop_is_eperm", "uid=%d resmgr_attach /dev/po_able rc=%s", uid,
              s0::en(a1));
    const int p1 = try_prio(70);
    s0::check(p1 == EPERM, "p5.prio70_after_drop_is_eperm", "uid=%d SCHED_FIFO 70 rc=%s", uid, s0::en(p1));
    const int p2 = try_prio(20);
    s0::info("ABILITY after drop SCHED_FIFO 20 (unprivileged range) rc=%s", s0::en(p2));
    const int re = procmgr_ability(0, PROCMGR_ADN_ROOT | PROCMGR_AOP_ALLOW | PROCMGR_AID_PATHSPACE,
                                   PROCMGR_AID_EOL);
    s0::info("ABILITY re-allow PATHSPACE after lock: procmgr_ability rc=%s", s0::en(re));
    const int a2 = try_attach(dpp, "/dev/po_able");
    s0::check(a2 == EPERM, "p5.lock_holds_after_reallow_attempt",
              "resmgr_attach after the re-allow call rc=%s (EPERM means the lock held)", s0::en(a2));

    if (sr == 0) {
        const int lr = slog2f(buf[0], 0, SLOG2_ERROR, "S0 p5 EPERM resmgr_attach path=/dev/po_able errno=%d uid=%d",
                              a1, uid);
        s0::check(lr == 0, "p5.slog2f_after_drop", "rc=%d", lr);
    }

    // Signal the script that the drop is done, then stay alive briefly for pidin.
    if (FILE* f = std::fopen("/tmp/s0/p5.ready", "w")) {
        std::fprintf(f, "%d\n", (int)getpid());
        std::fclose(f);
    } else {
        s0::info("ready file write failed errno=%s", s0::en(errno));
    }
    sleep(4);
    return s0::exit_code();
}
