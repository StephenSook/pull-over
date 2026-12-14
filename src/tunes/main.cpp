// tunes (priority 12, uid 1000): the stereo. It is allowed to starve, die or stall; the
// warning path never waits for it.
//
// Every 64 ms tick it takes the next 1,024 samples of the playlist (our own songs, read from
// its own disk path), applies the duck gain, and writes the block it "played" into the
// /po_ref ring, stamped with the tick time. The listener's NLMS gate reads that ring as the
// reference: what the cabin microphone hears from the stereo can be removed before the
// siren detector looks (docs/CORE.md). mic --mix adds the same ring to the microphone with
// a fixed delay, standing in for the speaker-to-microphone path.
//
// The duck: the listener sets a flag in /po_dir while the warning is up (SIREN or
// CLEARING) and tunes reads it every tick, ramping to -14 dB within one block. A shared
// flag, not a pulse: the listener runs as uid 1001 and tunes as 1000, and a pulse across
// uids is refused (spike S0 item 1). Nothing on the warning path ever sends tunes a
// message, so a stalled stereo cannot hold it.
//
// With PO_SINK=host:port a second thread (priority 11) streams what it plays to
// host/sink.py on the Mac (spike S1 fail path: no QNX audio driver for the virtual sound
// card). Without a sink, the ring is the only output.
//
// With PO_SND=<device> (plughw:0,0: the virtio sound card's playback) a thread at the same
// priority 11 plays what it plays through QNX's own sound stack (io-snd, libasound; lane
// PO-SND), so the stereo is heard from the card. The thread never holds up a tick: blocks
// wait in a 1 s queue (the oldest dropped when full) and the thread writes them to the
// device, which paces it. A device that will not open is tried again every 2 s, so the
// stereo comes back with io-snd. libasound is loaded only when PO_SND is set.
//
// Starts as root only to open /po_ref for writing and set its priority, then becomes uid
// 1000 and locks its abilities; songs are loaded after the drop.
//
// With --stream, songs are not loaded: each block is read from the song's file as it is
// played, so the music lasts only as long as the disk the songs are on (the boot image plays
// them from the media disk, which has its own driver, devb-ahci). A failed read or a song that
// cannot be opened makes the stereo silent, not dead: it keeps writing silent blocks to
// /po_ref and tries its songs again every 32 blocks, so the music comes back with its disk.
//
//   tunes [--stream] [<song.wav | dir> ...]      default: /tmp/po/tunes
#include "common/priorities.h"
#include "common/proto.h"
#include "common/wav.h"
#include "qnx/qnx.hpp"
#include "qnx/snd.hpp"

#include <algorithm>
#include <arpa/inet.h>
#include <cerrno>
#include <cstdlib>
#include <cstring>
#include <dirent.h>
#include <netinet/in.h>
#include <string>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/neutrino.h>
#include <unistd.h>
#include <vector>

namespace {

namespace proto = po::proto;
using po::core::Block;
using po::core::kBlockPeriodNs;
using po::core::kBlockSamples;

constexpr unsigned kUserUid = 1000;      // proto.h: tunes runs as user 1000
constexpr char kDefaultDir[] = "/tmp/po/tunes";
// About -14 dB while the warning is up. Only the duck test's red run builds a mutant with
// another value (-DPO_TUNES_DUCK_GAIN=1.0f: no duck, tests/target/po_q2_duck.sh).
#ifndef PO_TUNES_DUCK_GAIN
#define PO_TUNES_DUCK_GAIN 0.2f
#endif
constexpr float kDuckGain = PO_TUNES_DUCK_GAIN;
constexpr std::size_t kSinkBlocks = 16;  // about 1 s queued for the Mac sink
constexpr std::uint64_t kRetryBlocks = 32;  // --stream: blocks between tries after a failure

struct Song {
  std::string path;
  std::vector<std::int16_t> pcm;
};

struct State {
  po::qnx::Log log;
  po::qnx::Channel ch;
  po::qnx::PulseTimer tick;
  proto::Ring* ref = nullptr;
  const proto::Dir* dir = nullptr;
  std::vector<Song> songs;
  std::size_t song = 0, pos = 0;
  float gain = 1.0f;
  bool ducked = false;
  std::int64_t t0 = 0;
  std::uint64_t done = 0;
  // --stream
  bool stream = false;
  std::vector<std::string> args;   // the songs and folders as given, scanned again on a retry
  std::vector<std::string> paths;  // the playlist (file paths)
  po::wav::Stream cur;
  std::size_t idx = 0;
  bool silent = false;             // true from a failure until a song plays again
  std::uint64_t retry_at = 0;      // the block count at which to try again
  std::uint64_t silent_blocks = 0; // blocks with nothing to play since the last failure
} g;

struct Sink {
  po::qnx::PiMutex mu;
  std::int16_t buf[kSinkBlocks][kBlockSamples];
  std::size_t head = 0, size = 0;
  std::uint64_t dropped = 0;
  char where[64] = "";
} g_sink, g_snd;

void add_path(const std::string& p) {
  struct stat st{};
  if (stat(p.c_str(), &st) != 0) {
    g.log.error("no such song or folder: %s", p.c_str());
    return;
  }
  if (S_ISDIR(st.st_mode)) {
    std::vector<std::string> names;
    if (DIR* d = opendir(p.c_str())) {
      while (dirent* e = readdir(d)) {
        const std::string n = e->d_name;
        if (n.size() > 4 && n.compare(n.size() - 4, 4, ".wav") == 0) names.push_back(p + "/" + n);
      }
      closedir(d);
    }
    std::sort(names.begin(), names.end());
    for (const auto& n : names) add_path(n);
    return;
  }
  Song s{p, {}};
  if (const char* err = po::wav::load(p.c_str(), s.pcm, po::wav::kSongMaxBytes)) {
    g.log.error("song %s: %s", p.c_str(), err);
    return;
  }
  if (s.pcm.size() < kBlockSamples) return;
  g.log.info("song %s: %zu samples", p.c_str(), s.pcm.size());
  g.songs.push_back(std::move(s));
}

// --stream: the playlist is file paths only; nothing is read until a song plays. A scan (at
// start, and on a retry after a failure) allocates; that is allowed here, because the stereo
// is never on the warning path and may stall.
void scan_stream_paths() {
  g.paths.clear();
  for (const auto& p : g.args) {
    struct stat st{};
    if (stat(p.c_str(), &st) != 0) continue;
    if (!S_ISDIR(st.st_mode)) {
      g.paths.push_back(p);
      continue;
    }
    std::vector<std::string> names;
    if (DIR* d = opendir(p.c_str())) {
      while (dirent* e = readdir(d)) {
        const std::string n = e->d_name;
        if (n.size() > 4 && n.compare(n.size() - 4, 4, ".wav") == 0) names.push_back(p + "/" + n);
      }
      closedir(d);
    }
    std::sort(names.begin(), names.end());
    g.paths.insert(g.paths.end(), names.begin(), names.end());
  }
  if (g.idx >= g.paths.size()) g.idx = 0;
}

void go_silent(const char* why, int err) noexcept {
  if (!g.silent) {
    g.log.error("media: %s (errno=%d %s); the stereo is silent until its songs can be read again", why, err,
                std::strerror(err));
    po::qnx::trace_event(proto::kTraceMedia, "tunes media lost");
    g.silent_blocks = 0;
  }
  g.silent = true;
  g.retry_at = g.done + kRetryBlocks;
}

// Opens the next song that opens, starting at g.idx. False when none does. After a failure
// the stereo counts as back only when a read gives samples (fill_stream), not on an open.
bool open_next() noexcept {
  if (g.done < g.retry_at) return false;
  if (g.paths.empty()) scan_stream_paths();
  for (std::size_t k = 0; k < g.paths.size(); ++k) {
    const std::size_t i = (g.idx + k) % g.paths.size();
    if (po::wav::open_stream(g.paths[i].c_str(), g.cur) == nullptr) {
      g.idx = i;
      if (!g.silent) g.log.info("playing %s", g.paths[i].c_str());
      return true;
    }
  }
  const int e = errno;
  g.paths.clear();  // scan the folders again on the next try: the media may come back changed
  go_silent("no song could be opened", e ? e : ENOENT);
  return false;
}

// --stream: fills one block from the current song's file. Returns the samples read; the rest
// of the block stays silent.
std::size_t fill_stream(std::int16_t* out) noexcept {
  std::size_t n = 0;
  for (int songs_ended = 0; n < kBlockSamples && songs_ended < 4;) {
    if (g.cur.fd == -1 && !open_next()) break;
    const long r = po::wav::read_stream(g.cur, out + n, kBlockSamples - n);
    if (r < 0) {
      // A song that opens but cannot be read is passed over, so one bad file cannot keep
      // the whole playlist silent.
      const int e = errno;
      po::wav::close_stream(g.cur);
      if (!g.paths.empty()) g.idx = (g.idx + 1) % g.paths.size();
      go_silent("a read failed", e);
      break;
    }
    if (r == 0) {  // the song ended: the next one
      po::wav::close_stream(g.cur);
      g.idx = g.paths.empty() ? 0 : (g.idx + 1) % g.paths.size();
      ++songs_ended;
      continue;
    }
    if (g.silent) {
      g.log.info("media: back after %llu silent blocks; playing %s",
                 static_cast<unsigned long long>(g.silent_blocks), g.paths.empty() ? "?" : g.paths[g.idx].c_str());
      po::qnx::trace_event(proto::kTraceMedia, "tunes media back");
      g.silent = false;
    }
    n += static_cast<std::size_t>(r);
  }
  if (n == 0) ++g.silent_blocks;
  return n;
}

void queue_block(Sink& q, const Block& b) noexcept {
  if (q.where[0] == '\0') return;
  q.mu.lock();
  if (q.size == kSinkBlocks) {  // the output is behind: drop the oldest, never wait
    q.head = (q.head + 1) % kSinkBlocks;
    --q.size;
    ++q.dropped;
  }
  std::memcpy(q.buf[(q.head + q.size) % kSinkBlocks], b.samples, sizeof b.samples);
  ++q.size;
  q.mu.unlock();
}

void to_sink(const Block& b) noexcept {
  queue_block(g_sink, b);
  queue_block(g_snd, b);
}

// PO_SND: plays the queued blocks through io-snd (16 kHz mono; the plug device converts).
void* snd_main(void*) {
  static std::int16_t out[kSinkBlocks][kBlockSamples];
  po::qnx::SndPcm pcm;
  bool told = false;
  std::uint64_t xruns = 0;
  for (;;) {
    if (!pcm.is_open()) {
      const int e = pcm.open(g_snd.where, false, 1, 16000, 200'000);
      if (e != 0) {
        if (!told) {
          g.log.info("snd %s not available rc=%d (%s); retrying every 2 s", g_snd.where, e,
                     po::qnx::SndPcm::error_text(e));
        }
        told = true;
        sleep(2);
        continue;
      }
      told = false;
      xruns = 0;
      g.log.info("snd %s open: the stereo plays through io-snd", g_snd.where);
    }
    g_snd.mu.lock();
    const std::size_t n = g_snd.size;
    for (std::size_t i = 0; i < n; ++i) std::memcpy(out[i], g_snd.buf[(g_snd.head + i) % kSinkBlocks], sizeof out[i]);
    g_snd.head = (g_snd.head + n) % kSinkBlocks;
    g_snd.size = 0;
    g_snd.mu.unlock();
    if (n == 0) {
      usleep(16'000);
      continue;
    }
    for (std::size_t i = 0; i < n; ++i) {
      const long w = pcm.write(out[i], kBlockSamples);
      if (w < 0) {
        const int e = static_cast<int>(-w);
        g.log.info("snd %s lost rc=%d (%s); reopening", g_snd.where, e, po::qnx::SndPcm::error_text(e));
        pcm.close();
        break;
      }
    }
    if (pcm.overruns() != xruns) {
      xruns = pcm.overruns();
      g.log.info("snd %s: playback underrun, recovered (%llu so far)", g_snd.where, static_cast<unsigned long long>(xruns));
    }
  }
}

void* sink_main(void*) {
  char host[64];
  std::strncpy(host, g_sink.where, sizeof host - 1);
  host[sizeof host - 1] = '\0';
  char* colon = std::strrchr(host, ':');
  if (!colon) return nullptr;
  *colon = '\0';
  sockaddr_in sa{};
  sa.sin_family = AF_INET;
  sa.sin_port = htons(static_cast<std::uint16_t>(std::atoi(colon + 1)));
  if (inet_pton(AF_INET, host, &sa.sin_addr) != 1) return nullptr;
  static std::int16_t out[kSinkBlocks][kBlockSamples];
  int fd = -1;
  bool told = false;
  for (;;) {
    if (fd == -1) {
      fd = socket(AF_INET, SOCK_STREAM, 0);
      if (fd != -1 && connect(fd, reinterpret_cast<sockaddr*>(&sa), sizeof sa) == 0) {
        static const char head[9] = {'P', 'O', 'P', 'C', 'M', '0', '0', '1', 1};
        if (send(fd, head, sizeof head, 0) == static_cast<ssize_t>(sizeof head)) {
          g.log.info("sink %s connected", g_sink.where);
          told = false;
        } else {
          close(fd);
          fd = -1;
        }
      } else {
        if (fd != -1) close(fd);
        fd = -1;
        if (!told) g.log.info("sink %s not reachable (errno=%d); retrying every 2 s", g_sink.where, errno);
        told = true;
        sleep(2);
        continue;
      }
    }
    g_sink.mu.lock();
    const std::size_t n = g_sink.size;
    for (std::size_t i = 0; i < n; ++i) std::memcpy(out[i], g_sink.buf[(g_sink.head + i) % kSinkBlocks], sizeof out[i]);
    g_sink.head = (g_sink.head + n) % kSinkBlocks;
    g_sink.size = 0;
    g_sink.mu.unlock();
    bool ok = true;
    for (std::size_t i = 0; i < n && ok; ++i) {
      ok = send(fd, out[i], sizeof out[i], 0) == static_cast<ssize_t>(sizeof out[i]);
    }
    if (!ok) {
      g.log.info("sink %s lost (errno=%d)", g_sink.where, errno);
      close(fd);
      fd = -1;
      continue;
    }
    usleep(32'000);
  }
}

void play(std::int64_t stamp) noexcept {
  static Block b;
  std::memset(&b, 0, sizeof b);
  const bool duck = g.dir && g.dir->duck.load(std::memory_order_acquire) != 0;
  if (duck != g.ducked) {
    g.log.info("duck %s", duck ? "on: the warning is up" : "off");
    po::qnx::trace_event(proto::kTraceDuck, duck ? "tunes duck on" : "tunes duck off");
    g.ducked = duck;
  }
  const float target = duck ? kDuckGain : 1.0f;
  if (g.stream) {
    static std::int16_t raw[kBlockSamples];
    std::memset(raw, 0, sizeof raw);
    if (fill_stream(raw) == 0) g.ref->h.underruns.fetch_add(1, std::memory_order_relaxed);
    const float step = (target - g.gain) / static_cast<float>(kBlockSamples);
    for (std::size_t i = 0; i < kBlockSamples; ++i) {
      g.gain += step;
      b.samples[i] = static_cast<std::int16_t>(std::clamp(static_cast<float>(raw[i]) * g.gain, -32768.0f, 32767.0f));
    }
    g.gain = target;
  } else if (!g.songs.empty()) {
    const float step = (target - g.gain) / static_cast<float>(kBlockSamples);
    for (std::size_t i = 0; i < kBlockSamples; ++i) {
      const Song& s = g.songs[g.song];
      g.gain += step;
      const float v = static_cast<float>(s.pcm[g.pos]) * g.gain;
      b.samples[i] = static_cast<std::int16_t>(std::clamp(v, -32768.0f, 32767.0f));
      if (++g.pos >= s.pcm.size()) {
        g.pos = 0;
        g.song = (g.song + 1) % g.songs.size();
      }
    }
    g.gain = target;
  } else {
    g.ref->h.underruns.fetch_add(1, std::memory_order_relaxed);
  }
  b.seq = g.ref->h.next.load(std::memory_order_relaxed);
  b.stamp_ns = stamp;
  proto::ring_write(*g.ref, b, 0, proto::kSrcReplay);
  to_sink(b);
}

void on_tick() noexcept {
  const std::int64_t now = po::qnx::now_ns();
  const std::uint64_t due = static_cast<std::uint64_t>((now - g.t0) / kBlockPeriodNs);
  if (due > g.done + 4) {
    // Starved or stopped: a real stereo would have gone quiet, so skip ahead instead of
    // writing a burst of old audio. The listener's reference sees the gap.
    g.log.info("tunes behind by %llu blocks; skipping ahead", static_cast<unsigned long long>(due - g.done));
    g.done = due - 1;
  }
  while (g.done < due) {
    ++g.done;
    play(g.t0 + static_cast<std::int64_t>(g.done) * kBlockPeriodNs);
  }
}

} // namespace

int main(int argc, char** argv) {
  const int prio = po::prio::pick(po::prio::kTunes);
  const int pe = po::qnx::set_fifo(prio);
  g.log.init("tunes");
  int err = 0;
  po::qnx::ShmInfo in{};
  g.ref = po::qnx::create_ring(proto::kRefRing, err, &in);
  if (!g.ref) {
    if (err == EPERM) {
      g.log.error("ALERT %s is owned by uid %u mode %o, not root 0644: refusing to write it", proto::kRefRing,
                  in.owner, in.mode);
    } else {
      g.log.error("create_ring %s errno=%d (start tunes as root)", proto::kRefRing, err);
    }
    return 1;
  }
  g.ref->h.writer_pid.store(getpid());
  g.dir = po::qnx::open_dir(false, err, &in);
  if (!g.dir) g.log.error("/po_dir not readable (errno=%d): no duck", err);
  const int ce = po::qnx::make_channel(g.ch, 0, nullptr);
  if (ce != 0) {
    g.log.error("channel errno=%d", ce);
    return 1;
  }
  // An output thread starts only with a working mutex on its queue.
  const auto start_output = [](Sink& q, pthread_t& t, void* (*fn)(void*)) {
    if (q.where[0] == '\0') return 0;
    return q.mu.ok() ? po::qnx::start_thread(t, po::prio::pick(po::prio::kTunesNet), fn, nullptr) : EINVAL;
  };
  if (const char* s = std::getenv("PO_SINK")) std::strncpy(g_sink.where, s, sizeof g_sink.where - 1);
  pthread_t net{};
  const int ne = start_output(g_sink, net, sink_main);
  if (ne != 0) {
    g.log.error("sink %s: its thread failed to start errno=%d; the stereo is not streamed", g_sink.where, ne);
    g_sink.where[0] = '\0';  // nothing would ever drain the queue
  }
  if (const char* s = std::getenv("PO_SND")) std::strncpy(g_snd.where, s, sizeof g_snd.where - 1);
  pthread_t snd{};
  const int se = start_output(g_snd, snd, snd_main);
  if (se != 0) {
    // Nothing would ever drain the queue: say so, and stop queueing for an output that cannot
    // play. The stereo itself (the reference ring) goes on.
    g.log.error("snd %s: playback thread failed to start errno=%d; the stereo does not play through io-snd",
                g_snd.where, se);
    g_snd.where[0] = '\0';
  }
  const int dr = po::qnx::drop_privileges(kUserUid, nullptr, "/dev/tunes_probe", g.log);
  if (dr != 0) {
    g.log.error("privilege drop failed rc=%d", dr);
    return 1;
  }
  int first = 1;
  if (argc > 1 && std::strcmp(argv[1], "--stream") == 0) {
    g.stream = true;
    first = 2;
  }
  for (int i = first; i < argc; ++i) g.args.emplace_back(argv[i]);
  if (g.args.empty()) g.args.emplace_back(kDefaultDir);
  if (g.stream) {
    scan_stream_paths();
  } else {
    for (const auto& a : g.args) add_path(a);
  }
  g.log.info("tunes pid=%d prio=%d set_fifo=%d uid=%d songs=%zu mode=%s sink=%s sink_thread=%d snd=%s snd_thread=%d",
             getpid(), prio, pe, getuid(), g.stream ? g.paths.size() : g.songs.size(), g.stream ? "stream" : "loaded",
             g_sink.where[0] ? g_sink.where : "none", ne, g_snd.where[0] ? g_snd.where : "none", se);
  g.t0 = po::qnx::now_ns();
  const int te = g.tick.arm(g.ch.self_coid, proto::kPulseTick, prio, kBlockPeriodNs);
  if (te != 0) {
    g.log.error("tick timer errno=%d", te);
    return 1;
  }
  for (;;) {
    _pulse p{};
    const rcvid_t rcvid = MsgReceive(g.ch.chid, &p, sizeof p, nullptr);  // 64-bit in QNX 8
    if (rcvid == -1) continue;
    if (rcvid != 0) {
      MsgError(rcvid, ENOSYS);
      continue;
    }
    if (p.code == proto::kPulseTick) on_tick();
  }
}
