// Thin wrappers over the QNX 8.0 calls the Pull Over processes share. Each wrapper keeps
// the QNX call visible at the call site's level of detail and returns errno values instead
// of throwing. Implementations: channel.cpp, deadline.cpp, pulse_timer.cpp, sched.cpp,
// shm.cpp, slog2.cpp, ability.cpp, death.cpp, trace.cpp.
#pragma once

#include "common/proto.h"

#include <cstdint>
#include <pthread.h>
#include <sys/iofunc.h>  // before dispatch.h, so RESMGR_OCB_T is iofunc_ocb_t
#include <sys/dispatch.h>
#include <sys/slog2.h>

namespace po::qnx {

// ---- sched.cpp -------------------------------------------------------------------------
// SCHED_FIFO at `prio` for the calling thread. Returns 0 or an errno value. SLM starts
// children round-robin (spike S0 item 7), so every process calls this itself.
int set_fifo(int prio) noexcept;
int current_priority() noexcept;
std::int64_t now_ns() noexcept;  // CLOCK_MONOTONIC

// The next blocking kernel call (send or reply phase) gives up after `ns` with ETIMEDOUT.
// Every call from a higher-priority process into a lower-priority one is bounded this way,
// so a stopped server can never hold the warning path.
int bound_next_call(std::int64_t ns) noexcept;

// A mutex with priority inheritance: a low-priority holder is raised while a high-priority
// thread waits for it.
class PiMutex {
 public:
  PiMutex() noexcept;
  ~PiMutex();
  PiMutex(const PiMutex&) = delete;
  PiMutex& operator=(const PiMutex&) = delete;
  // A mutex that could not be made is never locked: the owner must check ok() and start no
  // second thread on what it guards.
  void lock() noexcept {
    if (ok_) pthread_mutex_lock(&m_);
  }
  void unlock() noexcept {
    if (ok_) pthread_mutex_unlock(&m_);
  }
  bool ok() const noexcept { return ok_; }

 private:
  pthread_mutex_t m_{};
  bool ok_ = false;
};

// Starts a thread with an explicit SCHED_FIFO priority (PTHREAD_EXPLICIT_SCHED).
int start_thread(pthread_t& t, int prio, void* (*fn)(void*), void* arg) noexcept;

// ---- channel.cpp -----------------------------------------------------------------------
struct Channel {
  int chid = -1;
  int self_coid = -1;            // side-channel connection to ourselves (timers, procmgr events)
  name_attach_t* name = nullptr; // when attached under /dev/name/local
};
// ChannelCreate(flags), a side-channel coid to it, and name_attach(name) when name is set.
int make_channel(Channel& ch, unsigned flags, const char* name) noexcept;
// A dispatch handle for a resource manager, on a channel without _NTO_CHF_UNBLOCK. When a
// client's deadline passes while we hold its message (for example we were stopped), the
// kernel releases the client at once instead of asking us first.
//
// Only for a server with ONE receiving thread that replies to each message before it
// receives the next (no _RESMGR_NOREPLY, no thread pool). Then a released client's old
// rcvid can never name a newer message: the client's next message is not received until
// the old one is replied to, and MsgReply to a thread that is not REPLY-blocked fails
// with ESRCH. A server that defers replies or receives on several threads must keep
// _NTO_CHF_UNBLOCK and handle unblock pulses instead.
// extra_flags: for example _NTO_CHF_FIXED_PRIORITY, so every message is handled at the
// server's own priority instead of the sender's.
dispatch_t* make_dispatch(unsigned extra_flags = 0) noexcept;

// ---- deadline.cpp ----------------------------------------------------------------------
// A timer that sends SIGALRM to the calling thread when `ns` has passed, and again every
// 5 ms after that until the Deadline is destroyed, so a signal that arrives before the
// call blocks cannot lose the deadline. A thread blocked sending to a server that does not
// receive (a stopped process) returns EINTR. The handler does nothing and stays installed,
// so a signal that arrives after the call returned is harmless. If the timer cannot be
// armed, armed() is false and callers refuse the call (fail closed).
class Deadline {
 public:
  explicit Deadline(std::int64_t ns) noexcept;
  ~Deadline();
  Deadline(const Deadline&) = delete;
  Deadline& operator=(const Deadline&) = delete;
  bool armed() const noexcept { return armed_; }
  bool expired() const noexcept;

 private:
  std::int64_t end_;
  timer_t id_{};
  bool armed_ = false;
};
// open() and name_open() each make several kernel calls, so TimerTimeout (one call) cannot
// bound them. These run them under a Deadline: a server that does not answer within `ns`
// gives -1 with errno ETIMEDOUT; a Deadline that cannot be armed gives -1 with EAGAIN and
// the call is not made.
int open_bounded(const char* path, int flags, std::int64_t ns) noexcept;
int open_name_bounded(const char* name, std::int64_t ns) noexcept;
// Drops a connection without sending _IO_CLOSE (ConnectDetach), so it never blocks.
int close_bounded(int fd, std::int64_t ns) noexcept;

// ---- pulse_timer.cpp -------------------------------------------------------------------
// A CLOCK_MONOTONIC timer that delivers pulse `code` to `coid` every `period_ns`.
class PulseTimer {
 public:
  int arm(int coid, int code, int prio, std::int64_t period_ns) noexcept;
  ~PulseTimer();

 private:
  timer_t id_{};
  bool armed_ = false;
};

// ---- shm.cpp ---------------------------------------------------------------------------
// /po_dir, /po_mic and /po_ref are owned by root, mode 0644, and made by po_shm_init at
// boot before any other process starts. Writers open them while still root. An object
// owned by anyone else, or writable by group or others, is refused with err = EPERM and
// left in place (never replaced); the caller raises the alert. `info` reports the owner,
// the mode and whether this call created the object.
struct ShmInfo {
  unsigned owner = ~0u;
  unsigned mode = 0;
  bool created = false;  // made by this call (O_EXCL)
  bool fresh = false;    // smaller than the expected size before this call
};
// The writer creates the ring (or reopens it after a restart and continues its sequence).
proto::Ring* create_ring(const char* name, int& err, ShmInfo* info = nullptr) noexcept;
// A reader maps an existing ring read-only. Null with err = ENOENT if it does not exist yet,
// EAGAIN if nobody initialised it, EPERM if root does not own it.
const proto::Ring* open_ring(const char* name, int& err, ShmInfo* info = nullptr) noexcept;
void close_ring(const proto::Ring* r) noexcept;
// The small /po_dir table. The listener opens it for writing while still root; mic and
// pullover map it read-only.
proto::Dir* open_dir(bool writable, int& err, ShmInfo* info = nullptr) noexcept;
void close_dir(const proto::Dir* d) noexcept;
// /po_bkey: created (empty, owned by `owner`, mode 0400) by po_shm_init; an existing object
// is accepted only with that owner and mode. writable: root only (the bridge at start).
proto::BridgeKey* open_key(bool writable, bool create, unsigned owner, int& err, ShmInfo* info = nullptr) noexcept;
void close_key(const proto::BridgeKey* k) noexcept;

// ---- slog2.cpp -------------------------------------------------------------------------
class Log {
 public:
  int init(const char* set_name) noexcept;
  void info(const char* fmt, ...) noexcept __attribute__((format(printf, 2, 3)));
  void error(const char* fmt, ...) noexcept __attribute__((format(printf, 2, 3)));

 private:
  slog2_buffer_t buf_[1]{};
  bool ok_ = false;
  bool to_stderr_ = true;  // until init() looks at stderr
};

// ---- ability.cpp -----------------------------------------------------------------------
// Called after every path is attached (spike S0 item 2): become `uid` (and the same gid),
// then deny and lock the dangerous abilities (list in ability.cpp). Checked by effect (S0
// item 5): attaching `probe_path` must now fail with EPERM. `dpp` may be null; then a
// throwaway dispatch handle is used for the check. Returns 0 when the check passed; the
// EPERM is logged to slog2.
// keep_prio > 0 (the warning path): while still root, allow this process the PRIORITY ability
// for priorities 1 to keep_prio only, locked, so it keeps its own priority above 63 and can
// be raised by priority inheritance up to keep_prio, never higher.
int drop_privileges(unsigned uid, dispatch_t* dpp, const char* probe_path, Log& log, int keep_prio = 0) noexcept;

// ---- trace.cpp -------------------------------------------------------------------------
// One string event of our own in the kernel trace (TraceEvent _NTO_TRACE_INSERTUSRSTREVENT;
// no ability needed). `code` is one of po::proto::kTrace*. Dropped when no tracelogger runs.
// Returns 0 or an errno value; callers ignore it (a trace must never change behaviour).
int trace_event(int code, const char* text) noexcept;

// ---- death.cpp -------------------------------------------------------------------------
// Asks procmgr for a pulse on every process death. The event is registered with
// MsgRegisterEvent(SYSMGR_COID) and made updateable, so the pulse value is the dead pid
// (spike S0 item 4). Every death in the system arrives: filter by pid.
int watch_deaths(int coid, int code, int prio) noexcept;

} // namespace po::qnx
