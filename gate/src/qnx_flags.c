#include <sys/procmgr.h>

const unsigned pogate_deny_and_lock =
    PROCMGR_ADN_ROOT | PROCMGR_ADN_NONROOT | PROCMGR_AOP_DENY |
    PROCMGR_AOP_LOCK | PROCMGR_AID_EOL;
