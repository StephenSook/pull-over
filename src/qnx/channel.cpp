#include "qnx/qnx.hpp"

#include <cerrno>
#include <sys/neutrino.h>

namespace po::qnx {

int make_channel(Channel& ch, unsigned flags, const char* name) noexcept {
  ch.chid = ChannelCreate(flags);
  if (ch.chid == -1) return errno;
  ch.self_coid = ConnectAttach(0, 0, ch.chid, _NTO_SIDE_CHANNEL, 0);
  if (ch.self_coid == -1) return errno;
  if (name != nullptr) {
    // name_attach needs a dispatch handle; wrap our own channel so its flags are kept.
    dispatch_t* dpp = dispatch_create_channel(ch.chid, DISPATCH_FLAG_NOLOCK);
    if (dpp == nullptr) return errno;
    ch.name = name_attach(dpp, name, 0);
    if (ch.name == nullptr) return errno;
  }
  return 0;
}

dispatch_t* make_dispatch(unsigned extra_flags) noexcept {
  const int chid = ChannelCreate(_NTO_CHF_DISCONNECT | extra_flags);
  if (chid == -1) return nullptr;
  dispatch_t* dpp = dispatch_create_channel(chid, 0);
  if (dpp == nullptr) ChannelDestroy(chid);
  return dpp;
}

} // namespace po::qnx
