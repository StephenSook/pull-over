// S0 probe 3: a resource manager at a path (default /dev/potest) with iofunc
// defaults, a read() that returns one state line, and one custom devctl().
//
//   p3_resmgr server [path] [--drop]   attach and serve; --drop: after attach,
//                                      setuid to 1000 and try a second attach
//   p3_resmgr client [path]            devctl() from another process
#include "s0.h"

#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <devctl.h>
#include <fcntl.h>
#include <string_view>
#include <sys/iofunc.h>  // before dispatch.h so RESMGR_OCB_T is iofunc_ocb_t
#include <sys/dispatch.h>

namespace {

struct PoState {
    std::uint32_t magic;
    std::uint32_t state;
    std::uint32_t reads;
    std::uint32_t devctls;
};
constexpr std::uint32_t kMagic = 0x504f5330;  // "POS0"
#define DCMD_PO_STATE __DIOF(_DCMD_MISC, 0x50, PoState)

resmgr_connect_funcs_t g_connect;
resmgr_io_funcs_t g_io;
iofunc_attr_t g_attr;
PoState g_state{kMagic, 1, 0, 0};
char g_line[64];

int io_read(resmgr_context_t* ctp, io_read_t* msg, RESMGR_OCB_T* ocb) {
    int status = iofunc_read_verify(ctp, msg, ocb, nullptr);
    if (status != EOK) return status;
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE) return ENOSYS;
    if (ocb->offset == 0) ++g_state.reads;
    const int len = std::snprintf(g_line, sizeof g_line, "state=QUIET reads=%u devctls=%u\n",
                                  g_state.reads, g_state.devctls);
    const off_t left = len > ocb->offset ? len - ocb->offset : 0;
    const std::size_t n = std::min<std::size_t>(left, msg->i.nbytes);
    if (n == 0) {
        _IO_SET_READ_NBYTES(ctp, 0);
        return _RESMGR_NPARTS(0);
    }
    SETIOV(ctp->iov, g_line + ocb->offset, n);
    _IO_SET_READ_NBYTES(ctp, n);
    ocb->offset += n;
    return _RESMGR_NPARTS(1);
}

int io_devctl(resmgr_context_t* ctp, io_devctl_t* msg, RESMGR_OCB_T* ocb) {
    int status = iofunc_devctl_default(ctp, msg, ocb);
    if (status != _RESMGR_DEFAULT) return status;
    if (static_cast<unsigned>(msg->i.dcmd) != static_cast<unsigned>(DCMD_PO_STATE)) return ENOSYS;
    ++g_state.devctls;
    auto* out = static_cast<PoState*>(_DEVCTL_DATA(msg->o));
    *out = g_state;
    std::memset(&msg->o, 0, sizeof msg->o);
    msg->o.ret_val = 0;
    msg->o.nbytes = sizeof(PoState);
    return _RESMGR_PTR(ctp, &msg->o, sizeof msg->o + sizeof(PoState));
}

int cmd_server(const char* path, bool drop) {
    alarm(40);  // backstop
    dispatch_t* dpp = dispatch_create();
    s0::check(dpp != nullptr, "p3.dispatch_create", "errno=%s", dpp ? "0" : s0::en(errno));
    if (!dpp) return s0::exit_code();
    resmgr_attr_t rattr{};
    rattr.nparts_max = 1;
    rattr.msg_max_size = 2048;
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &g_connect, _RESMGR_IO_NFUNCS, &g_io);
    g_io.read = io_read;
    g_io.devctl = io_devctl;
    iofunc_attr_init(&g_attr, S_IFNAM | 0666, nullptr, nullptr);
    const int id = resmgr_attach(dpp, &rattr, path, _FTYPE_ANY, 0, &g_connect, &g_io, &g_attr);
    const int ae = errno;
    s0::info("RESMGR_ATTACH uid=%d path=%s result=%s errno=%s", (int)getuid(), path, id == -1 ? "fail" : "ok",
             id == -1 ? s0::en(ae) : "0");
    if (id == -1) return 3;  // distinct rc: attach refused (expected for non-root)
    if (drop) {
        const int ge = setgid(1000);
        const int ue = setuid(1000);
        s0::info("DROP setgid(1000)=%d setuid(1000)=%d now uid=%d euid=%d", ge, ue, (int)getuid(),
                 (int)geteuid());
        char second[128];
        std::snprintf(second, sizeof second, "%s_second", path);
        const int id2 = resmgr_attach(dpp, &rattr, second, _FTYPE_ANY, 0, &g_connect, &g_io, &g_attr);
        s0::info("RESMGR_ATTACH_AFTER_DROP uid=%d path=%s result=%s errno=%s", (int)getuid(), second,
                 id2 == -1 ? "fail" : "ok", id2 == -1 ? s0::en(errno) : "0");
        if (id2 != -1) resmgr_detach(dpp, id2, 0);
    }
    if (FILE* f = std::fopen("/tmp/s0/p3.pid", "w")) {
        std::fprintf(f, "%d\n", (int)getpid());
        std::fclose(f);
    }
    std::printf("READY\n");
    std::fflush(stdout);
    dispatch_context_t* ctp = dispatch_context_alloc(dpp);
    for (;;) {
        ctp = dispatch_block(ctp);
        if (!ctp) break;
        dispatch_handler(ctp);
    }
    return 0;
}

int cmd_client(const char* path) {
    const int fd = open(path, O_RDONLY);
    s0::check(fd != -1, "p3.client.open", "uid=%d path=%s errno=%s", (int)getuid(), path,
              fd == -1 ? s0::en(errno) : "0");
    if (fd == -1) return s0::exit_code();
    PoState st{};
    int ret = -1;
    const int e = devctl(fd, DCMD_PO_STATE, &st, sizeof st, &ret);
    s0::check(e == EOK && st.magic == kMagic, "p3.client.devctl",
              "uid=%d rc=%s ret=%d magic=0x%x state=%u reads=%u devctls=%u", (int)getuid(), s0::en(e), ret,
              st.magic, st.state, st.reads, st.devctls);
    char buf[128] = {};
    const ssize_t n = read(fd, buf, sizeof buf - 1);
    s0::check(n > 0, "p3.client.read", "n=%d line=%s", (int)n, n > 0 ? buf : "");
    close(fd);
    return s0::exit_code();
}

}  // namespace

int main(int argc, char** argv) {
    const std::string_view cmd = argc > 1 ? argv[1] : "";
    const char* path = "/dev/potest";
    bool drop = false;
    for (int i = 2; i < argc; ++i) {
        if (std::string_view(argv[i]) == "--drop") {
            drop = true;
        } else {
            path = argv[i];
        }
    }
    if (cmd == "server") return cmd_server(path, drop);
    if (cmd == "client") return cmd_client(path);
    std::fprintf(stderr, "usage: p3_resmgr server [path] [--drop] | client [path]\n");
    return 125;
}
