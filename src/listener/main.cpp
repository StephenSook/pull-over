// listener (priority 69): decides the warning from every 64 ms block.
//
// Its channel is created with _NTO_CHF_FIXED_PRIORITY, so a message or pulse from a
// low-priority sender (the classifier at 20) is handled at the listener's own 69 and can
// never drag the decision down to the sender's level (docs/PRIORITIES.md). The channel
// also has _NTO_CHF_DISCONNECT (we learn when the classifier goes away: AI OFFLINE) and
// no _NTO_CHF_UNBLOCK: with that flag the kernel keeps a REPLY-blocked client (the classifier,
// whose call has a 20 ms bound) blocked and sends us a pulse instead, and a stopped listener
// would hold it. Without it the kernel releases the client when its bound passes; that is
// safe here because the listener receives on one thread and replies to each message before
// it receives the next (src/qnx/qnx.hpp, make_dispatch).
//
// Per block: the merged core runs the siren detector on the raw microphone and, when the
// stereo's reference ring is present, on the NLMS residual (the music's own sound removed).
// Then core::step() moves the alert state, and the result goes to pullover.
//
// Its own 64 ms tick: picks up any block whose pulse was missed, runs the core's no-input
// timeout (NO_SOUND after 3 periods with no block), and, when no block was judged in the
// last period, sends pullover the current state as a heartbeat (pullover shows HELD when
// these stop).
//
// Every call into pullover (priority 68) is bounded: the update, the open and the close.
// If pullover does not answer, the listener keeps judging and retries after a short pause,
// so a stopped pullover can never hold the warning path.
//
// REFGATE=0 turns the residual gate off (detection on the raw microphone only).
// PO_TREND=1 runs the trend and publishes every word (a measurement run); PO_TREND=0 runs none
// (every update says unknown); unset, it runs only if core::tuning lets a word be shown, and
// publishes only those words (core::publishable). The trend reads each block's features and
// the state step() already chose; nothing step() reads comes from it.
//
// Starts as root: opens the root-owned /po_dir for writing, then drops to the warning-path uid.
#include "common/priorities.h"
#include "common/proto.h"
#include "common/refwin.h"
#include "core/nlms.hpp"
#include "core/state.hpp"
#include "core/trend.hpp"
#include "qnx/qnx.hpp"

#include <cerrno>
#include <csignal>
#include <cstdlib>
#include <cstring>
#include <devctl.h>
#include <fcntl.h>
#include <optional>
#include <sys/neutrino.h>
#include <unistd.h>

namespace {

using po::core::Block;
using po::core::kBlockPeriodNs;
namespace proto = po::proto;

// The listener reads the stereo's output 128 ms back (its output buffering); the NLMS
// filter (16 ms of taps) finds the remaining acoustic delay. When the song reaches the mic
// later than that (played through the air from another device), the gate's DelayFinder
// finds the offset and feeds the filter the reference that much later (core/nlms.hpp).
constexpr std::int64_t kRefDelayNs = 2 * kBlockPeriodNs;
constexpr std::int64_t kHintHoldNs = 1'100'000'000;  // a hint covers about two classifier windows
constexpr std::int64_t kHintMinGapNs = 250'000'000;  // rate cap: at most four hints a second
// A hint describes one classifier window (32 frames, about 16 blocks). Once its newest block
// is more than that far behind the newest block we judged, it no longer describes now.
constexpr std::uint64_t kHintMaxLagBlocks = 16;
constexpr std::int64_t kLateNs = 2 * kBlockPeriodNs;
// A block older than this when the listener reaches it (the listener was stopped or
// starved) is not judged: old audio must not decide the current warning. It still counts as
// late (PREREG: handled more than 2 block periods after its stamp); it is not a dropped
// block (PREREG: a gap in the sequence numbers).
constexpr std::int64_t kStaleNs = 4 * kBlockPeriodNs;
constexpr std::int64_t kCallBoundNs = 20'000'000;       // one update to pullover
constexpr std::int64_t kRetryAfterNs = 250'000'000;     // pause after pullover did not answer

static_assert(static_cast<unsigned>(po::core::Trend::UNKNOWN) == proto::kTrendUnknown &&
              static_cast<unsigned>(po::core::Trend::CLOSER) == proto::kTrendCloser &&
              static_cast<unsigned>(po::core::Trend::PASSING) == proto::kTrendPassing &&
              static_cast<unsigned>(po::core::Trend::STEADY) == proto::kTrendSteady);

struct Listener {
  po::qnx::Log log;
  po::qnx::Channel ch;
  const proto::Ring* mic = nullptr;
  const proto::Ring* ref = nullptr;
  std::int64_t next_ref_try = 0;
  bool mic_warned = false;
  bool ref_warned = false;
  bool refgate = true;
  bool ai_enabled = true;
  std::optional<po::core::ResidualGate> gate;
  bool gate_with_ref = false;
  std::int32_t gate_writer = 0;   // the stereo writer the gate's song measure belongs to
  std::size_t logged_offset = 0;  // the gate's reference offset last logged, in samples
  po::core::AlertMemory alert;
  bool trend_enabled = false;
  bool trend_all_words = false;
  po::core::TrendEstimator trend;
  po::core::Trend trend_now = po::core::Trend::UNKNOWN;
  std::uint64_t last_seq = 0;
  std::uint32_t epoch = 0;
  std::uint32_t source = proto::kSrcNone;
  po::core::GateResult last;
  std::int64_t last_block_ns = 0;
  int pullover_fd = -1;
  std::int64_t publish_after = 0;  // back-off after pullover did not answer
  bool pullover_silent = false;
  std::uint64_t publish_timeouts = 0;
  std::int64_t last_judged_ns = 0;
  po::qnx::PulseTimer tick;
  // classifier
  int ai_scoid = -1;
  int ai_pid = 0;
  bool ai_seen = false;
  proto::Dir* dir = nullptr;        // root-owned; classifier.pid names the one we accept
  int refused_hello_pid = 0;
  std::int64_t refused_hello_logged = 0;
  std::int32_t pending_dead = 0;  // a death report for the classifier not yet confirmed
  int pending_ticks = 0;
  std::int64_t hint_until = 0;
  std::int64_t last_hint = 0;
  // counters (PREREG definitions: late = judged more than two block periods after its stamp)
  std::uint64_t blocks = 0, late = 0, dropped = 0, hints = 0, stale = 0;
  // Numbers the block lines this listener logs (state changes and trend changes), so a reader
  // of the log can prove no line was lost (tests/target/trend.py).
  std::uint64_t block_lines = 0;
  std::int32_t ref_dead_pid = 0;  // the stereo writer procmgr reported dead (and it is gone)
  std::int32_t pending_stereo = 0;  // a death report for the stereo not yet confirmed
  int pending_stereo_ticks = 0;
  std::int64_t stale_logged = 0;
};
Listener g;

void pullover_not_answering(std::int64_t now) noexcept {
  ++g.publish_timeouts;
  g.publish_after = now + kRetryAfterNs;
  if (!g.pullover_silent) {
    g.pullover_silent = true;
    g.log.error("pullover is not answering: still judging every block, retrying every %lld ms",
                static_cast<long long>(kRetryAfterNs / 1'000'000));
  }
}

void publish(bool from_block, std::int64_t now) noexcept {
  if (now < g.publish_after) return;
  if (g.pullover_fd == -1) {
    g.pullover_fd = po::qnx::open_bounded("/dev/pullover", O_WRONLY, kCallBoundNs);
    if (g.pullover_fd == -1) {
      if (errno == ETIMEDOUT) pullover_not_answering(now);
      return;
    }
    g.log.info("connected to /dev/pullover");
  }
  proto::StateUpdate u{};
  u.magic = proto::kStateMagic;
  u.version = proto::kStateVersion;
  u.state = static_cast<std::uint8_t>(g.alert.state);
  u.pattern = static_cast<std::uint8_t>(g.last.features.pattern);
  u.ref = static_cast<std::uint8_t>(g.last.ref);
  u.ai = !g.ai_enabled ? proto::kAiOff : g.ai_scoid != -1 ? proto::kAiOn : proto::kAiOffline;
  u.source = static_cast<std::uint8_t>(g.source);
  u.refgate = g.refgate;
  u.from_block = from_block;
  u.trend = static_cast<std::uint8_t>(po::core::publishable(g.trend_now, g.trend_all_words));
  u.mic_seq = g.last_seq;
  u.last_block_ns = g.last_block_ns;
  u.age_ms = g.alert.age_ms;
  u.mic_pid = g.mic ? g.mic->h.writer_pid.load(std::memory_order_relaxed) : 0;
  u.classifier_pid = g.ai_scoid != -1 ? g.ai_pid : 0;
  u.tunes_pid = g.ref && g.last.ref == po::core::RefStatus::OK ? g.ref->h.writer_pid.load(std::memory_order_relaxed) : 0;
  u.blocks = g.blocks;
  u.late = g.late;
  u.dropped = g.dropped;
  u.hints = g.hints;
  u.score = static_cast<float>(g.last.features.score);
  if (po::qnx::bound_next_call(kCallBoundNs) != 0) {  // no time limit, no call: a stopped pullover would hold us
    pullover_not_answering(now);
    return;
  }
  const int e = devctl(g.pullover_fd, DCMD_PO_UPDATE, &u, sizeof u, nullptr);
  if (e == ETIMEDOUT) {
    pullover_not_answering(now);  // keep the connection: pullover may only be stopped
    return;
  }
  if (g.pullover_silent && e == EOK) {
    g.pullover_silent = false;
    g.log.info("pullover answering again after %llu unanswered updates",
               static_cast<unsigned long long>(g.publish_timeouts));
  }
  if (e != EOK) {
    g.log.error("update to pullover failed rc=%d", e);
    po::qnx::close_bounded(g.pullover_fd, kCallBoundNs);
    g.pullover_fd = -1;
    g.publish_after = now + kRetryAfterNs;
  }
}

// An untrusted ring (not root-owned, or writable by others) is never read: one ALERT, then
// the listener behaves as if the ring were absent.
void alert_untrusted(const char* name, int e, const po::qnx::ShmInfo& in, bool& warned) noexcept {
  if (e == EPERM && !warned) {
    g.log.error("ALERT %s is owned by uid %u mode %o, not root-only: not reading it", name, in.owner, in.mode);
    warned = true;
  }
}

void ensure_rings(std::int64_t now) noexcept {
  int e = 0;
  po::qnx::ShmInfo in{};
  if (!g.mic) {
    g.mic = po::qnx::open_ring(proto::kMicRing, e, &in);
    alert_untrusted(proto::kMicRing, e, in, g.mic_warned);
  }
  if (!g.ref && now >= g.next_ref_try) {
    g.ref = po::qnx::open_ring(proto::kRefRing, e, &in);
    g.next_ref_try = now + 1'000'000'000;
    alert_untrusted(proto::kRefRing, e, in, g.ref_warned);
    if (g.ref) g.log.info("stereo reference ring found (tunes pid=%d)", g.ref->h.writer_pid.load());
  }
}

// The duck: while the warning is up the stereo turns down. tunes reads this flag every tick.
void set_duck() noexcept {
  if (!g.dir) return;
  const bool up = g.alert.state == po::core::AlertState::SIREN || g.alert.state == po::core::AlertState::CLEARING;
  g.dir->duck.store(up ? 1u : 0u, std::memory_order_release);
}

void judge(const Block& b, std::uint32_t source) noexcept {
  const std::int64_t now0 = po::qnx::now_ns();
  ensure_rings(now0);
  // The stereo is present only while its ring has a writer (po_shm_init clears the writer at
  // boot, so an empty or stale ring never counts).
  const std::int32_t ref_writer = g.ref != nullptr ? g.ref->h.writer_pid.load(std::memory_order_relaxed) : 0;
  const bool want_ref = g.refgate && ref_writer != 0;
  // A different stereo writer, or one procmgr reported dead, is a new song for the gate's
  // measure of the song removed (the ring and the gate's delay are kept across writers).
  const std::int32_t writer_now = ref_writer == g.ref_dead_pid ? 0 : ref_writer;
  if (g.gate && writer_now != g.gate_writer) {
    g.gate->restart_song();
  }
  g.gate_writer = writer_now;
  if (!g.gate || want_ref != g.gate_with_ref) {
    g.gate.emplace(want_ref);
    g.gate_with_ref = want_ref;
    g.logged_offset = 0;
  }
  static Block ref;  // static: keeps the 2 KiB block off the stack and out of the heap
  const Block* pref = nullptr;
  // A writer procmgr reported dead gives no reference: the gate then reports LOST and
  // detection runs on the raw microphone (fails toward the alert).
  if (want_ref && ref_writer != g.ref_dead_pid && po::refwin::window(*g.ref, b.stamp_ns - kRefDelayNs, ref.samples)) {
    ref.seq = b.seq;
    ref.stamp_ns = b.stamp_ns;
    pref = &ref;
  }
  g.last = g.gate->process(b, pref);
  if (g.gate->bulk_delay() != g.logged_offset) {
    // A count of samples and blocks of the input, not a time.
    g.logged_offset = g.gate->bulk_delay();
    g.log.info("reference offset now %zu samples (%zu blocks + %zu samples) beyond the default", g.logged_offset,
               g.logged_offset / po::core::kBlockSamples, g.logged_offset % po::core::kBlockSamples);
  }
  // The gate allows two missed reference blocks before LOST; a writer known dead gets no grace,
  // and its blocks are judged at once on the raw microphone (never skipped as late).
  if (want_ref && ref_writer == g.ref_dead_pid) {
    g.last.ref = po::core::RefStatus::LOST;
    g.last.judged = true;
  }
  const std::int64_t now = po::qnx::now_ns();
  const bool hint = g.ai_enabled && g.hint_until > now;
  const auto prior = g.alert.state;
  po::core::AlertInput input{g.last.features.candidate, g.last.candidate_from_cabin, hint, g.last.judged,
                             g.last.removing};
#ifdef PO_TREND_LEAK_MUTANT
  // A planted defect for the trend's safety test, never in a shipped build: a passing siren
  // stops counting, so the trend leaks into the warning. tests/target/trend.py's safety check
  // must find it, and each suppressed candidate is logged so a difference can be traced to it.
  if (g.trend_now == po::core::Trend::PASSING && input.candidate) {
    input.candidate = false;
    g.log.info("seq=%llu mutant=suppressed line=%llu", static_cast<unsigned long long>(b.seq),
               static_cast<unsigned long long>(++g.block_lines));
  }
#endif
  g.alert = po::core::step(g.alert, &b, now, input);
  // After step(): the trend only reads the state it chose.
  const auto prior_trend = g.trend_now;
  if (g.trend_enabled) g.trend_now = g.trend.update(b.seq, g.last.features, g.alert.state);
  if (g.alert.state != prior) {
    char ev[48];
    std::snprintf(ev, sizeof ev, "listener %s", po::core::name(g.alert.state));
    po::qnx::trace_event(po::proto::kTraceListener, ev);
  }
  set_duck();
  g.source = source;
  g.last_block_ns = b.stamp_ns;
  g.last_judged_ns = now;
  ++g.blocks;
  if (now - b.stamp_ns > kLateNs) ++g.late;
  if (g.alert.state != prior) {
    g.log.info("seq=%llu %s -> %s score=%.3f pattern=%s ref=%s hint=%d source=%s line=%llu",
               static_cast<unsigned long long>(b.seq), po::core::name(prior), po::core::name(g.alert.state),
               g.last.features.score, po::core::name(g.last.features.pattern), po::core::name(g.last.ref), hint,
               proto::source_name(source), static_cast<unsigned long long>(++g.block_lines));
  }
  publish(true, now);
  // The trend's log line only after the block's warning state is published.
  if (g.trend_now != prior_trend) {
    g.log.info("seq=%llu trend=%s line=%llu", static_cast<unsigned long long>(b.seq), po::core::name(g.trend_now),
               static_cast<unsigned long long>(++g.block_lines));
  }
}

void drain() noexcept {
  ensure_rings(po::qnx::now_ns());
  if (!g.mic) return;
  const std::uint64_t next = g.mic->h.next.load(std::memory_order_acquire);
  if (next == 0) return;
  if (g.last_seq == 0) {
    // First look at the ring (a fresh start or a restart): start with the next new block.
    // Judging the newest block already there would judge audio from before we started.
    g.last_seq = next - 1;
    return;
  }
  std::uint64_t seq = g.last_seq + 1;
  if (next - seq > proto::kRingSlots - 4) {  // fell too far behind: the ring has moved on
    g.dropped += next - 4 - seq;
    seq = next - 4;
  }
  static Block b;
  for (; seq < next; ++seq) {
    std::uint32_t epoch = 0, source = 0;
    if (!proto::ring_read(*g.mic, seq, b, &epoch, &source)) {
      ++g.dropped;
      continue;
    }
    if (epoch != g.epoch) {
      // The microphone switched source: a new audio stream. Fresh detectors and state.
      g.epoch = epoch;
      g.gate.reset();
      g.alert = po::core::AlertMemory{};
      g.trend.reset();
      g.trend_now = po::core::Trend::UNKNOWN;
      g.hint_until = 0;  // a hint about the old stream must not speed up a warning on the new one
    }
    g.last_seq = seq;
    const std::int64_t now = po::qnx::now_ns();
    if (now - b.stamp_ns > kStaleNs) {
      ++g.late;
      ++g.stale;
      if (now - g.stale_logged >= 1'000'000'000) {
        g.log.error("seq=%llu not judged: older than %lld ms when reached (%llu so far)",
                    static_cast<unsigned long long>(seq), static_cast<long long>(kStaleNs / 1'000'000),
                    static_cast<unsigned long long>(g.stale));
        g.stale_logged = now;
      }
      continue;
    }
    judge(b, source);
  }
}

// Every block period: catch up on the ring, then, if no block was judged in the last
// period, run the no-input timeout and send the state as a heartbeat.
// A death pulse alone does not clear the classifier's slot: a uid-1001 or root process can
// send one (other uids are refused by the kernel, spike S0). The pid must really be gone.
// A process that has died but is not yet reaped still exists, so an unconfirmed report is
// re-checked every tick for about 2 s, then dropped with the slot kept.
bool pid_gone(std::int32_t pid) noexcept { return kill(pid, 0) == -1 && errno == ESRCH; }

void classifier_death_report(std::int32_t pid) noexcept {
  if (!g.dir || pid <= 0 || g.dir->classifier.pid.load(std::memory_order_acquire) != pid) return;
  if (pid_gone(pid)) {
    if (proto::slot_clear_if(g.dir->classifier, pid)) g.log.info("classifier pid=%d died: its /po_dir entry is cleared", pid);
    g.pending_dead = 0;
    return;
  }
  g.pending_dead = pid;
  g.pending_ticks = 32;
}

void recheck_pending_death() noexcept {
  if (g.pending_dead == 0) return;
  if (pid_gone(g.pending_dead)) {
    classifier_death_report(g.pending_dead);
  } else if (--g.pending_ticks <= 0) {
    g.log.info("death report for classifier pid=%d not confirmed (still running): its entry is kept", g.pending_dead);
    g.pending_dead = 0;
  }
}

// procmgr reports a death; if it is the stereo's (the reference ring's writer) and that pid
// is really gone, the reference is LOST at once, not when the next block shows it. As for
// the classifier, a report alone is not trusted (Codex round 3): a uid-1001 or root process
// can send one naming the live stereo, and taking it would throw away a good reference that
// lets the residual find a siren under the music. An unconfirmed report is re-checked every
// tick for about 2 s, then dropped.
void stereo_death_report(std::int32_t pid) noexcept {
  if (pid <= 0 || !g.ref || g.ref->h.writer_pid.load(std::memory_order_relaxed) != pid) return;
  if (!pid_gone(pid)) {
    g.pending_stereo = pid;
    g.pending_stereo_ticks = 32;
    return;
  }
  g.pending_stereo = 0;
  g.ref_dead_pid = pid;
  g.last.ref = po::core::RefStatus::LOST;
  g.log.info("stereo (tunes) pid=%d died: reference LOST, detection continues on the raw microphone", pid);
  publish(false, po::qnx::now_ns());
}

void recheck_pending_stereo() noexcept {
  if (g.pending_stereo == 0) return;
  if (pid_gone(g.pending_stereo)) {
    stereo_death_report(g.pending_stereo);
  } else if (--g.pending_stereo_ticks <= 0) {
    g.log.info("death report for the stereo pid=%d not confirmed (still running): reference kept", g.pending_stereo);
    g.pending_stereo = 0;
  }
}

void on_tick() noexcept {
  recheck_pending_death();
  recheck_pending_stereo();
  drain();
  const std::int64_t now = po::qnx::now_ns();
  if (now - g.last_judged_ns < kBlockPeriodNs) return;
  const auto prior = g.alert.state;
  g.alert = po::core::step(g.alert, nullptr, now);
  // No block for so long that the state is NO SOUND: nothing is arriving, so the label is
  // NONE, not the last block's.
  if (g.alert.state == po::core::AlertState::NO_SOUND) g.source = proto::kSrcNone;
  // A timer step that leaves the warning also ends the trend (no block, so nothing is read).
  if (g.alert.state != po::core::AlertState::SIREN && g.alert.state != po::core::AlertState::CLEARING) {
    g.trend_now = g.trend.update(g.last_seq, po::core::SirenFeatures{}, g.alert.state);
  }
  set_duck();
  if (g.alert.state != prior) {
    g.log.info("no block for %llu ms: %s -> %s", static_cast<unsigned long long>(g.alert.age_ms),
               po::core::name(prior), po::core::name(g.alert.state));
    char ev[48];
    std::snprintf(ev, sizeof ev, "listener %s", po::core::name(g.alert.state));
    po::qnx::trace_event(po::proto::kTraceListener, ev);
  }
  publish(false, now);
}

// Hello is accepted only from the pid that /po_dir names as the classifier, carrying the
// generation published with it (common/slot.h). Only root can write that entry (the
// classifier writes it while still root at start), so an ordinary process, even one with
// the classifier's uid, cannot take the place; when procmgr reports the classifier dead we
// clear the entry, so a process that later reuses its pid finds nothing. Anything else gets
// EPERM and one log line (at most one per pid every 10 s). The bound connection keeps the
// place until it disconnects (the classifier died or let go); only then can another pid
// that /po_dir names bind. Hints count only from the bound connection, only when fresh,
// and at most four a second. A hint only lets core::step() raise sooner while our own DSP
// already sees a candidate on the residual.
void on_message(rcvid_t rcvid, const proto::HintMsg& m, const _msg_info& info) noexcept {
  const std::int64_t now = po::qnx::now_ns();
  if (m.type == proto::kMsgHello) {
    const int listed = g.dir ? g.dir->classifier.pid.load(std::memory_order_acquire) : 0;
    if (!g.dir || !proto::slot_admits(g.dir->classifier, info.pid, static_cast<std::uint32_t>(m.mic_seq))) {
      if (info.pid != g.refused_hello_pid || now - g.refused_hello_logged >= 10'000'000'000) {
        g.log.info("hello from pid=%d refused: /po_dir names classifier pid=%d", info.pid, listed);
        g.refused_hello_pid = info.pid;
        g.refused_hello_logged = now;
      }
      MsgError(rcvid, EPERM);
      return;
    }
    if (g.ai_scoid != -1 && g.ai_scoid != info.scoid && info.pid != g.ai_pid) {
      g.log.info("second classifier pid=%d refused: pid=%d is connected", info.pid, g.ai_pid);
      MsgError(rcvid, EBUSY);
      return;
    }
    g.ai_scoid = info.scoid;
    g.ai_pid = info.pid;
    g.ai_seen = true;
    g.log.info("classifier connected pid=%d", info.pid);
  } else if (info.scoid != g.ai_scoid) {
    MsgError(rcvid, EPERM);  // not the connection that said hello
    return;
  } else if (m.siren && g.ai_enabled && m.epoch == g.epoch && m.mic_seq + kHintMaxLagBlocks >= g.last_seq &&
             now - g.last_hint >= kHintMinGapNs) {
    // m.epoch: a hint about the stream before a source change never counts on the new one.
    g.last_hint = now;
    g.hint_until = now + kHintHoldNs;
    ++g.hints;
  }
  MsgReply(rcvid, EOK, nullptr, 0);
}

} // namespace

int main() {
  const int prio = po::prio::pick(po::prio::kListener);
  const int pe = po::qnx::set_fifo(prio);
  g.log.init("listener");
  const char* rg = std::getenv("REFGATE");
  g.refgate = !(rg && std::strcmp(rg, "0") == 0);
  const char* ai = std::getenv("PO_AI");
  g.ai_enabled = !(ai && std::strcmp(ai, "0") == 0);
  const char* tr = std::getenv("PO_TREND");
  g.trend_all_words = tr && std::strcmp(tr, "1") == 0;
  g.trend_enabled = tr ? g.trend_all_words : po::core::any_trend_shown();
  const bool fixed = po::prio::fixed_channel();
  const int ce = po::qnx::make_channel(
      g.ch, (fixed ? _NTO_CHF_FIXED_PRIORITY : 0u) | _NTO_CHF_DISCONNECT, proto::kListenerName);
  if (ce != 0) {
    g.log.error("channel/name_attach errno=%d", ce);
    return 1;
  }
  int e = 0;
  proto::Dir* dir = po::qnx::open_dir(true, e);
  if (!dir) {
    g.log.error("open_dir errno=%d", e);
    return 1;
  }
  dir->listener.chid.store(g.ch.chid, std::memory_order_relaxed);
  dir->listener.pid.store(getpid(), std::memory_order_release);
  g.dir = dir;
  // Started as root: /po_dir is writable only by root, and this mapping stays writable after
  // the drop. Now become the warning-path uid, the same as mic's, and lock the dangerous
  // abilities.
  // Death notices (registered while root, as pullover does): a dead classifier's /po_dir
  // entry is cleared so its pid cannot be reused to bind. Without them hello still needs the
  // pid and generation, so we log and carry on: the warning path does not depend on the AI.
  const int we = po::qnx::watch_deaths(g.ch.self_coid, proto::kPulseDeath, prio);
  if (we != 0) g.log.error("death watch errno=%d: a dead classifier's slot stays until the next start", we);
  const int dr = po::qnx::drop_privileges(proto::kWarnUid, nullptr, "/dev/listener_probe", g.log, prio);
  if (dr != 0) {
    g.log.error("privilege drop failed rc=%d", dr);
    return 1;
  }
  g.log.info("listener pid=%d prio=%d set_fifo=%d uid=%d chid=%d fixed_priority=%d refgate=%d ai=%d trend=%d "
             "all_words=%d",
             getpid(), prio, pe, getuid(), g.ch.chid, fixed, g.refgate, g.ai_enabled, g.trend_enabled,
             g.trend_all_words);
  publish(false, po::qnx::now_ns());
  const int te = g.tick.arm(g.ch.self_coid, proto::kPulseTick, prio, kBlockPeriodNs);
  if (te != 0) {
    g.log.error("tick timer errno=%d", te);
    return 1;
  }
  union {
    _pulse pulse;
    std::uint16_t type;
    proto::HintMsg hint;
    char raw[256];
  } buf;
  for (;;) {
    _msg_info info{};
    const rcvid_t rcvid = MsgReceive(g.ch.chid, &buf, sizeof buf, &info);  // 64-bit in QNX 8
    if (rcvid == -1) continue;
    if (rcvid == 0) {
      switch (buf.pulse.code) {
        case proto::kPulseBlock:
          drain();
          break;
        case proto::kPulseTick:
          on_tick();
          break;
        case proto::kPulseDeath:
          classifier_death_report(buf.pulse.value.sival_int);
          stereo_death_report(buf.pulse.value.sival_int);
          break;
        case _PULSE_CODE_DISCONNECT:
          if (buf.pulse.scoid == g.ai_scoid) {
            g.log.info("classifier pid=%d disconnected: AI OFFLINE, warnings continue", g.ai_pid);
            g.ai_scoid = -1;
            g.hint_until = 0;
          }
          ConnectDetach(buf.pulse.scoid);
          break;
        default:
          break;
      }
      continue;
    }
    if (buf.type == _IO_CONNECT) {  // name_open() from the classifier
      MsgReply(rcvid, EOK, nullptr, 0);
    } else if ((buf.type == proto::kMsgHint || buf.type == proto::kMsgHello) && static_cast<std::size_t>(info.msglen) >= sizeof(proto::HintMsg)) {
      on_message(rcvid, buf.hint, info);
    } else {
      MsgError(rcvid, ENOSYS);
    }
  }
}
