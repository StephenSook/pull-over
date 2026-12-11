#pragma once
// Checks a devctl request before its handler reads its data or writes a reply.
//
// The client sets msg->i.nbytes; it is a claim, not a count. Following QNX's guidance for
// resource managers (Writing a resource manager, "Message checking"), the data actually
// received is ctp->size - sizeof(msg->i), and the space for a reply is ctp->msg_max_size.
// We serve only single messages: a part of a combine message (ctp->rcvid == 0, or a
// message that does not start at the beginning of the receive buffer) is refused.
#include <cerrno>
#include <cstddef>
#include <sys/iofunc.h>  // before sys/dispatch.h, so RESMGR_OCB_T is the iofunc OCB
#include <sys/dispatch.h>

namespace po::qnx {

// EOK when the handler may read `in` bytes of data after msg->i and reply with `out` bytes
// after msg->o in place. Otherwise the errno to return, before anything is read or changed:
//   ENOTSUP  part of a combine message;
//   EINVAL   the declared length is not exactly the command's, more than the command's data
//            was sent, or its reply buffer cannot hold the reply (it would be cut short
//            without a word);
//   EBADMSG  the declared data was not received.
inline int check_devctl(const resmgr_context_t* ctp, const io_devctl_t* msg, std::size_t in,
                        std::size_t out) noexcept {
  if (ctp->rcvid == 0 || static_cast<void*>(ctp->msg) != static_cast<const void*>(msg) ||
      ctp->size != static_cast<std::size_t>(ctp->info.msglen)) {
    return ENOTSUP;
  }
  // Lengths must match exactly: the client's declared data is the command's size (the larger
  // of what it sends and what it gets back).
  if (msg->i.nbytes != (in > out ? in : out)) return EINVAL;
  // And the whole message the client sent was received (a read-only command sends only the
  // header; a command with input sends the header and its data).
  if (ctp->info.srcmsglen != ctp->info.msglen) return EINVAL;
  const std::size_t have = ctp->size >= sizeof msg->i ? ctp->size - sizeof msg->i : 0;
  if (have < in) return EBADMSG;
  // Nothing more than the command's data either (Codex round 3): a command with input sends
  // exactly nbytes after the header, a read-only one nothing.
  if (have != (in > 0 ? static_cast<std::size_t>(msg->i.nbytes) : 0)) return EINVAL;
  const std::size_t head = sizeof msg->i > sizeof msg->o ? sizeof msg->i : sizeof msg->o;
  if (head + out > static_cast<std::size_t>(ctp->msg_max_size)) return EINVAL;
  if (static_cast<std::size_t>(ctp->info.dstmsglen) < sizeof msg->o + out) return EINVAL;
  return EOK;
}

} // namespace po::qnx
