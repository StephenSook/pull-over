// pullover (priority 68): holds the warning state that the screens read.
//
// /dev/pullover
//   read()              the STATE-PROTOCOL v1 JSON object, one line
//   devctl PO_GET       the same facts as a binary StateView
//   devctl PO_UPDATE    from the listener only (needs the file open for writing)
//   devctl PO_SIDE      a settings request; refused while a warning is active
//
// Who may write: /dev/pullover is owned by the warning-path uid (1001), group 1000, with mode
// 0664, so only that uid, that group (the bridge, for PO_SIDE) and root can open it for
// writing. PO_UPDATE is accepted only from uid 1001 or root, and among those only from the pid
// listed in /po_dir, an object only root can write (the listener fills it in while it is still
// root). With no trusted /po_dir, or no pid in it, every update is
// refused and the state stays INCONCLUSIVE (fail closed). The binding holds until procmgr
// reports the bound pid dead; then the state is RESTARTING until the listener /po_dir
// names writes. Anything else gets EPERM, the state does not change, and slog2 names the
// refused pid.
//
// Never blank, and never a stale value shown as live:
//   INCONCLUSIVE  before the first update
//   HELD          the bound listener has sent nothing for 3 block periods (stopped or hung);
//                 the last judgment's fields stay, and the age keeps growing
//   RESTARTING    the bound listener died; held until a new listener has judged a block
// A 64 ms tick re-evaluates the state, so these changes are logged even with no reader.
//
// Starts as root only to attach /dev/pullover and register for death notices, then
// becomes its own uid (1002) and locks its abilities. Its channel has no
// _NTO_CHF_UNBLOCK, so a client whose deadline passes is released by the kernel even if
// pullover is stopped while holding the message. That is safe only because pullover has
// one dispatch context on one thread and every handler replies before the next receive
// (see make_dispatch in qnx.hpp); keep it that way.
#include "common/priorities.h"
#include "common/lease.h"
#include "common/proto.h"
#include "common/statejson.h"
#include "qnx/devctl.hpp"
#include "qnx/qnx.hpp"

#include <algorithm>
#include <array>
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <sys/iofunc.h>
#include <sys/dispatch.h>
#include <sys/neutrino.h>
#include <sys/utsname.h>
#include <unistd.h>

namespace {

using po::proto::StateUpdate;
using po::proto::StateView;

struct Pullover {
  po::qnx::Log log;
  StateView view{};
  StateUpdate last{};
  bool have_update = false;
  std::int64_t start_ns = 0;
  std::int64_t since_ns = 0;
  std::int64_t last_update_ns = 0;
  std::int64_t last_audio_ns = 0;  // stamp of the newest block any listener has judged
  // The writer binding (see the header comment).
  int bound_pid = 0;
  const po::proto::BridgeKey* key = nullptr;  // /po_bkey, mapped at start
  bool restarting = false;
  unsigned dir_warned_owner = ~0u;
  int dead_listener = 0;
  // Refusal logging: one line per new refused pid, then at most one a second.
  int refused_pid = 0;
  std::int64_t refused_logged_ns = 0;
  std::uint64_t refused = 0;
  unsigned published = po::proto::kInconclusive;
  char qnx[128] = "QNX";
  // The JSON text each open reader started on (io_read), kept until it closes, so a reader
  // that takes the text in short reads gets one whole view, whatever other readers do. A
  // fixed table keyed by the open. Only when every entry is in use is one taken from a reader,
  // in turn, and that reader then gets end of file, never the end of another view.
  struct Reader {
    const void* ocb = nullptr;
    char json[1024] = {};
  };
  std::array<Reader, 16> readers{};
  std::size_t reader_next = 0;
};
Pullover g;

resmgr_connect_funcs_t g_connect;
resmgr_io_funcs_t g_io;
iofunc_attr_t g_attr;

// Which state to publish now.
unsigned decide(std::int64_t now) noexcept {
  if (g.restarting) return po::proto::kRestarting;
  if (!g.have_update) return po::proto::kInconclusive;
  if (po::lease::stale(g.last_update_ns, now)) return po::proto::kHeld;
  return g.last.state;
}

// The listener pid in /po_dir, or 0 when /po_dir is missing, untrusted or empty.
int published_listener() noexcept {
  int e = 0;
  po::qnx::ShmInfo in{};
  const po::proto::Dir* d = po::qnx::open_dir(false, e, &in);
  if (!d) {
    if (e == EPERM && in.owner != g.dir_warned_owner) {
      g.log.error("ALERT /po_dir is owned by uid %u mode %o, not root-only: no writer will be accepted", in.owner,
                  in.mode);
      g.dir_warned_owner = in.owner;
    }
    return 0;
  }
  const int pid = d->magic == po::proto::kDirMagic ? d->listener.pid.load(std::memory_order_acquire) : 0;
  po::qnx::close_dir(d);
  return pid;
}

// The sender's effective uid, or -1 when it cannot be read.
int caller_euid(resmgr_context_t* ctp) noexcept {
  _client_info info{};
  if (ConnectClientInfo(ctp->info.scoid, &info, 0) == -1) return -1;
  return static_cast<int>(info.cred.euid);
}

// True when the sender of a side request runs as root, or runs as the bridge's uid, is the
// process that wrote the key in /po_bkey (which only root and pullover can read), and sends
// that key. Both are needed: a process that later holds a dead bridge's pid number does not
// know its key, and a key copied out of a bridge is no use to any other process (nor to
// anyone once that bridge has died, until its pid number is reused).
bool side_caller_allowed(resmgr_context_t* ctp, const po::proto::SideRequest& r) noexcept {
  const int euid = caller_euid(ctp);
  if (euid == 0) return true;
  if (euid != static_cast<int>(po::proto::kUserUid) || !g.key) return false;
  std::int32_t pid = 0;
  std::uint8_t key[po::proto::kKeyLen];
  if (!po::proto::key_read(*g.key, pid, key)) return false;  // being rewritten: refused, retry
  unsigned char any = 0, diff = 0;
  for (std::size_t i = 0; i < po::proto::kKeyLen; ++i) {
    any |= key[i];
    diff |= key[i] ^ r.key[i];
  }
  return any != 0 && diff == 0 && pid != 0 && pid == ctp->info.pid;
}

// True when this PO_UPDATE may change the state. Binds the listener when the writer is the
// pid /po_dir names; never binds anything else.
bool accept_writer(int pid, std::int64_t now) noexcept {
  int listed = 0;
  if (g.bound_pid == 0) {
    listed = published_listener();
    if (listed > 0 && pid == listed) {
      g.bound_pid = pid;
      g.log.info("writer bound: listener pid=%d (matches /po_dir)", pid);
      return true;
    }
  } else if (pid == g.bound_pid) {
    return true;
  }
  ++g.refused;
  if (pid != g.refused_pid || now - g.refused_logged_ns >= 1'000'000'000) {
    if (g.bound_pid != 0) {
      g.log.error("refused PO_UPDATE from pid=%d: not the bound listener pid=%d; state unchanged, %llu refused so far",
                  pid, g.bound_pid, static_cast<unsigned long long>(g.refused));
    } else {
      g.log.error("refused PO_UPDATE from pid=%d: no trusted /po_dir names it (lists pid=%d); state unchanged, %llu "
                  "refused so far",
                  pid, listed, static_cast<unsigned long long>(g.refused));
    }
    g.refused_pid = pid;
    g.refused_logged_ns = now;
  }
  return false;
}

// Recompute the view; bump seq and since on every change a client must see.
void refresh(std::int64_t now) noexcept {
  const unsigned state = decide(now);
  StateView& v = g.view;
  const StateView before = v;
  if (state != g.published) {
    g.published = state;
    g.since_ns = now;
    g.log.info("state %s -> %s listener=%d", po::proto::pub_name(before.state), po::proto::pub_name(state),
               g.bound_pid);
    char ev[48];
    std::snprintf(ev, sizeof ev, "pullover %s", po::proto::pub_name(state));
    po::qnx::trace_event(po::proto::kTracePullover, ev);
  }
  v.state = static_cast<std::uint8_t>(state);
  v.since_ms = static_cast<std::uint64_t>(now - g.since_ns) / 1'000'000;
  const std::int64_t last_audio = g.last_audio_ns ? g.last_audio_ns : g.start_ns;
  v.age_ms = static_cast<std::uint64_t>(std::max<std::int64_t>(0, now - last_audio)) / 1'000'000;
  if (g.have_update) {
    v.pattern = g.last.pattern;
    v.ref = g.last.ref;
    v.ai = g.last.ai;
    v.source = g.last.source;
    v.refgate = g.last.refgate;
    v.mic_seq = g.last.mic_seq;
    v.pid_mic = g.last.mic_pid;
    v.pid_classifier = g.last.classifier_pid;
    v.pid_tunes = g.last.tunes_pid;
    v.blocks = g.last.blocks;
    v.late = g.last.late;
    v.dropped = g.last.dropped;
    v.hints = g.last.hints;
  }
  // The trend is shown only with a warning up; under any other published state it is unknown.
  const bool up = v.state == po::proto::kSiren || v.state == po::proto::kClearing;
  v.trend = g.have_update && up ? g.last.trend : static_cast<std::uint8_t>(po::proto::kTrendUnknown);
  v.pid_listener = g.bound_pid;
  if (v.state != before.state || v.trend != before.trend || v.pattern != before.pattern || v.ref != before.ref ||
      v.ai != before.ai || v.source != before.source || v.side != before.side || v.pid_mic != before.pid_mic ||
      v.pid_listener != before.pid_listener || v.pid_classifier != before.pid_classifier ||
      v.pid_tunes != before.pid_tunes || v.block_state != before.block_state) {
    ++v.seq;
  }
}

int io_read(resmgr_context_t* ctp, io_read_t* msg, RESMGR_OCB_T* ocb) {
  int status = iofunc_read_verify(ctp, msg, ocb, nullptr);
  if (status != EOK) return status;
  if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE) return ENOSYS;
  Pullover::Reader* mine = nullptr;
  for (auto& r : g.readers) {
    if (r.ocb == ocb) mine = &r;
  }
  if (ocb->offset == 0) {
    refresh(po::qnx::now_ns());
    for (auto& r : g.readers) {
      if (mine == nullptr && r.ocb == nullptr) mine = &r;
    }
    if (mine == nullptr) {
      mine = &g.readers[g.reader_next];
      g.reader_next = (g.reader_next + 1) % g.readers.size();
    }
    mine->ocb = ocb;
    const int len = po::statejson::format(mine->json, sizeof mine->json - 1, g.view, g.view.seq, g.qnx);
    mine->json[len] = '\n';
    mine->json[len + 1] = '\0';
  } else if (mine == nullptr) {
    _IO_SET_READ_NBYTES(ctp, 0);  // the text this reader started on is gone
    return _RESMGR_NPARTS(0);
  }
  const off_t len = static_cast<off_t>(std::strlen(mine->json));
  const std::size_t n = std::min<std::size_t>(len > ocb->offset ? len - ocb->offset : 0, msg->i.nbytes);
  _IO_SET_READ_NBYTES(ctp, n);
  if (n == 0) return _RESMGR_NPARTS(0);
  SETIOV(ctp->iov, mine->json + ocb->offset, n);
  ocb->offset += n;
  return _RESMGR_NPARTS(1);
}

// A closed open forgets its JSON text, so a later open at the same address starts clean.
int io_close_ocb(resmgr_context_t* ctp, void* reserved, RESMGR_OCB_T* ocb) {
  for (auto& r : g.readers) {
    if (r.ocb == ocb) r = {};
  }
  return iofunc_close_ocb_default(ctp, reserved, ocb);
}

int io_devctl(resmgr_context_t* ctp, io_devctl_t* msg, RESMGR_OCB_T* ocb) {
  int status = iofunc_devctl_default(ctp, msg, ocb);
  if (status != _RESMGR_DEFAULT) return status;
  void* data = _DEVCTL_DATA(msg->i);
  const unsigned dcmd = static_cast<unsigned>(msg->i.dcmd);
  const std::int64_t now = po::qnx::now_ns();
  std::size_t out = 0;
  if (dcmd == static_cast<unsigned>(DCMD_PO_UPDATE)) {
    // The device is group-writable for the bridge's side requests, so the uid rule for
    // updates is checked here: the warning-path uid or root, as well as the listener's pid.
    if (!(ocb->ioflag & _IO_FLAG_WR)) return EPERM;
    if (const int euid = caller_euid(ctp); euid != static_cast<int>(po::proto::kWarnUid) && euid != 0) return EPERM;
    if (const int e = po::qnx::check_devctl(ctp, msg, sizeof(StateUpdate), 0)) return e;
    StateUpdate u;
    std::memcpy(&u, data, sizeof u);
    if (u.magic != po::proto::kStateMagic || u.version != po::proto::kStateVersion) return EINVAL;
    // An unknown trend code reads as unknown; the trend never decides whether an update counts.
    if (u.trend > po::proto::kTrendSteady) u.trend = po::proto::kTrendUnknown;
    if (!accept_writer(ctp->info.pid, now)) return EPERM;
    static_assert(po::lease::kJudgedListening == po::proto::kListening && po::lease::kJudgedSiren == po::proto::kSiren &&
                  po::lease::kJudgedClearing == po::proto::kClearing);
    g.last_update_ns = po::lease::start(po::lease::anchors_to_block(u.from_block, u.state), u.last_block_ns, now);
    if (u.last_block_ns > g.last_audio_ns) g.last_audio_ns = u.last_block_ns;
    // A new listener still in warm-up keeps the last judged fields on show under RESTARTING.
    const bool warming_up_after_restart = g.restarting && u.state == po::proto::kInconclusive;
    if (!warming_up_after_restart) {
      g.last = u;
      g.have_update = true;
      if (g.restarting) {
        g.restarting = false;  // the new listener has judged: its state is live again
        g.log.info("listener pid=%d judging again", g.bound_pid);
      }
      if (u.from_block) g.view.block_state = u.state;
    }
    refresh(now);
  } else if (dcmd == static_cast<unsigned>(DCMD_PO_GET)) {
    if (const int e = po::qnx::check_devctl(ctp, msg, 0, sizeof g.view)) return e;
    refresh(now);
    std::memcpy(data, &g.view, sizeof g.view);
    out = sizeof g.view;
  } else if (dcmd == static_cast<unsigned>(DCMD_PO_SIDE)) {
    if (const int e = po::qnx::check_devctl(ctp, msg, sizeof(po::proto::SideRequest), sizeof(po::proto::SideRequest)))
      return e;
    // A side request needs a writable open, from the bridge (its pid is in /po_dir) or root.
    po::proto::SideRequest r;
    std::memcpy(&r, data, sizeof r);
    if (!(ocb->ioflag & _IO_FLAG_WR) || !side_caller_allowed(ctp, r)) return EPERM;
    std::memset(r.key, 0, sizeof r.key);  // never echoed back
    refresh(now);
    const bool active = g.view.state == po::proto::kSiren || g.view.state == po::proto::kClearing;
    const bool known = r.side <= 1;
    r.accepted = known && !active ? 1 : 0;
    std::snprintf(r.reason, sizeof r.reason, "%s",
                  !known   ? "side must be right or left"
                  : active ? "a warning is active; try again after it clears"
                           : "side updated");
    if (r.accepted) {
      if (g.view.side != r.side) ++g.view.seq;  // refresh() compares with the view as it is now
      g.view.side = r.side;
      refresh(now);
      g.log.info("side set to %s by pid=%d", r.side ? "left" : "right", ctp->info.pid);
    }
    std::memcpy(data, &r, sizeof r);
    out = sizeof r;
  } else {
    return ENOSYS;
  }
  std::memset(&msg->o, 0, sizeof msg->o);
  msg->o.nbytes = out;
  return _RESMGR_PTR(ctp, &msg->o, sizeof msg->o + out);
}

// procmgr: a process died. Only the bound listener's death matters.
int on_death(message_context_t* ctp, int, unsigned, void*) {
  const int pid = ctp->msg->pulse.value.sival_int;
  if (pid != 0 && pid == g.bound_pid) {
    const std::int64_t now = po::qnx::now_ns();
    g.log.info("listener pid=%d died: RESTARTING until a new listener has judged", pid);
    g.dead_listener = pid;
    g.bound_pid = 0;
    g.restarting = true;
    refresh(now);
  }
  return 0;
}

int on_tick(message_context_t*, int, unsigned, void*) {
  refresh(po::qnx::now_ns());
  return 0;
}

po::qnx::PulseTimer g_tick;

} // namespace

int main() {
  g.start_ns = g.since_ns = po::qnx::now_ns();
  const int prio = po::prio::pick(po::prio::kPullover);
  const int pe = po::qnx::set_fifo(prio);
  g.log.init("pullover");
  g.view.magic = po::proto::kStateMagic;
  g.view.version = po::proto::kStateVersion;
  g.view.state = g.view.block_state = po::proto::kInconclusive;
  g.view.ref = 2;  // NONE until the listener says otherwise
  g.view.ai = po::proto::kAiOffline;
  g.view.pid_pullover = getpid();
  std::snprintf(g.view.boot_id, sizeof g.view.boot_id, "%08x",
                static_cast<unsigned>((g.start_ns / 1000) ^ (getpid() * 2654435761u)));
  utsname u{};
  if (uname(&u) == 0) std::snprintf(g.qnx, sizeof g.qnx, "%.31s %.31s %.31s %.31s", u.sysname, u.nodename, u.release, u.machine);

  {
    int e = 0;  // the bridge's key; mapped read-only now and kept after the drop (we own it)
    g.key = po::qnx::open_key(false, false, po::proto::kStateUid, e);
    if (!g.key) g.log.error("/po_bkey not usable (errno=%d): side requests from the bridge will be refused", e);
  }
  // Fixed priority: every request is handled at pullover's own 68, so a low-priority reader
  // (the bridge at 35) never lowers the thread that holds the state (off under FLAT and
  // PULLOVER_NOFIXED, like the listener's channel).
  dispatch_t* dpp = po::qnx::make_dispatch(po::prio::fixed_channel() ? _NTO_CHF_FIXED_PRIORITY : 0u);
  if (!dpp) {
    g.log.error("make_dispatch errno=%d", errno);
    return 1;
  }
  resmgr_attr_t ra{};
  ra.nparts_max = 1;
  ra.msg_max_size = 2048;
  iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &g_connect, _RESMGR_IO_NFUNCS, &g_io);
  g_io.read = io_read;
  g_io.close_ocb = io_close_ocb;
  g_io.devctl = io_devctl;
  // Writable by the warning-path uid (state updates, accepted only from the bound listener)
  // and by group 1000 (the bridge's side requests, accepted only from the bridge's pid).
  // Everyone may read.
  iofunc_attr_init(&g_attr, S_IFNAM | 0664, nullptr, nullptr);
  g_attr.uid = po::proto::kWarnUid;
  g_attr.gid = po::proto::kUserUid;
  if (resmgr_attach(dpp, &ra, "/dev/pullover", _FTYPE_ANY, 0, &g_connect, &g_io, &g_attr) == -1) {
    g.log.error("resmgr_attach /dev/pullover errno=%d (needs root at start)", errno);
    return 1;
  }
  if (pulse_attach(dpp, 0, po::proto::kPulseDeath, on_death, nullptr) == -1) {
    g.log.error("pulse_attach errno=%d", errno);
    return 1;
  }
  const int self = message_connect(dpp, MSG_FLAG_SIDE_CHANNEL);
  const int we = po::qnx::watch_deaths(self, po::proto::kPulseDeath, prio);
  if (we != 0) {
    g.log.error("procmgr death watch errno=%d", we);
    return 1;
  }
  if (pulse_attach(dpp, 0, po::proto::kPulseTick, on_tick, nullptr) == -1 ||
      g_tick.arm(self, po::proto::kPulseTick, prio, po::core::kBlockPeriodNs) != 0) {
    g.log.error("tick timer errno=%d", errno);
    return 1;
  }
  // With a fixed-priority channel pullover never runs above its own priority; on a plain
  // channel (FLAT, flag-only) inheritance can raise it to the listener's.
  const int dr = po::qnx::drop_privileges(po::proto::kStateUid, dpp, "/dev/pullover_probe", g.log,
                                             po::prio::fixed_channel() ? prio
                                                                       : std::max(prio, po::prio::pick(po::prio::kListener)));
  g.log.info("pullover pid=%d prio=%d set_fifo=%d uid=%d drop=%d boot_id=%s", getpid(), prio, pe, getuid(), dr,
             g.view.boot_id);
  if (dr != 0) return 1;
  dispatch_context_t* ctp = dispatch_context_alloc(dpp);
  for (;;) {
    ctp = dispatch_block(ctp);
    if (!ctp) break;
    dispatch_handler(ctp);
  }
  return 1;
}
