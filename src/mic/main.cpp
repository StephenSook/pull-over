// mic (priority 70): turns the incoming audio into 64 ms blocks on a fixed timer.
//
// Every 64 ms a timer pulse wakes the main thread. It takes 1,024 samples from the current
// source, stamps the block with its nominal time, writes it into the /po_mic shared-memory
// ring and sends the listener one pulse. No message to a lower-priority process is ever
// sent from here, so nothing below the warning path can hold it.
//
// Sources, chosen through devctl on /dev/mic (pullctl source ...):
//   none   no blocks; the listener sees the gap and says NO SOUND
//   wav    a replayed clip, labelled REPLAY (optionally looped)
//   tcp    PCM streamed over io-sock from the Mac (host/stream.py), labelled LIVE.
//          This is the S1 fail path: no QNX audio driver for the virtual sound card.
//   gate   raw PCM from the Rust gate (pogate) on 127.0.0.1:7072. The gate dials the Mac,
//          checks every frame (CRC, sequence) and forwards only the PCM, so the label is
//          chosen here: REPLAY by default, LIVE only with pullctl source gate --live.
//   snd    QNX's own sound stack: capture from io-snd through libasound (src/qnx/snd.cpp),
//          device hw:0,1 (the virtio sound card's capture, 16 kHz stereo mixed to mono).
//          The card hears whatever reaches it, a microphone or a played file, so the label
//          is chosen here as for the gate: REPLAY by default, LIVE only with --live. Shown
//          as LIVE (io-snd) or REPLAY (io-snd) in our logs, as LIVE (gate) for the gate.
//          The request is answered only after the loader thread has loaded libasound,
//          opened the device and read audio from it. That same open device is then handed
//          to the network thread, which captures from it (no second open): a device that
//          goes away after the check is a lost input (NO SOUND), never an accepted source
//          that cannot open. Until the answer the current source keeps running, and a
//          refusal leaves it running and carries the real error: ENOENT when libasound is
//          not in the image, ENODEV when io-snd is not running (the image without io-snd
//          still has libasound), ETIMEDOUT when the device gives no audio within 1 s, the
//          device's own error otherwise. Choosing the device mic already captures from
//          again (to change the LIVE or REPLAY label) keeps that device open: only the label
//          changes. Captured input that repeats itself (QEMU loops its last buffer once the
//          Mac side is gone; src/common/repeat.h) is dropped as no fresh audio, together
//          with everything still queued, so the listener sees the gap and says NO SOUND. A
//          capture overrun (samples lost) is a gap for that check: what it held is dropped.
//          --mix is refused for snd (EINVAL): a real card hears the stereo through the air,
//          and mixing the reference in would keep blocks coming after the capture stops.
//   --mix  adds what the stereo (tunes) played, read back from /po_ref with a fixed
//          acoustic delay, labelled MIXED. Stands in for the cabin path speaker -> mic.
#include "common/priorities.h"
#include "common/proto.h"
#include "common/refwin.h"
#include "common/repeat.h"
#include "common/wav.h"
#include "mic/snd_shared.h"
#include "qnx/devctl.hpp"
#include "qnx/qnx.hpp"
#include "qnx/snd.hpp"

#include <algorithm>
#include <arpa/inet.h>
#include <atomic>
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <netinet/in.h>
#include <new>
#include <poll.h>
#include <semaphore.h>
#include <string>
#include <sys/ioctl.h>
#include <sys/iofunc.h>
#include <sys/dispatch.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>
#include <vector>

namespace {

using po::core::Block;
using po::core::kBlockPeriodNs;
using po::core::kBlockSamples;
namespace proto = po::proto;

// Parses "a.b.c.d:port" strictly: inet_pton must accept the host and the port must be 1 to
// 65535 with nothing after it. Returns false for anything else.
bool parse_addr(const char* text, sockaddr_in& sa) noexcept {
  char host[64];
  if (std::snprintf(host, sizeof host, "%s", text) >= static_cast<int>(sizeof host)) return false;
  char* colon = std::strrchr(host, ':');
  if (!colon || colon[1] == '\0') return false;
  *colon = '\0';
  char* end = nullptr;
  errno = 0;
  const long port = std::strtol(colon + 1, &end, 10);
  if (errno != 0 || *end != '\0' || port < 1 || port > 65535) return false;
  sa = sockaddr_in{};
  sa.sin_family = AF_INET;
  sa.sin_port = htons(static_cast<std::uint16_t>(port));
  return inet_pton(AF_INET, host, &sa.sin_addr) == 1;
}

// A gate source may only read the local gate. Returns 0, EINVAL (does not parse) or EPERM.
int check_net_source(std::uint8_t kind, const char* text) noexcept {
  sockaddr_in sa{};
  if (!parse_addr(text, sa)) return EINVAL;
  if (kind != proto::kMicGate) return 0;
  in_addr gate{};
  inet_pton(AF_INET, proto::kGateHost, &gate);
  return sa.sin_addr.s_addr == gate.s_addr && ntohs(sa.sin_port) == proto::kGatePort ? 0 : EPERM;
}

// The stereo is heard 128 ms (two blocks of output buffering) plus 5 ms (about 1.7 m of
// air) after tunes wrote it. The listener reads the reference 128 ms back and lets the
// NLMS filter find the remaining 5 ms.
constexpr std::int64_t kMixDelayNs = 2 * kBlockPeriodNs + 5'000'000;
constexpr std::size_t kJitterCap = 16000;     // 1 s of network audio (storage)
constexpr std::size_t kJitterPrefill = 2048;  // two blocks before the first live block
// Old audio is never stamped as current. At most this much waits in the buffer (the oldest
// is dropped past it), and once nothing has arrived for kNetQuietNs the rest is dropped:
// a feed that went quiet must not keep making blocks for up to a second.
constexpr std::size_t kJitterMax = 4096;              // 256 ms
constexpr std::int64_t kNetQuietNs = 250'000'000;
// No sample older than this (since it arrived) goes into a block: each sample keeps its
// arrival time, and older ones are dropped before a block is taken, so a block stamped
// "now" never carries audio that waited in the buffer.
constexpr std::int64_t kNetMaxAgeNs = 256'000'000;
// The same bound in the socket, before any sample gets its arrival time (Codex round 3): if
// more than 256 ms of audio (16 kHz, 2 bytes a sample) is already waiting in the socket when
// the reader looks, the reader fell behind (stopped or starved), and everything before the
// newest 256 ms is older than that however it would be stamped. It is read out and dropped.
constexpr int kNetMaxBacklogBytes = 8192;

struct Net {
  po::qnx::PiMutex mu;
  std::int16_t buf[kJitterCap];
  std::size_t head = 0, size = 0;
  bool primed = false;
  char want[64] = {};      // host:port, empty for none
  bool raw = false;        // kMicGate: no header; the label is raw_src
  bool snd = false;        // kMicSnd: `want` is the ALSA capture device; the label is raw_src
  std::uint32_t raw_src = proto::kSrcReplay;
  std::uint32_t gen = 0;   // bumps when `want` changes
  std::uint64_t bytes = 0;
  std::uint32_t src = proto::kSrcLive;
  std::int64_t last_rx_ns = 0;  // when the newest samples arrived
  std::int64_t when[kJitterCap] = {};  // when each sample in buf arrived
  std::uint64_t stale = 0;      // samples dropped as too old
  std::uint32_t label_gen = 0;  // bumps when a sound source's label changes in place
  po::qnx::SndPcm handoff;      // kMicSnd: the device the loader checked, open, for the network thread
  std::uint32_t handoff_gen = 0;  // the request (gen) it belongs to
  // kMicSnd: the network thread has the device open and capturing. Written with `src`, under
  // mu, only for the newest request (src/mic/snd_shared.h).
  bool snd_open = false;
};
Net g_net;

struct Mic {
  po::qnx::Log log;
  proto::Ring* ring = nullptr;
  const proto::Ring* ref = nullptr;
  proto::Dir* dir = nullptr;  // read-only view
  std::uint8_t kind = proto::kMicNone;
  bool mix = false;
  bool loop = false;
  std::uint32_t epoch = 1;
  std::vector<std::int16_t> clip;
  std::size_t pos = 0;
  std::int64_t t0 = 0;
  std::uint64_t done = 0;  // ticks produced since t0
  int lcoid = -1, lpid = 0, lchid = 0;
  int prio = 0;
  bool net_off = false;  // no network thread: tcp, gate and sound sources get EAGAIN, the rest works
};
Mic g;

// WAV clips are loaded on their own low-priority thread (Codex round 3): reading a file and
// allocating its buffer can wait on the disk or the allocator, and mic's dispatch thread is
// the one that takes the 64 ms timer pulses. The dispatch thread hands a request over
// without replying (_RESMGR_NOREPLY); the loader reads the file; the next timer tick on the
// dispatch thread swaps the clip in (a pointer swap) and replies; the loader then frees the
// old clip. One WAV at a time: another WAV request meanwhile gets EBUSY.
// A client can give its request up before the answer (Codex round 4): a kernel timeout or a
// signal (the unblock pulse, io_unblock), or closing its descriptor from another thread
// (io_close_ocb). The request is then answered at once (EINTR, EBADF) and marked given up,
// and when the loader finishes, its clip is freed, never installed. A source change to
// none, tcp or the gate gives up a waiting WAV request too (ECANCELED), so only the file
// read itself can hold off the next WAV request.
// stage: 0 idle, 1 asked (dispatch -> loader), 2 loaded (loader -> dispatch), 3 swapped in
// or given up (dispatch -> loader: free the clip it holds).
// The same thread checks a sound source before it replaces the current one (lane PO-SND):
// it loads libasound (a file read), opens the capture device (a message to io-snd) and reads
// audio from it. The next tick then installs the source, hands that open device to the network
// thread, and replies; or it replies with the error and leaves the current source running.
constexpr char kOutOfMemory[] = "out of memory";

struct Load {
  std::atomic<int> stage{0};
  sem_t wake;
  proto::MicSource req{};
  rcvid_t rcvid = -1;  // the waiting client (64-bit in QNX 8, never an int)
  const void* ocb = nullptr;  // its open descriptor's OCB
  bool given_up = false;      // answered already; the clip must not be installed
  bool off = false;           // no loader thread: WAV sources get EAGAIN, the rest works
  std::vector<std::int16_t> clip;  // the new clip, then the old one to free
  const char* err = nullptr;
  int snd_rc = 0;  // kMicSnd: 0 when the device opened and gave audio, else its errno value
  po::qnx::SndPcm pcm;  // kMicSnd: the checked device, open until it is handed over (or closed)
};
Load g_load;

// Opens the sound source's capture device and reads from it for up to 1 s (ten reads that
// wait up to 100 ms each). Audio came: 0, and the device stays open in `pcm`. Otherwise the
// device is closed and the errno value returned (ETIMEDOUT when no audio came).
int check_snd(const char* dev, po::qnx::SndPcm& pcm) noexcept {
  if (const int e = pcm.open(dev, true, 2, 16000, 100'000)) return e;
  std::int16_t st[256 * 2];
  for (int i = 0; i < 10; ++i) {
    const long n = pcm.read(st, 256, 100);
    if (n > 0) return 0;
    if (n < 0) {
      pcm.close();
      return static_cast<int>(-n);
    }
  }
  pcm.close();
  return ETIMEDOUT;
}

void* load_main(void*) {
  for (;;) {
    if (sem_wait(&g_load.wake) == -1) continue;
    const int stage = g_load.stage.load(std::memory_order_acquire);
    if (stage == 3) {
      std::vector<std::int16_t>().swap(g_load.clip);  // free the old clip here, not on the timer thread
      g_load.pcm.close();  // a checked device that was not installed (refused late, or given up)
      g_load.stage.store(0, std::memory_order_release);
    } else if (stage == 1 && g_load.req.kind == proto::kMicSnd) {
      g_load.snd_rc = check_snd(g_load.req.path, g_load.pcm);
      g_load.stage.store(2, std::memory_order_release);
    } else if (stage == 1) {
      g_load.err = nullptr;
      try {
        g_load.err = po::wav::load(g_load.req.path, g_load.clip, po::wav::kClipMaxBytes);
        if (!g_load.err && g_load.clip.empty()) g_load.err = "the clip has no samples";
      } catch (const std::bad_alloc&) {
        std::vector<std::int16_t>().swap(g_load.clip);
        g_load.err = kOutOfMemory;
      }
      g_load.stage.store(2, std::memory_order_release);
    }
  }
  return nullptr;
}

resmgr_connect_funcs_t g_connect;
resmgr_io_funcs_t g_io;
iofunc_attr_t g_attr;

void notify_listener(std::uint64_t seq) noexcept {
  if (!g.dir) {
    int e = 0;
    g.dir = po::qnx::open_dir(false, e);  // refuses a /po_dir root did not write
    if (!g.dir) return;
  }
  const int pid = g.dir->listener.pid.load(std::memory_order_acquire);
  const int chid = g.dir->listener.chid.load(std::memory_order_acquire);
  if (pid <= 0) return;
  if (g.lcoid != -1 && (pid != g.lpid || chid != g.lchid)) {
    ConnectDetach(g.lcoid);
    g.lcoid = -1;
  }
  if (g.lcoid == -1) {
    // ConnectAttach sends no message, so a stopped listener cannot block us here.
    g.lcoid = ConnectAttach(0, pid, chid, _NTO_SIDE_CHANNEL, 0);
    if (g.lcoid == -1) {
      po::qnx::close_dir(g.dir);  // map /po_dir afresh next time
      g.dir = nullptr;
      return;
    }
    g.lpid = pid;
    g.lchid = chid;
    g.log.info("connected to listener pid=%d chid=%d", pid, chid);
  }
  if (MsgSendPulse(g.lcoid, g.prio, proto::kPulseBlock, static_cast<int>(seq)) == -1) {
    ConnectDetach(g.lcoid);
    g.lcoid = -1;
    po::qnx::close_dir(g.dir);
    g.dir = nullptr;
  }
}

void set_kind(std::uint8_t kind) noexcept {
  g.kind = kind;
  ++g.epoch;  // a new audio stream: the listener restarts its detectors on this
}

bool take_net(Block& b, std::uint32_t& source) noexcept {
  const std::int64_t now = po::qnx::now_ns();
  g_net.mu.lock();
  source = g_net.src;  // LIVE for the Mac microphone, REPLAY for a streamed WAV
  if (g_net.size > 0 && now - g_net.last_rx_ns > kNetQuietNs) {
    g_net.stale += g_net.size;  // the feed went quiet: what is left is old
    g_net.head = (g_net.head + g_net.size) % kJitterCap;
    g_net.size = 0;
    g_net.primed = false;
  }
  while (g_net.size > 0 && now - g_net.when[g_net.head] > kNetMaxAgeNs) {
    g_net.head = (g_net.head + 1) % kJitterCap;  // too old to be judged as current
    --g_net.size;
    ++g_net.stale;
  }
  if (!g_net.primed && g_net.size >= kJitterPrefill) g_net.primed = true;
  const bool ok = g_net.primed && g_net.size >= kBlockSamples;
  if (ok) {
    for (std::size_t i = 0; i < kBlockSamples; ++i) {
      b.samples[i] = g_net.buf[(g_net.head + i) % kJitterCap];
    }
    g_net.head = (g_net.head + kBlockSamples) % kJitterCap;
    g_net.size -= kBlockSamples;
  } else if (g_net.primed && g_net.size == 0) {
    g_net.primed = false;  // ran dry: refill before resuming, so blocks stay whole
  }
  g_net.mu.unlock();
  return ok;
}

void produce(std::int64_t stamp) noexcept {
  Block b{};
  bool have = false, ended = false;
  std::uint32_t source = proto::kSrcNone;
  if (g.kind == proto::kMicWav && !g.clip.empty()) {
    const std::size_t n = std::min(kBlockSamples, g.clip.size() - g.pos);
    std::memcpy(b.samples, g.clip.data() + g.pos, n * sizeof(std::int16_t));
    g.pos += n;
    if (g.pos >= g.clip.size()) {
      if (g.loop) {
        g.pos = 0;
      } else {
        g.kind = proto::kMicNone;  // clip over; same epoch so the tail is judged as one stream
        ended = true;
      }
    }
    have = true;
    source = proto::kSrcReplay;
  } else if (g.kind == proto::kMicTcp || g.kind == proto::kMicGate || g.kind == proto::kMicSnd) {
    have = take_net(b, source);
  }
  if (g.mix) {
    if (!g.ref) {
      int e = 0;
      g.ref = po::qnx::open_ring(proto::kRefRing, e);
    }
    std::int16_t r[kBlockSamples];
    const bool stereo = g.ref && g.ref->h.writer_pid.load(std::memory_order_relaxed) != 0;
    if (stereo && po::refwin::window(*g.ref, stamp - kMixDelayNs, r)) {
      for (std::size_t i = 0; i < kBlockSamples; ++i) {
        const int v = b.samples[i] + r[i];
        b.samples[i] = static_cast<std::int16_t>(std::clamp(v, -32768, 32767));
      }
      if (have) {
        source = proto::kSrcMixed;
      } else {
        have = true;
        source = proto::kSrcMixed;
      }
    }
  }
  if (!have) {
    g.ring->h.underruns.fetch_add(1, std::memory_order_relaxed);
    return;
  }
  b.seq = g.ring->h.next.load(std::memory_order_relaxed);
  b.stamp_ns = stamp;
  po::proto::ring_write(*g.ring, b, g.epoch, source);
  g.ring->h.source.store(source, std::memory_order_relaxed);
  if (ended) g.ring->h.replay_end.store(0);
  notify_listener(b.seq);
}

// What every accepted source change does first: the mix and loop flags, and the network
// worker told to drop its source and everything it had queued.
void begin_source(const proto::MicSource& s) noexcept {
  g.mix = s.mix != 0;
  g.loop = s.loop != 0;
  g_net.mu.lock();
  g_net.want[0] = '\0';
  ++g_net.gen;
  g_net.head = g_net.size = 0;  // nothing queued from the old source reaches the new one
  g_net.primed = false;
  g_net.mu.unlock();
  g.ring->h.replay_end.store(0);  // apply_load() sets it again for a new clip
}

// Installs an accepted tcp, gate or snd source: the network thread takes it on its next pass.
// For snd, `pcm` is the device the loader opened and checked: it moves to the network thread
// with the request (same lock, same gen), so the network thread never opens it a second time.
void install_net_source(const proto::MicSource& s, po::qnx::SndPcm* pcm = nullptr) noexcept {
  begin_source(s);
  g_net.mu.lock();
  std::snprintf(g_net.want, sizeof g_net.want, "%.63s", s.path);
  g_net.raw = s.kind == proto::kMicGate;
  g_net.snd = s.kind == proto::kMicSnd;
  g_net.raw_src = s.live ? proto::kSrcLive : proto::kSrcReplay;
  ++g_net.gen;
  if (pcm) {
    // A handle still waiting from an older request comes back in `pcm`; the loader closes it.
    g_net.handoff.swap(*pcm);
    g_net.handoff_gen = g_net.gen;
  }
  g_net.mu.unlock();
  set_kind(s.kind);
}

// A sound source that names the device mic is already capturing from (with --live or without).
bool snd_reselect(const proto::MicSource& s) noexcept {
  if (g.kind != proto::kMicSnd) return false;
  g_net.mu.lock();
  const bool same = po::mic::snd_same_open(g_net, s.path);
  g_net.mu.unlock();
  return same;
}

// That device, chosen again: it stays open and keeps capturing; only the label changes. What
// was queued under the old label is dropped, and the network thread drops what its repeat
// check still holds (label_gen), so no audio from before comes out under the new label.
void snd_relabel(const proto::MicSource& s) noexcept {
  g.mix = false;
  g.loop = s.loop != 0;
  const std::uint32_t label = s.live ? proto::kSrcLive : proto::kSrcReplay;
  g_net.mu.lock();
  po::mic::snd_publish_label(g_net, label);
  g_net.mu.unlock();
  set_kind(proto::kMicSnd);
}

// On the dispatch thread, after a tick's blocks: a clip the loader has finished is swapped in
// (or refused) and the waiting request is answered. The old clip goes back to the loader to
// be freed.
// On the dispatch thread: the waiting WAV request is answered now with `err` and marked
// given up. False when there is none.
bool give_up_load(int err, const char* why) noexcept {
  const int stage = g_load.stage.load(std::memory_order_acquire);
  if ((stage != 1 && stage != 2) || g_load.given_up) return false;
  if (MsgError(g_load.rcvid, err) == -1) g.log.error("source: error reply failed errno=%d", errno);
  g_load.given_up = true;
  g_load.rcvid = -1;
  g_load.ocb = nullptr;
  g.log.info("source path=%s given up (%s): it will not be installed", g_load.req.path, why);
  return true;
}

void apply_load() noexcept {
  if (g_load.stage.load(std::memory_order_acquire) != 2) return;
  if (g_load.given_up) {
    // The client is gone or answered: the loaded clip (or nothing) goes back to be freed.
    g_load.given_up = false;
    g_load.stage.store(3, std::memory_order_release);
    sem_post(&g_load.wake);
    return;
  }
  proto::MicSource s = g_load.req;
  if (s.kind == proto::kMicSnd) {
    if (g_load.snd_rc != 0) {
      s.rc = g_load.snd_rc;
      g.log.error("source kind=%u path=%s live=%d refused rc=%d (%s); the current source keeps running", s.kind, s.path,
                  s.live, s.rc, po::qnx::SndPcm::error_text(s.rc));
    } else {
      install_net_source(s, &g_load.pcm);
      s.rc = 0;
      g.log.info("source kind=%u mix=%d loop=%d live=%d path=%s rc=0 (the device opened and gave audio; that open "
                 "device goes to the network thread)", s.kind, g.mix, g.loop, s.live, s.path);
    }
  } else if (g_load.err) {
    s.rc = g_load.err == kOutOfMemory                                 ? ENOMEM
           : std::strcmp(g_load.err, "the clip has no samples") == 0 ? EINVAL
                                                                     : ENOENT;
    g.log.error("source kind=%u path=%s refused rc=%d (%s)", s.kind, s.path, s.rc, g_load.err);
  } else {
    begin_source(s);
    g.clip.swap(g_load.clip);
    g.pos = 0;
    set_kind(proto::kMicWav);
    s.rc = 0;
    s.first_seq = g.ring->h.next.load();
    s.blocks = (g.clip.size() + kBlockSamples - 1) / kBlockSamples;
    g.ring->h.replay_end.store(s.first_seq + s.blocks - 1);
    // The clip starts on the next tick boundary (this tick's block is already out).
    g.log.info("source kind=%u mix=%d loop=%d live=%d path=%s rc=0 first_seq=%llu blocks=%llu", s.kind, g.mix, g.loop,
               s.live, s.path, static_cast<unsigned long long>(s.first_seq), static_cast<unsigned long long>(s.blocks));
  }
  struct _io_devctl_reply head{};
  head.nbytes = sizeof s;
  iov_t iov[2];
  SETIOV(&iov[0], &head, sizeof head);
  SETIOV(&iov[1], &s, sizeof s);
  if (MsgReplyv(g_load.rcvid, EOK, iov, 2) == -1) {
    g.log.error("source reply failed errno=%d (the client has gone)", errno);
  }
  g_load.rcvid = -1;
  g_load.ocb = nullptr;
  g_load.stage.store(3, std::memory_order_release);
  sem_post(&g_load.wake);
}

int on_tick(message_context_t*, int, unsigned, void*) {
  const std::int64_t now = po::qnx::now_ns();
  const std::uint64_t due = static_cast<std::uint64_t>((now - g.t0) / kBlockPeriodNs);
  if (due > g.done + 4) {
    // More than four blocks behind (the process was stopped or starved): do not burst
    // stale audio. Skip to now; the listener sees a time gap.
    g.log.error("mic behind by %llu blocks; skipping ahead", static_cast<unsigned long long>(due - g.done));
    g.done = due - 1;
  }
  while (g.done < due) {
    ++g.done;
    produce(g.t0 + static_cast<std::int64_t>(g.done) * kBlockPeriodNs);
  }
  apply_load();
  return 0;
}

// connect() that gives up after 2 s, or as soon as the source request changes (gen), so a
// peer that never answers cannot keep the worker from a new source.
bool connect_interruptible(int fd, const sockaddr_in& sa, std::uint32_t gen) noexcept {
  const int fl = fcntl(fd, F_GETFL);
  fcntl(fd, F_SETFL, fl | O_NONBLOCK);
  int r = connect(fd, reinterpret_cast<const sockaddr*>(&sa), sizeof sa);
  if (r == -1 && errno == EINPROGRESS) {
    for (int slice = 0; slice < 20; ++slice) {
      g_net.mu.lock();
      const bool changed = g_net.gen != gen;
      g_net.mu.unlock();
      if (changed) {
        errno = ECANCELED;
        return false;
      }
      pollfd pf{fd, POLLOUT, 0};
      const int pr = poll(&pf, 1, 100);
      if (pr == 1) {
        int err = 0;
        socklen_t len = sizeof err;
        getsockopt(fd, SOL_SOCKET, SO_ERROR, &err, &len);
        r = err == 0 ? 0 : -1;
        errno = err;
        break;
      }
      if (pr == -1 && errno != EINTR) break;
    }
    if (r == -1 && errno == EINPROGRESS) errno = ETIMEDOUT;
  }
  fcntl(fd, F_SETFL, fl);  // blocking again: the header read uses its receive timeout
  return r == 0;
}

// Waits up to `us`, but returns as soon as the source request changes from `gen` (Codex
// round 3): after a failed connect or a closed peer, a new source is taken at once, not
// after the retry pause.
void nap(useconds_t us, std::uint32_t gen) noexcept {
  for (useconds_t waited = 0; waited < us; waited += 20'000) {
    g_net.mu.lock();
    const bool changed = g_net.gen != gen;
    g_net.mu.unlock();
    if (changed) return;
    usleep(20'000);
  }
}

// Queues `count` samples (`bytes` is what they took on the wire or from the device, for the
// status count). Sample i arrived at when[i] (no `when`: all of them now). Samples read for an
// older source request (gen) or under an older label (label_gen) are counted as stale and
// dropped, and so are `dropped` more that the caller already threw away.
void push_samples(const std::int16_t* chunk, std::size_t count, std::uint64_t bytes, std::uint32_t gen,
                  std::uint32_t label_gen, std::size_t dropped = 0, const std::int64_t* when = nullptr) noexcept {
  const std::int64_t now = po::qnx::now_ns();
  g_net.mu.lock();
  g_net.bytes += bytes;
  if (g_net.gen != gen || g_net.label_gen != label_gen) {
    g_net.stale += count + dropped;
    g_net.mu.unlock();
    return;
  }
  g_net.stale += dropped;
  for (std::size_t i = 0; i < count; ++i) {
    if (g_net.size == kJitterMax) {  // more than 256 ms waiting: drop the oldest sample
      g_net.head = (g_net.head + 1) % kJitterCap;
      --g_net.size;
      ++g_net.stale;
    }
    g_net.buf[(g_net.head + g_net.size) % kJitterCap] = chunk[i];
    g_net.when[(g_net.head + g_net.size) % kJitterCap] = when ? when[i] : now;
    ++g_net.size;
  }
  if (count > 0) g_net.last_rx_ns = now;
  g_net.mu.unlock();
}

const char* snd_label(std::uint32_t src) noexcept {
  return src == proto::kSrcLive ? "LIVE (io-snd)" : "REPLAY (io-snd)";
}

// The sound source, on the network thread: captures from the device the loader checked
// (handed over open with the request) and moves what it captured (16 kHz stereo, mixed to
// mono) into the jitter buffer. A device that fails is closed and opened again every 500 ms;
// the reason is logged once per request. Every sample goes through po::repeat::Detector, which
// lets a sample out only once 640 newer ones were checked and holds back input that repeats
// itself (src/common/repeat.h). When the input goes stale, everything still queued is
// dropped as well, so no block is made from the audio around the change. A capture overrun
// is a gap for the check (what it holds is dropped). Each sample keeps the time it was read
// through the check, so samples held across a stall carry their real age into the queue,
// where the 256 ms age limit drops them.
constexpr std::int64_t kSampleNs = 62'500;  // one sample at 16 kHz
po::qnx::SndPcm g_pcm;
std::uint64_t g_pcm_xruns = 0;
po::repeat::Detector g_repeat;

void snd_close() noexcept {
  g_net.mu.lock();
  po::mic::snd_publish_closed(g_net);
  g_net.mu.unlock();
  g_pcm.close();
}

// The network thread starts capturing from the open g_pcm for request `gen`: a new stream,
// nothing queued, published with the newest label. False when a newer request replaced `gen`
// (nothing shared was written; the next pass closes the device).
bool snd_started(const char* dev, std::uint32_t gen, const char* how) noexcept {
  g_pcm_xruns = g_pcm.overruns();
  g_repeat.reset();
  g_net.mu.lock();
  const bool current = po::mic::snd_publish_open(g_net, gen);
  const std::uint32_t label = g_net.src;
  g_net.mu.unlock();
  if (current) g.log.info("snd source %s %s (%s)", dev, how, snd_label(label));
  return current;
}

void snd_step(const char* dev, std::uint32_t gen, std::uint32_t label_gen, std::uint32_t& told) noexcept {
  if (!g_pcm.is_open()) {
    // Only after a failure: the device of an accepted request comes open from the loader.
    const int e = g_pcm.open(dev, true, 2, 16000, 100'000);
    if (e != 0) {
      if (told != gen) g.log.error("snd source %s: open failed rc=%d (%s)", dev, e, po::qnx::SndPcm::error_text(e));
      told = gen;
      nap(500'000, gen);
      return;
    }
    if (!snd_started(dev, gen, "opened again after a failure")) return;
  }
  std::int16_t st[256 * 2];
  const long n = g_pcm.read(st, 256, 100);
  if (n < 0) {
    const int e = static_cast<int>(-n);
    g.log.error("snd source %s: read failed rc=%d (%s); reopening", dev, e, po::qnx::SndPcm::error_text(e));
    snd_close();
    nap(500'000, gen);
    return;
  }
  if (g_pcm.overruns() != g_pcm_xruns) {  // read() recovered it (a failed recovery returns < 0 above)
    g_pcm_xruns = g_pcm.overruns();
    // Samples were lost: a gap. What the check held came before it and goes (src/common/repeat.h).
    const std::size_t held = g_repeat.discontinuity();
    push_samples(nullptr, 0, 0, gen, label_gen, held);
    g.log.info("snd source %s: capture overrun, recovered (%llu so far); %zu held samples dropped, the repeat "
               "check starts again after the gap", dev, static_cast<unsigned long long>(g_pcm_xruns), held);
  }
  if (n == 0) return;
  const std::int64_t now = po::qnx::now_ns();
  std::int16_t mono[256];
  std::int64_t when[256];
  for (long i = 0; i < n; ++i) {
    mono[i] = static_cast<std::int16_t>((st[2 * i] + st[2 * i + 1]) / 2);
    when[i] = now - static_cast<std::int64_t>(n - 1 - i) * kSampleNs;  // the newest sample arrived now
  }
  std::int16_t fresh[256];
  std::int64_t fresh_when[256];
  const po::repeat::Step r = g_repeat.feed(mono, when, static_cast<std::size_t>(n), fresh, fresh_when);
  if (r.to_stale) {
    std::size_t queued = 0;
    g_net.mu.lock();
    if (g_net.gen == gen && g_net.label_gen == label_gen) {  // else the queue already belongs to a newer request
      queued = g_net.size;
      g_net.stale += g_net.size;
      g_net.head = g_net.size = 0;
      g_net.primed = false;
    }
    g_net.mu.unlock();
    g.log.error("snd source %s: the input repeats itself (lag %zu samples): no fresh audio (QEMU loops its "
                "last buffer when the Mac side is gone); dropped until it changes, with the %zu samples queued",
                dev, g_repeat.lag(), queued);
  }
  if (r.to_fresh) {
    g.log.info("snd source %s: fresh input again (%zu samples in a row that match nothing of the stale stretch)", dev,
               po::repeat::kFreshAgain);
  }
  // In the read where the input goes stale, what the check released goes too.
  const std::size_t out = r.to_stale ? 0 : r.released;
  push_samples(fresh, out, static_cast<std::uint64_t>(n) * 4, gen, label_gen, r.dropped + (r.released - out),
               fresh_when);
}

void* net_main(void*) {
  std::uint32_t seen = ~0u;
  std::uint32_t seen_label = 0;
  std::uint32_t snd_told = ~0u;
  int fd = -1;
  unsigned char carry = 0;  // the first byte of a sample split across two reads
  bool has_carry = false;
  for (;;) {
    g_net.mu.lock();
    const std::uint32_t gen = g_net.gen;
    char want[64];
    std::memcpy(want, g_net.want, sizeof want);
    const bool raw = g_net.raw;
    const bool snd = g_net.snd;
    const std::uint32_t raw_src = g_net.raw_src;  // the gate's label (snd publishes its own under the lock)
    const std::uint32_t label_gen = g_net.label_gen;
    po::qnx::SndPcm given;  // the device the loader checked for a snd request, handed over open
    std::uint32_t given_gen = 0;
    if (g_net.handoff.is_open()) {
      given.swap(g_net.handoff);
      given_gen = g_net.handoff_gen;
    }
    g_net.mu.unlock();
    if (gen != seen && fd != -1) {
      close(fd);
      fd = -1;
    }
    if (gen != seen && g_pcm.is_open()) snd_close();
    if (gen != seen) seen_label = label_gen;
    seen = gen;
    if (given.is_open()) {
      if (snd && given_gen == gen) {
        if (g_pcm.is_open()) snd_close();
        g_pcm.swap(given);
        if (!snd_started(want, gen, "took the device the loader checked (no second open)")) continue;
      } else {
        given.close();  // its request was replaced before this thread took it
      }
    }
    if (want[0] == '\0') {
      usleep(100'000);
      continue;
    }
    if (snd) {
      if (label_gen != seen_label) {
        // The label changed in place (snd_relabel): what the check still holds is from before.
        const std::size_t held = g_repeat.drop_held();
        g_net.mu.lock();
        g_net.stale += held;
        g_net.mu.unlock();
        seen_label = label_gen;
      }
      snd_step(want, gen, label_gen, snd_told);
      continue;
    }
    if (fd == -1) {
      char host[64];
      std::snprintf(host, sizeof host, "%s", want);
      char* colon = std::strrchr(host, ':');
      if (!colon) {
        nap(500'000, gen);
        continue;
      }
      *colon = '\0';
      sockaddr_in sa{};
      if (!parse_addr(want, sa) || check_net_source(raw ? proto::kMicGate : proto::kMicTcp, want) != 0) {
        // io_devctl refuses these already; never connect to an address that did not parse.
        g.log.error("%s source %s: refused address", raw ? "gate" : "tcp", want);
        nap(500'000, gen);
        continue;
      }
      fd = socket(AF_INET, SOCK_STREAM, 0);
      if (fd != -1) {
        // The header read below must not wait forever on a peer that never sends one.
        timeval tv{0, 500'000};
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
      }
      has_carry = false;
      unsigned char hello[9] = {};
      const char* kind = raw ? "gate" : "tcp";
      if (fd == -1 || !connect_interruptible(fd, sa, gen) ||
          (!raw && (recv(fd, hello, sizeof hello, MSG_WAITALL) != static_cast<ssize_t>(sizeof hello) ||
                    std::memcmp(hello, "POPCM001", 8) != 0))) {
        g.log.error("%s source %s: connect or header failed errno=%d", kind, want, errno);
        if (fd != -1) close(fd);
        fd = -1;
        nap(500'000, gen);
        continue;
      }
      g_net.mu.lock();
      bool label_ok = true;
      if (raw) {
        g_net.src = raw_src;
      } else if (hello[8] == proto::kSrcLive || hello[8] == proto::kSrcReplay) {
        g_net.src = hello[8];  // the streamer's header is the only source of a tcp label
      } else {
        label_ok = false;
      }
      g_net.head = g_net.size = 0;
      g_net.primed = false;
      g_net.mu.unlock();
      if (!label_ok) {
        g.log.error("tcp source %s: header source byte %u is neither LIVE nor REPLAY; closed", want, hello[8]);
        close(fd);
        fd = -1;
        nap(500'000, gen);
        continue;
      }
      g.log.info("%s source %s connected (%s)", kind, want, proto::source_name(g_net.src));
    }
    // Wait for data at most 100 ms at a time, so a new source request is seen even while
    // the old peer stays connected and silent.
    pollfd pf{fd, POLLIN, 0};
    const int pr = poll(&pf, 1, 100);
    if (pr == 0 || (pr == -1 && errno == EINTR)) continue;
    int queued = 0;
    if (pr == 1 && ioctl(fd, FIONREAD, &queued) == 0 && queued > kNetMaxBacklogBytes) {
      // Drop all but the newest 256 ms, ending on a sample boundary: with a carried byte the
      // stream is one byte into a sample, so an odd count finishes that sample.
      std::size_t drop = static_cast<std::size_t>(queued - kNetMaxBacklogBytes);
      if ((drop & 1u) != (has_carry ? 1u : 0u)) ++drop;
      std::size_t gone = 0;
      unsigned char sink[1024];
      while (gone < drop) {
        const ssize_t r = recv(fd, sink, std::min(sizeof sink, drop - gone), 0);
        if (r <= 0) break;
        gone += static_cast<std::size_t>(r);
      }
      has_carry = false;
      g_net.mu.lock();
      g_net.stale += gone / 2;
      g_net.bytes += gone;
      g_net.mu.unlock();
      if (gone < drop) continue;  // the peer closed or failed: the next pass handles it
    }
    unsigned char bytes[1025];
    std::size_t have = 0;
    if (has_carry) bytes[have++] = carry;
    const ssize_t n = pr == 1 ? recv(fd, bytes + have, sizeof bytes - have, 0) : -1;
    if (n <= 0) {
      g.log.info("%s source closed n=%d errno=%d", raw ? "gate" : "tcp", static_cast<int>(n), errno);
      close(fd);
      fd = -1;
      nap(200'000, gen);
      continue;
    }
    // Samples are 2 bytes; a read can end inside one. Keep that byte for the next read, so
    // every sample stays whole.
    const std::size_t total = have + static_cast<std::size_t>(n);
    const std::size_t count = total / 2;
    has_carry = total % 2 != 0;
    if (has_carry) carry = bytes[total - 1];
    std::int16_t chunk[512];
    std::memcpy(chunk, bytes, count * 2);
    push_samples(chunk, count, static_cast<std::uint64_t>(n), gen, label_gen);
  }
  return nullptr;
}

int io_devctl(resmgr_context_t* ctp, io_devctl_t* msg, RESMGR_OCB_T* ocb) {
  int status = iofunc_devctl_default(ctp, msg, ocb);
  if (status != _RESMGR_DEFAULT) return status;
  void* data = _DEVCTL_DATA(msg->i);
  const unsigned dcmd = static_cast<unsigned>(msg->i.dcmd);
  std::size_t out = 0;
  if (dcmd == static_cast<unsigned>(DCMD_MIC_SOURCE)) {
    if (!(ocb->ioflag & _IO_FLAG_WR)) return EPERM;
    if (const int e = po::qnx::check_devctl(ctp, msg, sizeof(proto::MicSource), sizeof(proto::MicSource))) return e;
    proto::MicSource s;
    std::memcpy(&s, data, sizeof s);
    s.path[sizeof s.path - 1] = '\0';
    s.rc = 0;
    s.first_seq = s.blocks = 0;
    // Refuse before changing anything, so a bad request leaves the current source running.
    // The live flag means something only for the gate; tcp takes its label from its header.
    if (s.live && s.kind != proto::kMicGate && s.kind != proto::kMicSnd) {
      s.rc = EINVAL;
    } else if (g.net_off && (s.kind == proto::kMicTcp || s.kind == proto::kMicGate || s.kind == proto::kMicSnd)) {
      s.rc = EAGAIN;  // nothing would read it
    } else if (s.kind == proto::kMicTcp || s.kind == proto::kMicGate) {
      s.rc = check_net_source(s.kind, s.path);
    } else if (s.kind == proto::kMicSnd && !proto::snd_device_ok(s.path)) {
      s.rc = EINVAL;  // only card 0's devices, hw:0,N or plughw:0,N
    } else if (s.kind == proto::kMicSnd && s.mix) {
      s.rc = EINVAL;  // a real card hears the stereo itself; the reference would hide a lost capture
    }
    const char* why = s.rc == EPERM    ? "a gate source reads only 127.0.0.1:7072"
                      : s.rc == EAGAIN ? "the network thread did not start"
                                       : "bad address or flag";
    if (s.rc == 0 && (s.kind == proto::kMicWav || (s.kind == proto::kMicSnd && !snd_reselect(s)))) {
      // No loader thread (it could not start): WAV and sound sources are unavailable.
      if (g_load.off) return EAGAIN;
      // One request at a time: while the loader is reading a WAV or opening a sound device,
      // another WAV or sound request gets EBUSY.
      if (g_load.stage.load(std::memory_order_acquire) != 0) return EBUSY;
      // The loader thread reads the file (or loads libasound, opens the device and reads audio
      // from it); the reply comes from the timer tick that installs the source (apply_load). A
      // missing, unreadable or empty file, or a device that will not open or gives no audio,
      // is refused then, and the current source keeps running.
      g_load.req = s;
      g_load.rcvid = ctp->rcvid;
      g_load.ocb = ocb;
      g_load.given_up = false;
      g_load.stage.store(1, std::memory_order_release);
      sem_post(&g_load.wake);
      return _RESMGR_NOREPLY;
    }
    if (s.rc != 0) {
      g.log.error("source kind=%u path=%s live=%d refused rc=%d (%s)", s.kind, s.path, s.live, s.rc, why);
      std::memcpy(data, &s, sizeof s);
      std::memset(&msg->o, 0, sizeof msg->o);
      msg->o.nbytes = sizeof s;
      return _RESMGR_PTR(ctp, &msg->o, sizeof msg->o + sizeof s);
    }
    give_up_load(ECANCELED, "another source was chosen");
    if (s.kind == proto::kMicSnd) {
      snd_relabel(s);  // only reached for the device mic already captures from (snd_reselect)
      g.log.info("snd source %s: the same device chosen again: it stays open, the label is now %s", s.path,
                 snd_label(s.live ? proto::kSrcLive : proto::kSrcReplay));
    } else if (s.kind == proto::kMicTcp || s.kind == proto::kMicGate) {
      install_net_source(s);
    } else {
      begin_source(s);
      set_kind(proto::kMicNone);
    }
    g.log.info("source kind=%u mix=%d loop=%d live=%d path=%s rc=%d first_seq=%llu blocks=%llu", s.kind, g.mix,
               g.loop, s.live, s.path, s.rc, static_cast<unsigned long long>(s.first_seq), static_cast<unsigned long long>(s.blocks));
    std::memcpy(data, &s, sizeof s);
    out = sizeof s;
  } else if (dcmd == static_cast<unsigned>(DCMD_MIC_STATUS)) {
    if (const int e = po::qnx::check_devctl(ctp, msg, 0, sizeof(proto::MicStatus))) return e;
    proto::MicStatus st{};
    st.kind = g.kind;
    st.mix = g.mix;
    st.pid = getpid();
    st.next_seq = g.ring->h.next.load();
    st.underruns = g.ring->h.underruns.load();
    st.replay_end = g.ring->h.replay_end.load();
    g_net.mu.lock();
    st.net_bytes = g_net.bytes;
    g_net.mu.unlock();
    std::memcpy(data, &st, sizeof st);
    out = sizeof st;
  } else {
    return ENOSYS;
  }
  std::memset(&msg->o, 0, sizeof msg->o);
  msg->o.nbytes = out;
  return _RESMGR_PTR(ctp, &msg->o, sizeof msg->o + out);
}

// A client waiting for a WAV answer wants out (a kernel timeout or a signal).
int io_unblock(resmgr_context_t* ctp, io_pulse_t* msg, RESMGR_OCB_T* ocb) {
  const int status = iofunc_unblock_default(ctp, msg, ocb);
  if (status != _RESMGR_DEFAULT) return status;
  if (g_load.rcvid != -1 && ctp->rcvid == g_load.rcvid) give_up_load(EINTR, "the client unblocked");
  return _RESMGR_NOREPLY;
}

// A descriptor closes; if a WAV request on it is still waiting, it is given up.
int io_close_ocb(resmgr_context_t* ctp, void* reserved, RESMGR_OCB_T* ocb) {
  if (g_load.ocb != nullptr && g_load.ocb == ocb) give_up_load(EBADF, "its descriptor was closed");
  return iofunc_close_ocb_default(ctp, reserved, ocb);
}

} // namespace

int main() {
  g.prio = po::prio::pick(po::prio::kMic);
  const int pe = po::qnx::set_fifo(g.prio);
  g.log.init("mic");
  int err = 0;
  po::qnx::ShmInfo in{};
  g.ring = po::qnx::create_ring(proto::kMicRing, err, &in);
  if (!g.ring) {
    if (err == EPERM) {
      g.log.error("ALERT %s is owned by uid %u mode %o, not root-only: refusing to write it", proto::kMicRing,
                  in.owner, in.mode);
    } else {
      g.log.error("create_ring %s errno=%d (start mic as root)", proto::kMicRing, err);
    }
    return 1;
  }
  // Stream epochs go on from the ring, not from 1 (Codex round 3): the ring outlives a mic
  // restart, so the newest epoch in it plus one is new to every reader, and a hint about the
  // old mic's stream can never match the new one.
  std::uint32_t last_epoch = 0;
  for (const auto& slot : g.ring->slot) last_epoch = std::max(last_epoch, slot.epoch);
  g.epoch = last_epoch + 1;
  g.ring->h.writer_pid.store(getpid());
  dispatch_t* dpp = dispatch_create();
  resmgr_attr_t ra{};
  ra.nparts_max = 1;
  ra.msg_max_size = 2048;
  iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &g_connect, _RESMGR_IO_NFUNCS, &g_io);
  g_io.devctl = io_devctl;
  g_io.unblock = io_unblock;
  g_io.close_ocb = io_close_ocb;
  iofunc_attr_init(&g_attr, S_IFNAM | 0644, nullptr, nullptr);
  // Only root and the warning-path uid may change the microphone source (pullctl runs
  // under sudo for replay and source); everyone may read the status.
  g_attr.uid = proto::kWarnUid;
  g_attr.gid = proto::kWarnUid;
  if (!dpp || resmgr_attach(dpp, &ra, "/dev/mic", _FTYPE_ANY, 0, &g_connect, &g_io, &g_attr) == -1) {
    g.log.error("resmgr_attach /dev/mic errno=%d (needs root at start)", errno);
    return 1;
  }
  if (pulse_attach(dpp, 0, proto::kPulseTick, on_tick, nullptr) == -1) {
    g.log.error("pulse_attach errno=%d", errno);
    return 1;
  }
  const int self = message_connect(dpp, MSG_FLAG_SIDE_CHANNEL);
  pthread_t net;
  // Without its mutex the two threads would share the queue unguarded: then it does not start.
  const int te = g_net.mu.ok() ? po::qnx::start_thread(net, po::prio::pick(po::prio::kMicNet), net_main, nullptr)
                               : EINVAL;
  if (te != 0) {
    g.net_off = true;
    g.log.error("network thread errno=%d: tcp, gate and sound sources are off (EAGAIN), WAV sources work", te);
  }
  pthread_t loader;
  const int le = sem_init(&g_load.wake, 0, 0) == 0
                     ? po::qnx::start_thread(loader, po::prio::pick(po::prio::kMicLoad), load_main, nullptr)
                     : errno;
  if (le != 0) {
    // Codex round 4: mic still runs (live and gate input, the timer); only WAV replay is off.
    g_load.off = true;
    g.log.error("WAV loader thread errno=%d: WAV sources are off (EAGAIN), every other source works", le);
  }
  // Same uid as the listener: the block pulse must not cross uids (spike S0 probe 1).
  const int dr = po::qnx::drop_privileges(proto::kWarnUid, dpp, "/dev/mic_probe", g.log, g.prio);
  g.log.info("mic pid=%d prio=%d set_fifo=%d uid=%d drop=%d net_thread=%d next_seq=%llu", getpid(), g.prio, pe,
             getuid(), dr, te, static_cast<unsigned long long>(g.ring->h.next.load()));
  if (dr != 0) return 1;
  g.t0 = po::qnx::now_ns();
  po::qnx::PulseTimer timer;
  const int ae = timer.arm(self, proto::kPulseTick, g.prio, kBlockPeriodNs);
  if (ae != 0) {
    g.log.error("timer arm errno=%d", ae);
    return 1;
  }
  dispatch_context_t* ctp = dispatch_context_alloc(dpp);
  for (;;) {
    ctp = dispatch_block(ctp);
    if (!ctp) break;
    dispatch_handler(ctp);
  }
  return 1;
}
