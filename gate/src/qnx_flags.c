#include <sys/procmgr.h>

/* Every ability, for root and nonroot, denied and locked. */
#define POGATE_DENY_LOCK \
    (PROCMGR_ADN_ROOT | PROCMGR_ADN_NONROOT | PROCMGR_AOP_DENY | PROCMGR_AOP_LOCK)

/* The gate's ability drop. One exception: io-sock's dynamic ability network/jailroot,
   which a process needs to open a socket (evidence/target/dial-rootcause.log). It stays
   allowed for nonroot only and is locked there; root is denied it. Every other ability
   is denied and locked for root and nonroot.
   Returns 0, or the errno of the failed lookup or procmgr_ability call. */
int pogate_drop_abilities(void) {
    const int id = procmgr_ability_lookup("network/jailroot");
    if (id < 0) {
        return -id;
    }
    const unsigned jail = (unsigned)id;
    return procmgr_ability(0,
                           PROCMGR_ADN_NONROOT | PROCMGR_AOP_ALLOW | PROCMGR_AOP_LOCK | jail,
                           PROCMGR_ADN_ROOT | PROCMGR_AOP_DENY | PROCMGR_AOP_LOCK | jail,
                           POGATE_DENY_LOCK | PROCMGR_AID_EOL);
}
