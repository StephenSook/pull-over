// po_secpol: makes the one connection our security policy decides, for tests: to the
// listener's channel (name_open po_listener, the way the AI check connects). Run it with a
// type, as the AI check's user: on -u 1000:1000 -T <type> po_secpol
//
// Prints its own pid, uid, security type and the result:
//   secpol pid=<p> uid=<u> type=<name> connect=<ok|refused> errno=<e> (<text>)
// Exit 0 when the connection was made, 1 when it was refused, 2 on a harness error.
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <secpol/secpol.h>
#include <sys/dispatch.h>
#include <unistd.h>

#include "common/proto.h"

int main() {
  const char* type = "unknown";
  secpol_file_t* h = secpol_open(nullptr, 0);
  if (h != nullptr) {
    const char* name = secpol_get_type_name(h, secpol_type_id());
    if (name != nullptr) type = name;
  } else {
    type = "none (no policy file)";
  }
  const int coid = name_open(po::proto::kListenerName, 0);
  const int e = errno;
  std::printf("secpol pid=%d uid=%d type=%s connect=%s errno=%d (%s)\n", static_cast<int>(getpid()),
              static_cast<int>(getuid()), type,
              coid != -1 ? "ok" : "refused", coid != -1 ? 0 : e, coid != -1 ? "-" : std::strerror(e));
  if (coid != -1) name_close(coid);
  if (h != nullptr) secpol_close(h);
  return coid != -1 ? 0 : (e == ENOENT ? 2 : 1);
}
