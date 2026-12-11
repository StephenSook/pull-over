#include "qnx/qnx.hpp"

#include <cerrno>
#include <sys/procmgr.h>
#include <sys/siginfo.h>

namespace po::qnx {

int watch_deaths(int coid, int code, int prio) noexcept {
  static sigevent ev{};  // procmgr keeps a reference to the registered event
  SIGEV_PULSE_INIT(&ev, coid, prio, code, 0);
  SIGEV_MAKE_UPDATEABLE(&ev);
  if (MsgRegisterEvent(&ev, SYSMGR_COID) == -1) return errno;
  return procmgr_event_notify_add(PROCMGR_EVENT_PROCESS_DEATH, &ev) == -1 ? errno : 0;
}

} // namespace po::qnx
