#include "qnx/qnx.hpp"

#include <cerrno>
#include <sys/neutrino.h>
#include <sys/trace.h>

namespace po::qnx {

int trace_event(int code, const char* text) noexcept {
  return TraceEvent(_NTO_TRACE_INSERTUSRSTREVENT, code, text) == -1 ? errno : 0;
}

} // namespace po::qnx
