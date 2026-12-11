#include "qnx/qnx.hpp"

#include <cerrno>
#include <cstring>
#include <secpol/secpol.h>
#include <sys/iofunc.h>
#include <sys/procmgr.h>
#include <unistd.h>

namespace po::qnx {

int drop_privileges(unsigned uid, dispatch_t* dpp, const char* probe_path, Log& log, int keep_prio) noexcept {
  // Root held in any id (real, effective or saved) is taken back first, so it can be given
  // up in all of them: setuid() as root sets real, effective and saved. seteuid(0) works
  // only when the real or saved uid is 0.
  if (geteuid() != 0) (void)seteuid(0);
  const bool root = geteuid() == 0;
  // Allowing an ability needs root, so this comes before setuid. Root itself is denied it.
  if (keep_prio > 0) {
    const int pr = procmgr_ability(
        0, PROCMGR_ADN_NONROOT | PROCMGR_AOP_ALLOW | PROCMGR_AID_PRIORITY,
        PROCMGR_ADN_NONROOT | PROCMGR_AOP_SUBRANGE | PROCMGR_AOP_LOCK | PROCMGR_AID_PRIORITY,
        static_cast<std::uint64_t>(1), static_cast<std::uint64_t>(keep_prio),
        PROCMGR_ADN_ROOT | PROCMGR_AOP_DENY | PROCMGR_AOP_LOCK | PROCMGR_AID_PRIORITY, PROCMGR_AID_EOL);
    if (pr != EOK) {
      log.error("drop: keeping priorities up to %d failed rc=%d", keep_prio, pr);
      return pr;
    }
  }
  // All four ids must end at uid: a real uid that already matches says nothing about the
  // effective one (a process can hold real uid 1000 and effective uid 0).
  const auto dropped = [uid] {
    return static_cast<unsigned>(getuid()) == uid && static_cast<unsigned>(geteuid()) == uid &&
           static_cast<unsigned>(getgid()) == uid && static_cast<unsigned>(getegid()) == uid;
  };
  if (root) {
    // No supplementary groups survive, and all three uids and gids become uid.
    if (setgroups(0, nullptr) == -1 || setgid(uid) == -1 || setuid(uid) == -1) {
      const int e = errno;
      log.error("drop: setgroups/setgid/setuid(%u) failed errno=%d", uid, e);
      return e ? e : EPERM;
    }
  } else if (!dropped()) {
    log.error("drop: not root and not uid %u (start this process as root)", uid);
    return EPERM;
  } else if (getgroups(0, nullptr) != 0 && setgroups(0, nullptr) == -1) {
    // Started as uid in every id, but with supplementary groups (Codex round 3): their file
    // access must not stay, and without root they cannot be cleared, so refuse to run.
    log.error("drop: started as uid %u with supplementary groups, which only root can clear", uid);
    return EPERM;
  }
  if (!dropped()) {
    log.error("drop: uid=%d euid=%d gid=%d egid=%d after setuid, want %u", static_cast<int>(getuid()),
              static_cast<int>(geteuid()), static_cast<int>(getgid()), static_cast<int>(getegid()), uid);
    return EPERM;
  }
  if (seteuid(0) == 0) {  // effect check: no id may still lead back to root
    (void)seteuid(uid);
    log.error("drop: uid 0 is still reachable after setuid(%u)", uid);
    return EPERM;
  }
  if (dpp == nullptr) dpp = dispatch_create();
  if (dpp == nullptr) return errno;
  // Deny and lock what a compromised process could use to widen its reach. Not "all":
  // ConnectAttach, timers, events and public channels stay, because the warning path
  // reconnects to a restarted peer after this point.
  constexpr unsigned kDeny = PROCMGR_ADN_ROOT | PROCMGR_ADN_NONROOT | PROCMGR_AOP_DENY | PROCMGR_AOP_LOCK;
  const int dr = procmgr_ability(
      0, kDeny | PROCMGR_AID_PATHSPACE, kDeny | PROCMGR_AID_SETUID, kDeny | PROCMGR_AID_SETGID,
      kDeny | PROCMGR_AID_SPAWN_SETUID, kDeny | PROCMGR_AID_SPAWN_SETGID, kDeny | PROCMGR_AID_SPAWN,
      kDeny | PROCMGR_AID_FORK, kDeny | PROCMGR_AID_MEM_PHYS, kDeny | PROCMGR_AID_MEM_SPECIAL, kDeny | PROCMGR_AID_IO,
      kDeny | PROCMGR_AID_INTERRUPT, kDeny | PROCMGR_AID_REBOOT,
      kDeny | PROCMGR_AID_CHROOT, kDeny | PROCMGR_AID_CLOCKSET, kDeny | PROCMGR_AID_MOUNTIFS,
      kDeny | PROCMGR_AID_XPROCESS_DEBUG, kDeny | PROCMGR_AID_XPROCESS_MEM_READ, kDeny | PROCMGR_AID_TRACE,
      kDeny | PROCMGR_AID_CONFSET, kDeny | PROCMGR_AID_ABLE_CREATE, PROCMGR_AID_EOL);
  // Without keep_prio the PRIORITY ability is denied and locked too (with it, it is already
  // locked to its subrange above).
  const int dp = keep_prio > 0 ? EOK : procmgr_ability(0, kDeny | PROCMGR_AID_PRIORITY, PROCMGR_AID_EOL);
  // A failed change is a failed drop, whatever the effect check below finds.
  if (dr != EOK || dp != EOK) {
    log.error("drop: procmgr_ability failed rc=%d (priority rc=%d)", dr, dp);
    return dr != EOK ? dr : dp;
  }
  // our S0 probe saw EOK from procmgr_ability when nothing changed (spike S0 item 5): check the effect.
  static resmgr_connect_funcs_t cf;
  static resmgr_io_funcs_t io;
  static iofunc_attr_t attr;
  iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &cf, _RESMGR_IO_NFUNCS, &io);
  iofunc_attr_init(&attr, S_IFNAM | 0600, nullptr, nullptr);
  resmgr_attr_t ra{};
  const int id = resmgr_attach(dpp, &ra, probe_path, _FTYPE_ANY, 0, &cf, &io, &attr);
  const int e = errno;
  if (id != -1) {
    resmgr_detach(dpp, id, 0);
    log.error("drop: uid=%d procmgr_ability rc=%d but resmgr_attach %s still works", (int)getuid(), dr, probe_path);
    return EACCES;
  }
  // A process started with a security type (our policy, config/secpol/pullover.policy) is
  // controlled by the policy: it decides a path attach before any ability, and refuses a path
  // it does not list with EACCES. So for a typed process this check confirms the policy's
  // refusal, not the lock above (the policy, which grants that type no pathspace ability, is
  // the control there; a failed procmgr_ability() call still fails the drop). An untyped
  // process (no policy, or the type "default") must get the ability refusal, EPERM.
  const bool typed = secpol_type_id() != 0;
  log.info("drop: uid=%d abilities locked; %s check resmgr_attach %s errno=%d(%s)", (int)getuid(),
           typed ? "policy" : "EPERM", probe_path, e, std::strerror(e));
  return e == EPERM || (typed && e == EACCES) ? 0 : e;
}

} // namespace po::qnx
