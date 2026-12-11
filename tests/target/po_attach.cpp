// po_attach: tries to attach one path in the path space, as whoever runs it, for tests: can this
// process register a path (a resource manager's name)? Detaches at once if it could.
//
//   po_attach <path>
//
// Prints "attach path=<p> uid=<u> euid=<u> result=<ok|refused> errno=<e> (<text>)". Exit 0 when
// the attach worked, 1 when it was refused, 2 on a harness error.
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <sys/dispatch.h>
#include <sys/iofunc.h>
#include <unistd.h>

int main(int argc, char** argv) {
  if (argc != 2) {
    std::fprintf(stderr, "usage: po_attach <path>\n");
    return 2;
  }
  dispatch_t* dpp = dispatch_create();
  if (dpp == nullptr) {
    std::printf("attach path=%s uid=%d euid=%d result=harness errno=%d (%s)\n", argv[1], static_cast<int>(getuid()),
                static_cast<int>(geteuid()), errno, std::strerror(errno));
    return 2;
  }
  static resmgr_connect_funcs_t cf;
  static resmgr_io_funcs_t io;
  static iofunc_attr_t attr;
  iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &cf, _RESMGR_IO_NFUNCS, &io);
  iofunc_attr_init(&attr, S_IFNAM | 0600, nullptr, nullptr);
  resmgr_attr_t ra{};
  const int id = resmgr_attach(dpp, &ra, argv[1], _FTYPE_ANY, 0, &cf, &io, &attr);
  const int e = errno;
  std::printf("attach path=%s uid=%d euid=%d result=%s errno=%d (%s)\n", argv[1], static_cast<int>(getuid()),
              static_cast<int>(geteuid()), id != -1 ? "ok" : "refused", id != -1 ? 0 : e,
              id != -1 ? "-" : std::strerror(e));
  if (id != -1) resmgr_detach(dpp, id, 0);
  return id != -1 ? 0 : 1;
}
