// pullctl: the operator's command line for Pull Over on QNX.
//
//   pullctl replay <clip.wav> [--expect SIREN|NONE|CLEAR] [--mix]
//       Plays a clip into the microphone (labelled REPLAY) and waits until the listener
//       has judged its last block. Exit codes follow po_replay: 0 match, 1 differs or
//       error, 2 INCONCLUSIVE/HELD/RESTARTING, 3 no audio or NO SOUND.
//   pullctl source none|wav <clip>|tcp <host:port>|gate [host:port]|snd [device] [--mix] [--loop] [--live]
//       gate reads the Rust gate on 127.0.0.1:7072 by default. snd captures from QNX's sound
//       stack (io-snd), device hw:0,1 by default. Both are labelled REPLAY unless --live says
//       a live microphone is on the far side; the line printed names the path, for example
//       label="LIVE (io-snd)" or label="LIVE (gate)".
//   pullctl status [--json]       exit 0 live judgment, 2 not judging, 3 NO SOUND, 4 no state.
//                                 The text line ends with input=<mic's source>: none, wav,
//                                 tcp, gate or io-snd (the state's source says LIVE for both).
//   pullctl watch <seconds>       print each state change, and every 500 ms while the state
//                                 is stale; last line counts SIREN raises
//
// Every read of /dev/pullover is bounded. When pullover does not answer (for example it
// is stopped), pullctl shows HELD: the last state it read, with an age that keeps growing
// ("watch-held" lines). It never shows an old state as if it were live.
//   pullctl side left|right       a settings request; prints QNX's answer
//   pullctl doctor                is the alert stack up and supervised? One PASS or FAIL line
//                                 per check; exit 0 only when every check passes. Needs no
//                                 privileges and changes nothing.
#include "common/proto.h"
#include "common/statejson.h"
#include "qnx/qnx.hpp"

#include <arpa/inet.h>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <devctl.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <signal.h>
#include <sys/socket.h>
#include <string_view>
#include <unistd.h>

namespace {

namespace proto = po::proto;

int usage() {
  std::fprintf(stderr,
               "usage: pullctl replay <clip.wav> [--expect SIREN|NONE|CLEAR] [--mix]\n"
               "       pullctl source none|wav <clip>|tcp <host:port>|gate [host:port]|snd [device] [--mix] [--loop] [--live]\n"
               "       pullctl status [--json] | watch <seconds> | side left|right | doctor\n");
  return 1;
}

constexpr std::int64_t kReadBoundNs = 250'000'000;
constexpr std::int64_t kStalePrintNs = 500'000'000;

// Reads the state over `fd`, opening it first when it is -1. Returns 0, ETIMEDOUT when
// pullover did not answer in time (the connection is kept), or another errno value (the
// connection is dropped and reopened next time).
int read_state(int& fd, proto::StateView& v) {
  if (fd == -1) {
    fd = po::qnx::open_bounded("/dev/pullover", O_RDONLY, kReadBoundNs);
    if (fd == -1) return errno;
  }
  po::qnx::bound_next_call(kReadBoundNs);
  const int e = devctl(fd, DCMD_PO_GET, &v, sizeof v, nullptr);
  if (e != EOK && e != ETIMEDOUT) {
    po::qnx::close_bounded(fd, kReadBoundNs);
    fd = -1;
  }
  return e;
}

// One read on a fresh connection.
int get_state(proto::StateView& v) {
  int fd = -1;
  const int e = read_state(fd, v);
  if (fd != -1 && e == EOK) po::qnx::close_bounded(fd, kReadBoundNs);
  return e;
}

// The protocol has only LIVE, REPLAY and MIXED; pullctl's own text says NONE when no block
// has been judged, so it never calls missing input live.
const char* source_text(unsigned s) { return s == proto::kSrcNone ? "NONE" : proto::source_name(s); }

bool stale_state(unsigned s) {
  return s == proto::kHeld || s == proto::kNoSound || s == proto::kRestarting || s == proto::kStateDown;
}

int set_source(proto::MicSource& s) {
  const int fd = open("/dev/mic", O_RDWR);
  if (fd == -1) return errno;
  const int e = devctl(fd, DCMD_MIC_SOURCE, &s, sizeof s, nullptr);
  close(fd);
  return e != EOK ? e : s.rc;
}

const char* input_name(unsigned kind) {
  switch (kind) {
    case proto::kMicNone: return "none";
    case proto::kMicWav: return "wav";
    case proto::kMicTcp: return "tcp";
    case proto::kMicGate: return "gate";
    case proto::kMicSnd: return "io-snd";
    default: return "unknown";
  }
}

// Which source mic is reading (DCMD_MIC_STATUS), or "unknown" when mic does not answer.
const char* mic_input() {
  const int fd = po::qnx::open_bounded("/dev/mic", O_RDONLY, kReadBoundNs);
  if (fd == -1) return "unknown";
  proto::MicStatus st{};
  po::qnx::bound_next_call(kReadBoundNs);
  const int e = devctl(fd, DCMD_MIC_STATUS, &st, sizeof st, nullptr);
  po::qnx::close_bounded(fd, kReadBoundNs);
  return e == EOK ? input_name(st.kind) : "unknown";
}

// Ages are printed only for the states where the age is the message (HELD, NO SOUND,
// RESTARTING, STATE DOWN). During normal judging the age is a pipeline-latency figure, and
// QNX licence 4.6(i) keeps those out of public logs.
void print_view(const proto::StateView& v, const char* tag, const char* input = nullptr) {
  char age[64] = "";
  if (stale_state(v.state)) {
    std::snprintf(age, sizeof age, " age_ms=%llu", static_cast<unsigned long long>(v.age_ms));
  }
  // blocks, late and dropped are counts of our own program's work (PREREG's definitions),
  // not timing figures.
  std::printf("%s state=%s block_state=%s%s mic_seq=%llu pattern=%s ref=%s ai=%s source=%s "
              "listener=%d mic=%d pullover=%d classifier=%d tunes=%d hints=%llu blocks=%llu late=%llu "
              "dropped=%llu trend=%s%s%s\n",
              tag, proto::pub_name(v.state), proto::pub_name(v.block_state), age,
              static_cast<unsigned long long>(v.mic_seq),
              proto::pattern_name(v.pattern), proto::ref_name(v.ref), proto::ai_name(v.ai),
              source_text(v.source), v.pid_listener, v.pid_mic, v.pid_pullover, v.pid_classifier, v.pid_tunes,
              static_cast<unsigned long long>(v.hints), static_cast<unsigned long long>(v.blocks),
              static_cast<unsigned long long>(v.late), static_cast<unsigned long long>(v.dropped),
              proto::trend_name(proto::shown_trend(v)), input ? " input=" : "", input ? input : "");
}

int status_code(unsigned state) {
  switch (state) {
    case proto::kListening:
    case proto::kSiren:
    case proto::kClearing:
      return 0;
    case proto::kNoSound:
      return 3;
    case proto::kStateDown:
      return 4;
    default:
      return 2;  // INCONCLUSIVE, HELD, RESTARTING
  }
}

int cmd_status(bool json) {
  proto::StateView v{};
  const int e = get_state(v);
  if (e == ETIMEDOUT) {
    std::printf("status state=HELD error=pullover is not answering\n");
    return 2;
  }
  if (e != EOK) {
    std::printf("status state=STATE_DOWN error=%s\n", std::strerror(e));
    return 4;
  }
  if (json) {
    char buf[1024];
    po::statejson::format(buf, sizeof buf, v, v.seq, "QNX");
    std::printf("%s\n", buf);
  } else {
    print_view(v, "status", mic_input());
  }
  return status_code(v.state);
}

bool parse_source_flags(int argc, char** argv, int from, proto::MicSource& s) {
  for (int i = from; i < argc; ++i) {
    const std::string_view a = argv[i];
    if (a == "--mix") {
      s.mix = 1;
    } else if (a == "--loop") {
      s.loop = 1;
    } else if (a == "--live" && (s.kind == proto::kMicGate || s.kind == proto::kMicSnd)) {
      s.live = 1;
    } else {
      return false;
    }
  }
  return true;
}

int cmd_source(int argc, char** argv) {
  if (argc < 3) return usage();
  proto::MicSource s{};
  const std::string_view kind = argv[2];
  int flags_from = 3;
  if (kind == "none") {
    s.kind = proto::kMicNone;
  } else if ((kind == "wav" || kind == "tcp") && argc >= 4) {
    s.kind = kind == "wav" ? proto::kMicWav : proto::kMicTcp;
    std::snprintf(s.path, sizeof s.path, "%s", argv[3]);
    flags_from = 4;
  } else if (kind == "gate") {
    s.kind = proto::kMicGate;
    char local[32];
    std::snprintf(local, sizeof local, "%s:%u", proto::kGateHost, static_cast<unsigned>(proto::kGatePort));
    const bool addr = argc >= 4 && argv[3][0] != '-';
    if (addr && std::strcmp(argv[3], local) != 0) {
      // The gate source has no frame checks: only the local gate may feed it (mic refuses
      // this too).
      std::fprintf(stderr, "pullctl: the gate source reads only the local gate at %s; refused %s\n", local, argv[3]);
      return 1;
    }
    std::snprintf(s.path, sizeof s.path, "%s", local);
    flags_from = addr ? 4 : 3;
  } else if (kind == "snd") {
    s.kind = proto::kMicSnd;
    const bool dev = argc >= 4 && argv[3][0] != '-';
    std::snprintf(s.path, sizeof s.path, "%s", dev ? argv[3] : "hw:0,1");
    if (!proto::snd_device_ok(s.path)) {
      std::fprintf(stderr, "pullctl: a sound source names card 0's capture, hw:0,N or plughw:0,N; refused %s\n", s.path);
      return 1;
    }
    flags_from = dev ? 4 : 3;
  } else {
    return usage();
  }
  if (!parse_source_flags(argc, argv, flags_from, s)) return usage();
  const int e = set_source(s);
  if (e == EPERM && s.kind == proto::kMicGate) {
    std::fprintf(stderr, "pullctl: mic refused: a gate source reads only the local gate (%s)\n", std::strerror(e));
  } else if (e != 0) {
    std::fprintf(stderr, "pullctl: mic refused the source: %s\n", std::strerror(e));
  }
  // The label the stream will carry, and the path it comes in on.
  const char* label = "";
  if (s.kind == proto::kMicGate) label = s.live ? " label=\"LIVE (gate)\"" : " label=\"REPLAY (gate)\"";
  if (s.kind == proto::kMicSnd) label = s.live ? " label=\"LIVE (io-snd)\"" : " label=\"REPLAY (io-snd)\"";
  std::printf("source kind=%.*s mix=%d loop=%d live=%d rc=%d first_seq=%llu blocks=%llu%s\n",
              static_cast<int>(kind.size()), kind.data(), s.mix, s.loop, s.live, e, static_cast<unsigned long long>(s.first_seq),
              static_cast<unsigned long long>(s.blocks), e == 0 ? label : "");
  return e == 0 ? 0 : 1;
}

int cmd_replay(int argc, char** argv) {
  if (argc < 3) return usage();
  enum { kNone, kSiren, kClear } expect = kNone;
  proto::MicSource s{};
  s.kind = proto::kMicWav;
  std::snprintf(s.path, sizeof s.path, "%s", argv[2]);
  for (int i = 3; i < argc; ++i) {
    const std::string_view a = argv[i];
    if (a == "--expect" && i + 1 < argc) {
      const std::string_view x = argv[++i];
      if (x == "SIREN") {
        expect = kSiren;
      } else if (x == "NONE" || x == "CLEAR") {
        expect = kClear;  // NONE: no siren in this clip, so the final judgment must be clear
      } else {
        return usage();
      }
    } else if (a == "--mix") {
      s.mix = 1;
    } else {
      return usage();
    }
  }
  const int e = set_source(s);
  if (e != 0) {
    std::printf("replay %s: mic refused the clip rc=%d (%s)\n", s.path, e, std::strerror(e));
    return 1;
  }
  const std::uint64_t last = s.first_seq + s.blocks - 1;
  std::printf("replay %s source=REPLAY%s first_seq=%llu blocks=%llu\n", s.path, s.mix ? "+MIXED" : "",
              static_cast<unsigned long long>(s.first_seq), static_cast<unsigned long long>(s.blocks));
  const std::int64_t deadline = po::qnx::now_ns() + static_cast<std::int64_t>(s.blocks + 80) * po::core::kBlockPeriodNs;
  proto::StateView v{};
  unsigned shown = 0xff;
  unsigned shown_trend = proto::kTrendUnknown;
  bool done = false;
  // One connection for the whole clip. A new open every 20 ms (get_state) once stopped a 46 s
  // replay under load with "Resource busy" (tests/target/replay_long.sh).
  int fd = -1;
  while (po::qnx::now_ns() < deadline) {
    const bool opening = fd == -1;
    const int ge = read_state(fd, v);
    if (ge == ETIMEDOUT) continue;  // pullover not answering: keep trying until the deadline
    if (ge != EOK) {
      std::printf("replay: cannot read /dev/pullover (%s: %s)\n", opening ? "open" : "devctl", std::strerror(ge));
      return 1;
    }
    if (v.mic_seq >= s.first_seq && v.block_state != shown) {
      shown = v.block_state;
      std::printf("event seq=%llu state=%s pattern=%s ref=%s source=%s\n", static_cast<unsigned long long>(v.mic_seq),
                  proto::pub_name(v.block_state), proto::pattern_name(v.pattern), proto::ref_name(v.ref),
                  source_text(v.source));
    }
    // The published trend, on its own lines ("event" lines stay one per state change).
    if (v.mic_seq >= s.first_seq && proto::shown_trend(v) != shown_trend) {
      shown_trend = proto::shown_trend(v);
      std::printf("trend seq=%llu trend=%s state=%s\n", static_cast<unsigned long long>(v.mic_seq),
                  proto::trend_name(shown_trend), proto::pub_name(v.state));
    }
    if (v.mic_seq >= last) {
      done = true;
      break;
    }
    usleep(20'000);
  }
  if (fd != -1) po::qnx::close_bounded(fd, kReadBoundNs);
  if (!done) {
    print_view(v, "replay timeout");
    return 3;  // the listener never judged the clip's last block: no audio reached it
  }
  print_view(v, "replay final");
  const unsigned st = v.block_state;
  int rc;
  if (st == proto::kNoSound) {
    rc = 3;
  } else if (st == proto::kInconclusive || st == proto::kHeld || st == proto::kRestarting) {
    rc = 2;
  } else if (expect == kNone) {
    rc = 0;
  } else {
    const bool active = st == proto::kSiren || st == proto::kClearing;
    rc = active == (expect == kSiren) ? 0 : 1;
  }
  std::printf("replay verdict expect=%s final=%s rc=%d\n", expect == kSiren ? "SIREN" : expect == kClear ? "NONE" : "-",
              proto::pub_name(st), rc);
  return rc;
}

int cmd_watch(int argc, char** argv) {
  if (argc < 3) return usage();
  const double seconds = std::atof(argv[2]);
  const std::int64_t start = po::qnx::now_ns();
  const std::int64_t end = start + static_cast<std::int64_t>(seconds * 1e9);
  unsigned prev = 0xff;
  int raises = 0, samples = 0, failures = 0, fd = -1;
  proto::StateView last{};
  bool have = false;
  std::int64_t last_ok = start, last_print = 0;
  while (po::qnx::now_ns() < end) {
    proto::StateView v{};
    const int e = read_state(fd, v);
    const std::int64_t now = po::qnx::now_ns();
    const char* tag = "watch";
    if (e == EOK) {
      ++samples;
      last = v;
      have = true;
      last_ok = now;
    } else if (e == ETIMEDOUT) {
      // pullover is not answering: the last state we read, held, its age still growing
      ++failures;
      v = have ? last : proto::StateView{};
      v.state = proto::kHeld;
      v.age_ms = (have ? last.age_ms : 0) + static_cast<std::uint64_t>(now - last_ok) / 1'000'000;
      tag = "watch-held";
    } else {
      ++failures;
      v = proto::StateView{};
      v.state = proto::kStateDown;
      v.age_ms = static_cast<std::uint64_t>(now - last_ok) / 1'000'000;
    }
    if (v.state != prev || (stale_state(v.state) && now - last_print >= kStalePrintNs)) {
      if (v.state == proto::kSiren && prev != proto::kClearing) ++raises;
      if (e != EOK && !have) {
        // Nothing read yet: there are no last-known fields to show, only the wait.
        std::printf("%s state=%s age_ms=%llu (pullover %s; no state read yet)\n", tag, proto::pub_name(v.state),
                    static_cast<unsigned long long>(v.age_ms),
                    e == ETIMEDOUT ? "is not answering" : "is not there");
      } else {
        print_view(v, tag);
      }
      last_print = now;
      prev = v.state;
    }
    usleep(50'000);
  }
  if (fd != -1) po::qnx::close_bounded(fd, kReadBoundNs);
  std::printf("watch done samples=%d read_failures=%d siren_raises=%d\n", samples, failures, raises);
  return 0;
}

int cmd_side(int argc, char** argv) {
  if (argc < 3) return usage();
  const std::string_view side = argv[2];
  if (side != "left" && side != "right") return usage();
  proto::SideRequest r{};
  r.side = side == "left" ? 1 : 0;
  const int fd = open("/dev/pullover", O_RDWR);  // a side request needs a writable open (and root)
  if (fd == -1) return 4;
  const int e = devctl(fd, DCMD_PO_SIDE, &r, sizeof r, nullptr);
  close(fd);
  std::printf("side request=%.*s rc=%d accepted=%d reason=%s\n", static_cast<int>(side.size()), side.data(), e,
              r.accepted, r.reason);
  return e == EOK && r.accepted ? 0 : 1;
}

// True when something accepts a TCP connection on 127.0.0.1:port (loopback answers at once).
bool listening(std::uint16_t port) {
  const int fd = socket(AF_INET, SOCK_STREAM, 0);
  if (fd == -1) return false;
  sockaddr_in sa{};
  sa.sin_family = AF_INET;
  sa.sin_port = htons(port);
  inet_pton(AF_INET, "127.0.0.1", &sa.sin_addr);
  const bool ok = connect(fd, reinterpret_cast<sockaddr*>(&sa), sizeof sa) == 0;
  close(fd);
  return ok;
}

// What a booted image must have: our own SLM instance, every path and shared-memory
// object the stack serves, a state from a running listener (any state but HELD,
// RESTARTING or STATE DOWN; NO SOUND is fine, since nothing feeds the microphone at boot),
// and the state stream for the dash on port 8080. The AI check and the stereo are
// optional: their lines say INFO and never fail the doctor.
int cmd_doctor() {
  int bad = 0;
  const auto check = [&bad](bool ok, const char* what, const char* detail) {
    std::printf("%s %s%s%s\n", ok ? "PASS" : "FAIL", what, *detail != '\0' ? ": " : "", detail);
    if (!ok) ++bad;
  };
  const auto exists = [](const char* path) { return access(path, F_OK) == 0; };
  // Alive when signal 0 reaches the pid, or is refused only because another uid owns it.
  const auto alive = [](int pid) { return pid > 0 && (kill(pid, 0) == 0 || errno == EPERM); };
  char path[96];

  check(exists("/dev/slm-po"), "our SLM instance runs", "/dev/slm-po");
  check(exists("/dev/pullover"), "pullover serves its path", "/dev/pullover");
  check(exists("/dev/mic"), "mic serves its path", "/dev/mic");
  std::snprintf(path, sizeof path, "/dev/name/local/%s", proto::kListenerName);
  check(exists(path), "the listener's channel has its name", path);
  for (const char* object : {proto::kMicRing, proto::kRefRing, proto::kDir}) {
    std::snprintf(path, sizeof path, "/dev/shmem%s", object);
    check(exists(path), "shared memory object", path);
  }
  proto::StateView v{};
  const int e = get_state(v);
  check(e == EOK, "pullover answers a bounded read", e == EOK ? "" : std::strerror(e));
  if (e == EOK) {
    char detail[128];
    std::snprintf(detail, sizeof detail, "state=%s source=%s", proto::pub_name(v.state), source_text(v.source));
    check(v.state != proto::kHeld && v.state != proto::kRestarting && v.state != proto::kStateDown,
          "the state comes from a running listener", detail);
    std::snprintf(detail, sizeof detail, "listener=%d mic=%d pullover=%d", v.pid_listener, v.pid_mic,
                  v.pid_pullover);
    check(alive(v.pid_listener) && alive(v.pid_mic) && alive(v.pid_pullover),
          "listener, mic and pullover are running", detail);
    std::printf("INFO the AI check (optional): %s pid=%d\n", alive(v.pid_classifier) ? "running" : "offline",
                v.pid_classifier);
    // The state carries the stereo's pid only while the listener is using its reference,
    // which it judges with each microphone block; the ring's own writer pid says whether
    // tunes runs even before any sound comes in.
    int e = 0;
    int tpid = 0;
    if (const proto::Ring* r = po::qnx::open_ring(proto::kRefRing, e)) {
      tpid = r->h.writer_pid.load(std::memory_order_relaxed);
      po::qnx::close_ring(r);
    }
    std::printf("INFO the stereo (optional): %s ring_writer=%d ref=%s\n", alive(tpid) ? "running" : "not running",
                tpid, proto::ref_name(v.ref));
  }
  check(listening(8080), "the dash stream (bridge) accepts connections", "127.0.0.1:8080");
  std::printf("DOCTOR failed_checks=%d\n", bad);
  return bad == 0 ? 0 : 1;
}

} // namespace

int main(int argc, char** argv) {
  if (argc < 2) return usage();
  const std::string_view cmd = argv[1];
  if (cmd == "replay") return cmd_replay(argc, argv);
  if (cmd == "source") return cmd_source(argc, argv);
  if (cmd == "status") return cmd_status(argc > 2 && std::string_view(argv[2]) == "--json");
  if (cmd == "watch") return cmd_watch(argc, argv);
  if (cmd == "side") return cmd_side(argc, argv);
  if (cmd == "doctor") return cmd_doctor();
  return usage();
}
