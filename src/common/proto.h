// Wire formats shared by the Pull Over QNX processes: shared-memory rings, pulse codes,
// messages and devctl commands. QNX only; the portable core never includes this file.
#pragma once

#include "common/slot.h"
#include "core/audio.hpp"

#include <atomic>
#include <cstdint>
#include <cstring>
#include <devctl.h>
#include <sys/iomsg.h>
#include <sys/neutrino.h>

namespace po::proto {

// ---- Shared-memory block rings (/dev/shmem) --------------------------------------------
// One writer, any number of readers. Each slot is a seqlock: the writer stores an odd
// version, copies the block, then stores the even version 2 * seq + 2. A reader accepts a
// copy only if the version was that even value both before and after the copy.
inline constexpr char kMicRing[] = "/po_mic";  // written by mic, read by listener and classifier
inline constexpr char kRefRing[] = "/po_ref";  // written by tunes: what the stereo is playing
inline constexpr std::uint32_t kRingMagic = 0x504f5247;  // "PORG"
inline constexpr std::uint32_t kRingVersion = 1;
inline constexpr std::size_t kRingSlots = 64;  // about 4 s of 64 ms blocks

enum Source : std::uint32_t { kSrcNone = 0, kSrcLive = 1, kSrcReplay = 2, kSrcMixed = 3 };
// NONE: no input is arriving (no source selected, or the source went quiet). Clients show
// "No input" (docs/STATE-PROTOCOL.md).
inline const char* source_name(std::uint32_t s) noexcept {
  return s == kSrcReplay ? "REPLAY" : s == kSrcMixed ? "MIXED" : s == kSrcLive ? "LIVE" : "NONE";
}

struct RingHeader {
  std::uint32_t magic;
  std::uint32_t version;
  std::atomic<std::uint64_t> next;        // next sequence number the writer will use
  std::atomic<std::int32_t> writer_pid;   // so a restart shows as a new pid
  std::atomic<std::uint32_t> source;      // Source of the newest block
  std::atomic<std::uint64_t> underruns;   // ticks with no input block (mic) or nothing to play (tunes)
  std::atomic<std::uint64_t> replay_end;  // mic: last seq of the current replay clip, 0 if none
};

struct alignas(64) RingSlot {
  std::atomic<std::uint64_t> ver;
  std::uint32_t epoch;  // changes when the writer switches source: a new audio stream starts
  std::uint32_t source; // Source of this block
  core::Block block;
};

struct Ring {
  RingHeader h;
  RingSlot slot[kRingSlots];
};

inline void ring_write(Ring& r, const core::Block& b, std::uint32_t epoch = 0, std::uint32_t source = 0) noexcept {
  RingSlot& s = r.slot[b.seq % kRingSlots];
  s.ver.store(2 * b.seq + 1, std::memory_order_relaxed);
  std::atomic_thread_fence(std::memory_order_release);
  s.epoch = epoch;
  s.source = source;
  std::memcpy(&s.block, &b, sizeof b);
  s.ver.store(2 * b.seq + 2, std::memory_order_release);
  r.h.next.store(b.seq + 1, std::memory_order_release);
}

// Copies block `seq` into `out`. False if it is not written yet, was overwritten, or was torn.
inline bool ring_read(const Ring& r, std::uint64_t seq, core::Block& out, std::uint32_t* epoch = nullptr,
                      std::uint32_t* source = nullptr) noexcept {
  const RingSlot& s = r.slot[seq % kRingSlots];
  const std::uint64_t want = 2 * seq + 2;
  if (s.ver.load(std::memory_order_acquire) != want) return false;
  if (epoch) *epoch = s.epoch;
  if (source) *source = s.source;
  std::memcpy(&out, &s.block, sizeof out);
  std::atomic_thread_fence(std::memory_order_acquire);
  return s.ver.load(std::memory_order_relaxed) == want && out.seq == seq;
}

// ---- Identities ------------------------------------------------------------------------
// mic and listener run as the warning-path uid. Only that uid (and root) may open
// /dev/pullover for writing, and only the pid listed in /po_dir (writable by root alone) is
// accepted as its writer. mic and listener share the uid because a pulse across uids is
// refused (spike S0 probe 1).
// pullover runs as its own uid; bridge, classifier and tunes as the ordinary user 1000.
inline constexpr unsigned kWarnUid = 1001;
inline constexpr unsigned kStateUid = 1002;
inline constexpr unsigned kUserUid = 1000;  // ordinary processes: bridge, classifier, tunes, gate

// ---- Names, pulse codes and messages -----------------------------------------------------
inline constexpr char kListenerName[] = "po_listener";  // name_attach by listener
inline constexpr char kTunesName[] = "po_tunes";        // name_attach by tunes

// Our own events in the QNX kernel trace (tracelogger, user class, string events;
// po::qnx::trace_event). Each is sent when its state changes. Only their order and counts
// are published; trace time stamps stay private (QNX licence 4.6(i)).
inline constexpr int kTraceListener = 400;  // "listener <ALERT STATE>"
inline constexpr int kTracePullover = 401;  // "pullover <PUBLISHED STATE>"
inline constexpr int kTraceDuck = 402;      // "tunes duck on" / "tunes duck off"
inline constexpr int kTraceMedia = 403;     // "tunes media lost" / "tunes media back"

// Where to reach the listener and the stereo. Senders on the warning path ConnectAttach to
// the pid and chid published here instead of name_open: ConnectAttach sends no message, so a
// stopped receiver can never block the sender.
inline constexpr char kDir[] = "/po_dir";
// The bridge's key: a random 16 bytes the bridge writes at start (as root, after it has bound
// its port) and sends in every side request; pullover accepts a side request from uid 1000
// only with that key. Owned by pullover's uid, mode 0400: no ordinary process can read it,
// so knowing it proves the caller is the bridge that wrote it, not a process that happens
// to have its pid. po_shm_init creates it (empty) at boot.
inline constexpr char kBridgeKey[] = "/po_bkey";
inline constexpr std::size_t kKeyLen = 16;
// The bridge's key, bound to the pid of the bridge that wrote it (Codex round 3): a key
// copied out of a bridge is no use to any other process, and once that bridge has died no
// process has its pid until the number is reused. Written as a seqlock: `seq` is odd while
// the bridge writes, and a reader keeps only a copy read between two equal even values.
// Every field is atomic (Codex round 4), so the reads that overlap a write are relaxed
// atomic loads, not a data race; the fences order them (the seqlock pattern of WG21 P1478).
struct BridgeKey {
  std::atomic<std::uint32_t> seq;
  std::atomic<std::int32_t> pid;           // the bridge that wrote `key`; 0 with an all-zero key
  std::atomic<std::uint8_t> key[kKeyLen];  // all zero: no usable key (no bridge yet, or no randomness)
};
// Writes pid and key as one change. key == nullptr writes the all-zero key and pid 0.
inline void key_publish(BridgeKey& k, std::int32_t pid, const std::uint8_t* key) noexcept {
  const std::uint32_t s = k.seq.load(std::memory_order_relaxed);
  k.seq.store(s | 1u, std::memory_order_relaxed);
  std::atomic_thread_fence(std::memory_order_release);
  k.pid.store(key ? pid : 0, std::memory_order_relaxed);
  for (std::size_t i = 0; i < kKeyLen; ++i) k.key[i].store(key ? key[i] : 0, std::memory_order_relaxed);
  k.seq.store((s | 1u) + 1, std::memory_order_release);
}
// A consistent copy of pid and key, or false while a write is in progress or was torn.
inline bool key_read(const BridgeKey& k, std::int32_t& pid, std::uint8_t* key) noexcept {
  const std::uint32_t s1 = k.seq.load(std::memory_order_acquire);
  if (s1 & 1u) return false;
  pid = k.pid.load(std::memory_order_relaxed);
  for (std::size_t i = 0; i < kKeyLen; ++i) key[i] = k.key[i].load(std::memory_order_relaxed);
  std::atomic_thread_fence(std::memory_order_acquire);
  return k.seq.load(std::memory_order_relaxed) == s1;
}
inline constexpr std::uint32_t kDirMagic = 0x504f4452;  // "PODR"
struct DirEntry {
  std::atomic<std::int32_t> pid;
  std::atomic<std::int32_t> chid;
};
// classifier: the one classifier the listener accepts (pid and generation, common/slot.h).
// The classifier publishes it while still root, unmaps /po_dir, then drops to uid 1000, so
// it keeps no write access; an ordinary process cannot name itself here. The listener
// clears the slot when procmgr reports that pid dead.
struct Dir {
  std::uint32_t magic;
  DirEntry listener;
  DirEntry tunes;
  ClassifierSlot classifier;
  // listener -> tunes: 1 while the warning is up (SIREN or CLEARING). A shared flag, not a
  // pulse: listener (uid 1001) and tunes (uid 1000) differ, and a pulse across uids is
  // refused (spike S0). tunes reads it every tick; the warning path never waits for tunes.
  std::atomic<std::uint32_t> duck;
  // The bridge: its pid and a generation (common/slot.h), published by the stack's bridge
  // (port 8080) while still root; it then unmaps /po_dir and drops to uid 1000. pullover
  // takes a side request only from this pid or from root, and once it sees this pid die it
  // refuses the entry until a bridge publishes a new generation, so a process that later
  // holds the dead bridge's pid number is not taken for the bridge.
  ClassifierSlot bridge;
};

inline constexpr int kPulseBlock = _PULSE_CODE_MINAVAIL + 1;  // mic -> listener: a block is in the ring
inline constexpr int kPulseTick = _PULSE_CODE_MINAVAIL + 2;   // a process's own 64 ms timer
// _PULSE_CODE_MINAVAIL + 3 was the duck pulse; the duck is now Dir::duck (uid rule above).
inline constexpr int kPulseDeath = _PULSE_CODE_MINAVAIL + 4;  // procmgr: a process died (value = pid)

inline constexpr std::uint16_t kMsgHello = _IO_MAX + 0x10;  // classifier -> listener: I am running
inline constexpr std::uint16_t kMsgHint = _IO_MAX + 0x11;   // classifier -> listener: window verdict

struct HintMsg {
  std::uint16_t type;     // kMsgHint or kMsgHello
  std::uint16_t siren;    // 1 when the window margin is above the model threshold
  std::int32_t margin;    // logit[1] - logit[0]
  std::uint64_t mic_seq;  // hint: newest mic block inside the judged window;
                          // hello: the generation published in /po_dir (common/slot.h)
  std::uint32_t epoch;    // hint: the mic stream (ring epoch) that window came from
  std::uint32_t pad;
};

// ---- /dev/pullover ---------------------------------------------------------------------
inline constexpr std::uint32_t kStateMagic = 0x504f5354;  // "POST"
inline constexpr std::uint32_t kStateVersion = 1;

// Published states. The first six match core::AlertState in order.
enum Pub : std::uint8_t {
  kInconclusive = 0, kListening, kSiren, kClearing, kNoSound, kHeld, kRestarting, kStateDown
};
inline const char* pub_name(unsigned s) noexcept {
  static const char* const k[] = {"INCONCLUSIVE", "LISTENING", "SIREN", "CLEARING",
                                  "NO_SOUND", "HELD", "RESTARTING", "STATE_DOWN"};
  return s < 8 ? k[s] : "STATE_DOWN";
}
enum Ai : std::uint8_t { kAiOn = 0, kAiOff = 1, kAiOffline = 2 };
inline const char* ai_name(unsigned a) noexcept { return a == kAiOn ? "ON" : a == kAiOff ? "OFF" : "OFFLINE"; }
inline const char* pattern_name(unsigned p) noexcept {
  static const char* const k[] = {"none", "wail", "yelp", "hilo"};
  return p < 4 ? k[p] : "none";
}
inline const char* ref_name(unsigned r) noexcept { return r == 0 ? "OK" : r == 1 ? "LOST" : "NONE"; }
// The trend (core::Trend, same order). Shown only under SIREN and CLEARING; it never changes a state.
enum TrendCode : std::uint8_t { kTrendUnknown = 0, kTrendCloser, kTrendPassing, kTrendSteady };
inline const char* trend_name(unsigned t) noexcept {
  static const char* const k[] = {"unknown", "closer", "passing", "steady"};
  return t < 4 ? k[t] : "unknown";
}

// listener -> pullover, once per judged block and once per timeout tick.
struct StateUpdate {
  std::uint32_t magic;
  std::uint32_t version;
  std::uint8_t state;    // core::AlertState
  std::uint8_t pattern;  // core::Pattern
  std::uint8_t ref;      // core::RefStatus
  std::uint8_t ai;       // Ai
  std::uint8_t source;   // Source
  std::uint8_t refgate;  // 1 when the residual gate is on
  std::uint8_t from_block;  // 1: judged a new block; 0: a timer check with no new block
  std::uint8_t trend;       // TrendCode: an observer of the state, never an input to it
  std::uint64_t mic_seq;        // newest block judged
  std::int64_t last_block_ns;   // its stamp (CLOCK_MONOTONIC)
  std::uint64_t age_ms;         // core's age at that judgment
  std::int32_t mic_pid;
  std::int32_t classifier_pid;  // 0 when no classifier is connected
  std::int32_t tunes_pid;       // 0 when no stereo reference ring
  std::int32_t pad2;
  std::uint64_t blocks;   // blocks judged since start
  std::uint64_t late;     // PREREG late blocks (judged > 2 block periods after the stamp)
  std::uint64_t dropped;  // PREREG dropped blocks (gaps in the sequence)
  std::uint64_t hints;    // classifier hints accepted
  float score;
  float pad3;
};

// pullover -> readers (devctl), the same facts the JSON from read() carries.
struct StateView {
  std::uint32_t magic;
  std::uint32_t version;
  std::uint64_t seq;       // publication counter, per boot_id
  char boot_id[12];
  std::uint8_t state;      // Pub
  std::uint8_t pattern, ref, ai, source, side;  // side: 0 right, 1 left
  std::uint8_t block_state;  // the state judged on block mic_seq (pullctl replay verdicts use this)
  std::uint8_t refgate;
  std::uint8_t trend;        // TrendCode; kTrendUnknown unless the state is SIREN or CLEARING
  std::uint64_t since_ms;
  std::uint64_t age_ms;
  std::uint64_t mic_seq;
  std::int32_t pid_mic, pid_listener, pid_pullover, pid_classifier, pid_tunes, pad2;
  std::uint64_t blocks, late, dropped, hints;
};

// What can be said before pullover has given a single state: nothing was read, so the AI check
// and the stereo reference are not claimed to work (a zeroed view would say ON and OK).
inline StateView unread_view() noexcept {
  StateView v{};
  v.state = kStateDown;
  v.ref = 2;  // NONE
  v.ai = kAiOffline;
  return v;
}

// The trend a client may show: unknown unless the published state is SIREN or CLEARING (a
// STATE_DOWN or HELD view built from the last good one must not carry its trend).
inline unsigned shown_trend(const StateView& v) noexcept {
  return v.state == kSiren || v.state == kClearing ? v.trend : static_cast<unsigned>(kTrendUnknown);
}

struct SideRequest {  // bridge -> pullover: a request, never a command
  std::uint8_t side;  // in: 0 right, 1 left
  std::uint8_t accepted;  // out
  char reason[62];        // out
  std::uint8_t key[16];   // in: the bridge's key (BridgeKey); root's requests need none
};

#define DCMD_PO_UPDATE __DIOT(_DCMD_MISC, 0x60, po::proto::StateUpdate)
#define DCMD_PO_GET __DIOF(_DCMD_MISC, 0x61, po::proto::StateView)
#define DCMD_PO_SIDE __DIOTF(_DCMD_MISC, 0x62, po::proto::SideRequest)

// ---- /dev/mic --------------------------------------------------------------------------
// kMicTcp reads host/stream.py (a "POPCM001" header, then PCM). kMicGate reads raw PCM from
// the Rust gate (pogate) on loopback: the gate checks each frame and drops its label, so
// the label comes from MicSource::live. kMicSnd captures from QNX's sound stack (io-snd,
// libasound; path is the ALSA device, hw:0,1 for the virtio card's capture): what reaches
// the sound card can be a microphone or a played file, so its label also comes from
// MicSource::live.
enum MicKind : std::uint8_t { kMicNone = 0, kMicWav = 1, kMicTcp = 2, kMicGate = 3, kMicSnd = 4 };
// The only devices a sound source may name: card 0's capture devices, hw:0,N or plughw:0,N.
inline bool snd_device_ok(const char* d) noexcept {
  const char* p = d;
  if (p[0] == 'p' && p[1] == 'l' && p[2] == 'u' && p[3] == 'g') p += 4;
  return p[0] == 'h' && p[1] == 'w' && p[2] == ':' && p[3] == '0' && p[4] == ',' && p[5] >= '0' && p[5] <= '9' &&
         p[6] == '\0';
}
// The only address a gate source may read: the gate's own forward port on loopback. The
// gate source has no frame checks of its own, so any other peer would skip the gate's.
inline constexpr char kGateHost[] = "127.0.0.1";
inline constexpr std::uint16_t kGatePort = 7072;

struct MicSource {     // pullctl -> mic
  std::uint8_t kind;   // MicKind
  std::uint8_t mix;    // 1: add the stereo reference into the feed (labelled MIXED)
  std::uint8_t loop;   // 1: repeat the clip until the source changes
  std::uint8_t live;   // kMicGate and kMicSnd only: 1 labels the feed LIVE, 0 (default) REPLAY
  std::int32_t rc;     // out: 0 or an errno value
  std::uint64_t first_seq;  // out: seq of the clip's first block
  std::uint64_t blocks;     // out: clip length in blocks
  char path[192];
};

struct MicStatus {
  std::uint8_t kind, mix, pad[2];
  std::int32_t pid;
  std::uint64_t next_seq, underruns, replay_end, net_bytes;
};

#define DCMD_MIC_SOURCE __DIOTF(_DCMD_MISC, 0x70, po::proto::MicSource)
#define DCMD_MIC_STATUS __DIOF(_DCMD_MISC, 0x71, po::proto::MicStatus)

} // namespace po::proto
