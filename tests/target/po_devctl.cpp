// po_devctl: malformed devctl messages to /dev/pullover and /dev/mic.
//
//   po_devctl        (run as root, so both devices open for writing)
//
// Each request is sent with MsgSendv on the open descriptor, so the probe controls exactly
// what reaches the server:
//   control    a whole, well-formed request (GET, STATUS, SIDE back to right): EOK
//   short      a header that claims a full request, with no data after it: EBADMSG
//              (the handler must judge by what it received, not by what the client claims)
//   combine    two requests sent as one combine message: refused (EBADMSG from the library,
//              or ENOTSUP from our handler; we serve single messages)
//   small      a request whose reply buffer is smaller than the reply: EINVAL
//   long       a whole request whose header claims one byte more: EINVAL (exact lengths)
//   surplus    a whole request with the right header, and one byte more sent after it:
//              EINVAL (what was received must be exactly the header and the command's data)
// Exit 0 when every result is the one above; each line prints the result and the wanted one.
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <sys/iomsg.h>
#include <sys/neutrino.h>
#include <unistd.h>

#include "common/proto.h"

namespace {

using Hdr = struct _io_devctl;
using ReplyHdr = struct _io_devctl_reply;

int bad = 0;

int send(int fd, const void* in, std::size_t in_len, void* out, std::size_t out_len) {
  iov_t si[1];
  iov_t ri[1];
  SETIOV(&si[0], const_cast<void*>(in), in_len);
  SETIOV(&ri[0], out, out_len);
  return MsgSendv(fd, si, 1, ri, 1) == -1 ? errno : EOK;
}

void want(const char* what, int got, int wanted) {
  const bool ok = got == wanted;
  std::printf("%s %s: got %d (%s), want %d (%s)\n", ok ? "ok  " : "BAD ", what, got, std::strerror(got), wanted,
              std::strerror(wanted));
  if (!ok) ++bad;
}

Hdr header(unsigned dcmd, std::size_t nbytes) {
  Hdr h{};
  h.type = _IO_DEVCTL;
  h.combine_len = sizeof h;
  h.dcmd = static_cast<int>(dcmd);
  h.nbytes = static_cast<std::uint32_t>(nbytes);
  return h;
}

template <typename T>
struct Request {
  Hdr h;
  T body;
};

template <typename T>
struct Reply {
  ReplyHdr h;
  T body;
};

// A read-type command (no input data): whole, as a combine of two, and with a short reply buffer.
template <typename T>
void reads(const char* dev, int fd, unsigned dcmd) {
  char what[96];
  Reply<T> r{};
  Hdr h = header(dcmd, sizeof(T));
  std::snprintf(what, sizeof what, "%s control: whole read request", dev);
  want(what, send(fd, &h, sizeof h, &r, sizeof r), EOK);

  // The first part claims no data, so its length (combine_len) is consistent and the
  // resource-manager library hands each part to the handler.
  Hdr pair[2] = {header(dcmd, 0), header(dcmd, sizeof(T))};
  pair[0].combine_len = static_cast<std::uint16_t>(sizeof pair[0] | _IO_COMBINE_FLAG);
  std::snprintf(what, sizeof what, "%s combine: two read requests in one message", dev);
  // Refused either way: the resource-manager library answered EBADMSG to this combine on
  // both the old and the fixed handler (it never reached them), and check_devctl answers
  // ENOTSUP to any combine part that does reach a handler.
  const int c = send(fd, pair, sizeof pair, &r, sizeof r);
  want(what, c, c == EBADMSG ? EBADMSG : ENOTSUP);

  std::snprintf(what, sizeof what, "%s small: reply buffer 4 bytes short", dev);
  want(what, send(fd, &h, sizeof h, &r, sizeof r - 4), EINVAL);
}

}  // namespace

int main() {
  std::printf("po_devctl uid=%d\n", getuid());
  const int po = open("/dev/pullover", O_RDWR);
  const int mic = open("/dev/mic", O_RDWR);
  if (po == -1 || mic == -1) {
    std::printf("open failed: pullover=%d mic=%d errno=%d (%s)\n", po, mic, errno, std::strerror(errno));
    return 2;
  }

  reads<po::proto::StateView>("/dev/pullover GET", po, DCMD_PO_GET);
  reads<po::proto::MicStatus>("/dev/mic STATUS", mic, DCMD_MIC_STATUS);

  // A whole SIDE request (back to right, the default) is the control for the short one.
  Request<po::proto::SideRequest> side{header(DCMD_PO_SIDE, sizeof(po::proto::SideRequest)), {}};
  side.body.side = 0;
  Reply<po::proto::SideRequest> side_reply{};
  want("/dev/pullover SIDE control: whole request", send(po, &side, sizeof side, &side_reply, sizeof side_reply), EOK);
  std::printf("     side control reply: accepted=%u reason=%.62s\n", side_reply.body.accepted, side_reply.body.reason);
  // The header claims a whole SideRequest; no data follows it.
  want("/dev/pullover SIDE short: header only", send(po, &side.h, sizeof side.h, &side_reply, sizeof side_reply),
       EBADMSG);
  // A whole SideRequest whose header claims one byte more than the request (Codex round 2,
  // LOW): lengths must match exactly.
  struct {
    Hdr h;
    po::proto::SideRequest body;
    unsigned char extra;
  } longer{header(DCMD_PO_SIDE, sizeof(po::proto::SideRequest) + 1), {}, 0};
  want("/dev/pullover SIDE long: header claims one byte more",
       send(po, &longer, sizeof longer, &side_reply, sizeof side_reply), EINVAL);
  // A whole SideRequest with the right header, and one extra byte sent after it (Codex round
  // 3, LOW): the received length must equal the header plus the command's data.
  {
    Request<po::proto::SideRequest> right{header(DCMD_PO_SIDE, sizeof(po::proto::SideRequest)), {}};
    unsigned char extra = 0;
    iov_t si[3];
    iov_t ri[1];
    SETIOV(&si[0], &right.h, sizeof right.h);
    SETIOV(&si[1], &right.body, sizeof right.body);
    SETIOV(&si[2], &extra, 1);
    SETIOV(&ri[0], &side_reply, sizeof side_reply);
    want("/dev/pullover SIDE surplus: one byte after a whole request", MsgSendv(po, si, 3, ri, 1) == -1 ? errno : EOK,
         EINVAL);
  }
  // MIC_SOURCE short: a header claiming a whole MicSource, no data. Never sent whole here, so
  // the probe never changes mic's source itself.
  const Hdr src = header(DCMD_MIC_SOURCE, sizeof(po::proto::MicSource));
  Reply<po::proto::MicSource> src_reply{};
  want("/dev/mic SOURCE short: header only", send(mic, &src, sizeof src, &src_reply, sizeof src_reply), EBADMSG);

  close(po);
  close(mic);
  std::printf("po_devctl verdict bad=%d %s\n", bad, bad == 0 ? "PASS" : "FAIL");
  return bad == 0 ? 0 : 1;
}
