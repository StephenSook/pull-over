// classifier (priority 20, uid 1000): Pull Over's AI helper. It may lower a threshold; it
// never decides.
//
// Every 64 ms tick it reads new blocks from the microphone ring (/po_mic, read-only),
// computes the log-mel front end (two frames per block, ml/frontend.md) and, every 8
// frames (0.256 s), runs the int8 SirenNet (ml/export/pullover_model.h) on the last 32
// frames (1.056 s). The model's own evaluation steps 16 frames (ml/DATA-CARD.md); the
// process steps 8 so a hint can arrive within the hit window (docs/lanes/po-ml.md). The inference is src/classifier/sirennet.hpp: no allocation, the same
// code the known-answer test runs (tests/target/po_kat.cpp).
//
// When a window's margin is above the model threshold it sends the listener a hint
// (kMsgHint with the newest block of the window), at most one per 250 ms. The listener
// accepts hints only from the connection that said hello, drops stale ones, and uses a
// hint only while its own DSP sees a siren candidate on the residual, and only to raise
// sooner (core::step). Nothing else the classifier can send changes the state.
//
// The listener's channel has _NTO_CHF_DISCONNECT, so when this process dies the listener
// shows AI OFFLINE and keeps warning on its own. Every call into the listener is bounded.
// Our own channel has _NTO_CHF_COID_DISCONNECT, so when the listener dies we hear it at once
// and reconnect to its next instance, not only after a hint failed to arrive.
//
// Starts as root to set its priority and to publish its pid in /po_dir (the listener
// accepts hello only from that pid), unmaps /po_dir, then becomes uid 1000 and locks its
// abilities.
#include "classifier/sirennet.hpp"
#include "common/priorities.h"
#include "common/proto.h"
#include "core/audio.hpp"
#include "core/tuning.hpp"
#include "qnx/qnx.hpp"

#include <cerrno>
#include <cstdlib>
#include <cstring>
#include <sys/neutrino.h>
#include <unistd.h>

namespace {

namespace proto = po::proto;
namespace pc = po::classifier;
namespace nm = pullover::model;
using po::core::Block;
using po::core::kBlockPeriodNs;

constexpr unsigned kUserUid = 1000;                      // proto.h: classifier runs as user 1000
constexpr std::int64_t kCallBoundNs = 20'000'000;        // one hint or hello to the listener
constexpr std::int64_t kOpenBoundNs = 250'000'000;       // name_open of the listener
constexpr std::int64_t kRetryNs = 500'000'000;           // after the listener was not there
constexpr std::int64_t kHintMinGapNs = 250'000'000;      // rate cap, the same as the listener's
constexpr std::size_t kWindowHopFrames = 8;              // a window every 4 blocks (256 ms), the hint rate cap
// A block stamped this long after the one before it came after an input outage (the gap at
// which core::step() says NO SOUND). Stamps are whole block periods, so nothing else does this.
constexpr std::int64_t kOutageNs = po::core::tuning::kNoBlockPeriods * kBlockPeriodNs;
constexpr std::size_t kFrames = static_cast<std::size_t>(nm::kFrames);
constexpr std::size_t kHalf = po::core::kBlockSamples / 2;
static_assert(po::core::kBlockSamples == static_cast<std::size_t>(pc::fe::kFft));
static_assert(kHalf == static_cast<std::size_t>(pc::fe::kHop));

struct State {
  po::qnx::Log log;
  po::qnx::Channel ch;
  po::qnx::PulseTimer tick;
  const proto::Ring* mic = nullptr;
  bool mic_warned = false;
  std::uint64_t next_seq = 0;  // next block to read; 0 before the first look at the ring
  std::uint32_t epoch = 0;
  std::int64_t last_stamp = 0;  // of the newest block read
  // front end: the last half block, and the last 32 log-mel frames (circular)
  bool have_tail = false;
  std::int16_t tail[kHalf]{};
  std::int16_t joined[2 * kHalf]{};
  pc::FrontEnd fe;
  pc::LogMelFrame frames[kFrames]{};
  const pc::LogMelFrame* order[kFrames]{};
  std::size_t frames_seen = 0;  // since the last reset
  std::size_t since_window = 0;
  pc::Net net;
  pc::Input input{};
  pc::Logits logits{};
  int last_siren = -1;
  bool trace = false;  // PO_CLASSIFIER_TRACE=1 (tests): log every window, not only a changed answer
  // listener connection
  int coid = -1;
  bool told_absent = false;
  std::int64_t retry_at = 0;
  std::int64_t last_hint = 0;
  std::uint32_t gen = 0;  // our generation in /po_dir; sent in hello
  std::uint64_t windows = 0, sirens = 0, hints = 0, gaps = 0;
} g;

void reset_frontend() noexcept {
  g.have_tail = false;
  g.frames_seen = 0;
  g.since_window = 0;
}

// Bounded MsgSend of one HintMsg. 0, or the errno.
int send(const proto::HintMsg& m) noexcept {
  po::qnx::bound_next_call(kCallBoundNs);
  if (MsgSend(g.coid, &m, sizeof m, nullptr, 0) == -1) return errno;
  return 0;
}

void disconnect(std::int64_t now) noexcept {
  if (g.coid != -1) ConnectDetach(g.coid);
  g.coid = -1;
  g.retry_at = now + kRetryNs;
}

void connect(std::int64_t now) noexcept {
  if (g.coid != -1 || now < g.retry_at) return;
  g.coid = po::qnx::open_name_bounded(proto::kListenerName, kOpenBoundNs);
  if (g.coid == -1) {
    if (!g.told_absent) g.log.info("listener not reachable (errno=%d): retrying every 500 ms", errno);
    g.told_absent = true;
    g.retry_at = now + kRetryNs;
    return;
  }
  const proto::HintMsg hello{proto::kMsgHello, 0, 0, g.gen, 0, 0};
  const int e = send(hello);
  if (e != 0) {
    g.log.info("listener refused hello errno=%d", e);
    disconnect(now);
    return;
  }
  g.told_absent = false;
  g.log.info("connected to the listener: hints on");
}

void hint(std::uint64_t seq, int margin, std::int64_t now) noexcept {
  if (g.coid == -1 || now - g.last_hint < kHintMinGapNs) return;
  const proto::HintMsg m{proto::kMsgHint, 1, margin, seq, g.epoch, 0};
  const int e = send(m);
  if (e == 0) {
    g.last_hint = now;
    ++g.hints;
  } else if (e == ETIMEDOUT) {
    g.log.info("listener did not answer a hint in time");
  } else {
    g.log.info("listener gone (errno=%d): reconnecting", e);
    disconnect(now);
  }
}

void judge(std::uint64_t seq) noexcept {
  for (std::size_t k = 0; k < kFrames; ++k) g.order[k] = &g.frames[(g.frames_seen - kFrames + k) % kFrames];
  pc::quantize(g.order, g.input);
  g.net.forward(g.input, g.logits);
  const int margin = pc::Net::margin(g.logits);
  const bool siren = pc::Net::siren(g.logits);
  ++g.windows;
  if (siren) ++g.sirens;
  if (g.trace || int{siren} != g.last_siren) {
    g.log.info("window seq=%llu logits=%d,%d margin=%d siren=%d (windows=%llu sirens=%llu hints=%llu)",
               static_cast<unsigned long long>(seq), g.logits[0], g.logits[1], margin, siren,
               static_cast<unsigned long long>(g.windows), static_cast<unsigned long long>(g.sirens),
               static_cast<unsigned long long>(g.hints));
    g.last_siren = siren;
  }
  if (siren) hint(seq, margin, po::qnx::now_ns());
}

void push_frame(const std::int16_t* pcm) noexcept {
  g.fe.frame(pcm, g.frames[g.frames_seen % kFrames]);
  ++g.frames_seen;
  ++g.since_window;
}

// Frame i covers samples [512 i, 512 i + 1024). A block of 1024 completes two frames: the
// one that starts half a block earlier and the one that starts with it.
void on_block(const Block& b) noexcept {
  if (g.have_tail) {
    std::memcpy(g.joined, g.tail, sizeof g.tail);
    std::memcpy(g.joined + kHalf, b.samples, kHalf * sizeof(std::int16_t));
    push_frame(g.joined);
  }
  push_frame(b.samples);
  std::memcpy(g.tail, b.samples + kHalf, sizeof g.tail);
  g.have_tail = true;
  if (g.frames_seen >= kFrames && g.since_window >= kWindowHopFrames) {
    g.since_window = 0;
    judge(b.seq);
  }
}

void drain() noexcept {
  int e = 0;
  po::qnx::ShmInfo in{};
  if (!g.mic) {
    g.mic = po::qnx::open_ring(proto::kMicRing, e, &in);
    if (!g.mic && e == EPERM && !g.mic_warned) {
      g.log.error("ALERT %s is owned by uid %u mode %o, not root 0644: refused", proto::kMicRing, in.owner, in.mode);
      g.mic_warned = true;
    }
    if (!g.mic) return;
  }
  const std::uint64_t next = g.mic->h.next.load(std::memory_order_acquire);
  if (next == 0) return;
  if (g.next_seq == 0 || next < g.next_seq) {
    g.next_seq = next;  // start with the next new block, never audio from before we looked
    reset_frontend();
    return;
  }
  if (next - g.next_seq > proto::kRingSlots - 4) {  // fell too far behind: the ring moved on
    ++g.gaps;
    g.next_seq = next - 4;
    reset_frontend();
  }
  static Block b;  // static: off the stack and out of the heap
  for (; g.next_seq < next; ++g.next_seq) {
    std::uint32_t epoch = 0, source = 0;
    if (!proto::ring_read(*g.mic, g.next_seq, b, &epoch, &source)) {
      ++g.gaps;
      reset_frontend();
      continue;
    }
    if (epoch != g.epoch) {  // the microphone switched source: a new stream
      g.epoch = epoch;
      reset_frontend();
    }
    // Sound from before an outage must not share a window with sound from after it.
    if (b.stamp_ns - g.last_stamp >= kOutageNs) reset_frontend();
    g.last_stamp = b.stamp_ns;
    on_block(b);
  }
}

} // namespace

int main() {
  const int prio = po::prio::pick(po::prio::kClassifier);
  const int pe = po::qnx::set_fifo(prio);
  g.log.init("classifier");
  const char* trace = std::getenv("PO_CLASSIFIER_TRACE");
  g.trace = trace && std::strcmp(trace, "1") == 0;
  const int ce = po::qnx::make_channel(g.ch, _NTO_CHF_COID_DISCONNECT, nullptr);
  if (ce != 0) {
    g.log.error("channel errno=%d", ce);
    return 1;
  }
  {
    // Publish our pid while root, then unmap: after the drop this process can write nothing
    // in /po_dir (it holds the listener's entry too, which pullover trusts).
    int e = 0;
    po::qnx::ShmInfo in{};
    proto::Dir* dir = po::qnx::open_dir(true, e, &in);
    if (!dir) {
      if (e == EPERM) {
        g.log.error("ALERT %s is owned by uid %u mode %o, not root 0644: refused", proto::kDir, in.owner, in.mode);
      } else {
        g.log.error("open_dir errno=%d (must start as root)", e);
      }
      return 1;
    }
    g.gen = proto::slot_publish(dir->classifier, getpid());
    po::qnx::close_dir(dir);
  }
  const int dr = po::qnx::drop_privileges(kUserUid, nullptr, "/dev/classifier_probe", g.log);
  if (dr != 0) {
    g.log.error("privilege drop failed rc=%d", dr);
    return 1;
  }
  g.log.info("classifier pid=%d prio=%d set_fifo=%d uid=%d model=%s threshold=%d", getpid(), prio, pe, getuid(),
             nm::kModelId, nm::kSirenMarginThreshold);
  const int te = g.tick.arm(g.ch.self_coid, proto::kPulseTick, prio, kBlockPeriodNs);
  if (te != 0) {
    g.log.error("tick timer errno=%d", te);
    return 1;
  }
  for (;;) {
    _pulse p{};
    const rcvid_t rcvid = MsgReceive(g.ch.chid, &p, sizeof p, nullptr);  // 64-bit in QNX 8
    if (rcvid == -1) continue;
    if (rcvid != 0) {  // nobody else should reach this private channel
      MsgError(rcvid, ENOSYS);
      continue;
    }
    // The pulse names a connection by number, and it can come after that number went to a new,
    // live connection (ChannelCreate()'s documentation), so ask whether the one we hold is dead.
    if (p.code == _PULSE_CODE_COIDDEATH && p.value.sival_int == g.coid && g.coid != -1 &&
        ConnectServerInfo(0, g.coid, nullptr) != g.coid) {
      g.log.info("listener gone: reconnecting");
      disconnect(po::qnx::now_ns());
      continue;
    }
    if (p.code != proto::kPulseTick) continue;
    connect(po::qnx::now_ns());
    drain();
  }
}
