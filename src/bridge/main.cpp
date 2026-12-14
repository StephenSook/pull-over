// bridge (priority 35, uid 1000): the warning state over HTTP on port 8080, for the dash
// and the phones (docs/STATE-PROTOCOL.md, version 1). It is a read-only view and is never
// on the warning path: it reads /dev/pullover with a bounded call, and a slow or closed
// client is dropped, never waited for. One thread, poll(), non-blocking sockets.
//
//   GET /state        Server-Sent Events. A `state` event on every change, and at least
//                     once a second so age_ms stays current; between them a `heartbeat`
//                     event every 400 ms.
//   GET /state.json   the latest state object.
//   GET /health       {"v":1,"boot_id":"...","uptime_ms":N} (the bridge's own uptime).
//   POST /settings    {"v":1,"side":"right"|"left"}: passed to pullover as a request
//                     (DCMD_PO_SIDE); 202 with pullover's answer. QNX may refuse.
//
// Reads are open to anyone and never need or read a code. A settings request changes which
// way the warning arrow points, so it must carry the pairing code: `Authorization: Bearer
// <code>`, 8 characters, compared in constant time. The right code is always accepted at
// once. A missing or wrong code gets 401, but only after 1 s: the connection is held and
// answered from the loop's 100 ms tick, so /state keeps flowing meanwhile. There is no
// lockout: every client reaches the guest from 10.0.2.2 through the QEMU forward, so a
// lockout would let anyone keep the paired phone from changing the side. With at most
// kMaxClients connections, each wrong guess costs a slot for 1 s (docs/SECURITY.md has the
// bound). No usable code configured: every settings request gets 403 (fail closed). The code is read at start, while still
// root, from a file that must be a regular file owned by root with no group or other
// access (default /tmp/po-secret/pair-code; only its first line is read). The bridge's own
// uid 1000 is shared with tunes, the classifier and the login user, so a file "readable by
// the bridge's uid" would be readable by all of them; root-only and read before the drop is
// not. The code is never logged.
//
// On top of that, a browser request carries an Origin header, and one not listed in
// PO_BRIDGE_ORIGINS (comma-separated, exact match) gets 403 before the code is checked, and
// so does its preflight. That keeps a web page in the Mac's browser from even trying codes
// (and from locking settings out). The phone apps send no Origin.
//
// When pullover does not answer, the bridge sends STATE_DOWN with the last known fields and
// a growing age. It never shows the last state as if it were live.
//
// `seq` starts at the monotonic clock in ms when the bridge starts and goes up by one per
// state object, so a restarted bridge never sends a smaller seq for the same boot_id.
//
// Starts as root to set its priority and bind the port, then becomes uid 1000 and locks
// its abilities.
//
//   bridge [--pair-file <path>] [port]     default /tmp/po-secret/pair-code, port 8080
#include "common/priorities.h"
#include "common/proto.h"
#include "common/statejson.h"
#include "qnx/qnx.hpp"

#include <arpa/inet.h>
#include <cerrno>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <devctl.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <string_view>
#include <strings.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/utsname.h>
#include <unistd.h>

namespace {

namespace proto = po::proto;

constexpr unsigned kUserUid = 1000;
constexpr int kDefaultPort = 8080;
constexpr std::size_t kMaxClients = 16;
// State streams never hold the last slot (Codex round 3): with this many open, a new stream
// gets 503, so the paired phone's settings request can always connect.
constexpr std::size_t kMaxStreams = kMaxClients - 1;
constexpr std::size_t kInMax = 2048;
constexpr std::int64_t kTickNs = 100'000'000;       // read pullover every 100 ms
constexpr std::int64_t kReadBoundNs = 250'000'000;  // pullover must answer within this
constexpr std::int64_t kHeartbeatNs = 400'000'000;  // the protocol asks for at most 500 ms
constexpr std::int64_t kRefreshNs = 1'000'000'000;  // a state event at least this often
constexpr std::int64_t kRequestNs = 5'000'000'000;  // a request must arrive within this
char g_origins[512] = "";  // PO_BRIDGE_ORIGINS, read once at start

constexpr char kDefaultPairFile[] = "/tmp/po-secret/pair-code";
constexpr char kCodeAlphabet[] = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";  // no I, L, O, 0 or 1
constexpr std::size_t kCodeLen = 8;
constexpr std::int64_t kWrongDelayNs = 1'000'000'000;  // a wrong or missing code waits this long for its 401
constexpr std::int64_t kRefusedLogNs = 10'000'000'000;  // refused codes are logged at most this often

// Guesses. At most kWrongPerSecond wrong codes are compared in any one second, from all peers
// together, and at most one from any one peer address: once either is used up, a request
// with a code is answered 429 before its code is looked at. A right code is never counted,
// and a request without a code is never compared and counts toward nothing. So one flooding
// peer cannot keep another peer's right code out; several flooding peers together can, for
// as long as they keep it up (docs/SECURITY.md). Through the QEMU forward every device on
// the Mac's side is one peer (10.0.2.2).
constexpr int kWrongPerSecond = 4;
constexpr std::size_t kPeers = 32;
struct PeerWrong {
  std::uint32_t addr = 0;
  std::int64_t last = 0;  // when this peer's last wrong code was compared
};
PeerWrong g_peers[kPeers];

PeerWrong* peer_of(std::uint32_t addr) noexcept {
  PeerWrong* oldest = &g_peers[0];
  for (auto& p : g_peers) {
    if (p.addr == addr && p.last != 0) return &p;
    if (p.last < oldest->last) oldest = &p;
  }
  return oldest;  // reused for a new peer: the one that has waited longest
}

std::uint8_t g_key[proto::kKeyLen] = {};  // this bridge's key (/po_bkey), sent with side requests

struct Pairing {
  char code[kCodeLen] = {};
  bool set = false;
  std::uint64_t refused = 0, refused_logged = 0, limited = 0;
  std::int64_t last_log = 0;
  // When the last kWrongPerSecond wrong codes were compared (a ring, oldest at wrong_next):
  // a new code is compared only when the oldest of them is a second old, so no second, of
  // any start, holds more than kWrongPerSecond.
  std::int64_t wrong_at[kWrongPerSecond] = {};
  int wrong_next = 0;
} g_pair;

struct Client {
  int fd = -1;
  std::uint32_t peer = 0;  // the peer's IPv4 address, network order
  bool sse = false;
  bool held = false;          // a wrong or missing code: answered with 401 at answer_at
  std::int64_t answer_at = 0;
  bool missing = false;
  char acao[128] = "*";
  std::int64_t opened = 0;
  std::size_t len = 0;
  char in[kInMax];
};

struct State {
  po::qnx::Log log;
  int lfd = -1;
  int pfd = -1;  // /dev/pullover
  Client c[kMaxClients];
  proto::StateView view{};   // what clients see now
  proto::StateView last_ok = proto::unread_view();  // the last view pullover gave
  bool have_ok = false;
  bool down = false;
  std::int64_t down_since = 0, last_ok_ns = 0;
  std::uint64_t seq = 0;
  char key[1024] = "";   // the object without seq, since_ms and age_ms: changes trigger events
  char obj[1024] = "";   // the current state object
  std::int64_t last_event = 0, last_beat = 0, started = 0;
  char qnx[160] = "QNX";
  std::uint64_t events = 0, beats = 0, dropped = 0;
} g;

void set_nonblock(int fd) { fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) | O_NONBLOCK); }

void drop(Client& c, const char* why) {
  if (c.fd == -1) return;
  if (why) {
    g.log.info("client fd=%d dropped: %s", c.fd, why);
    ++g.dropped;
  }
  close(c.fd);
  c = Client{};
}

// The whole buffer goes out now or the client is dropped: a client that cannot keep up is
// never waited for.
bool send_all(Client& c, const char* p, std::size_t n) {
  while (n > 0) {
    const ssize_t w = send(c.fd, p, n, 0);
    if (w <= 0) {
      drop(c, w == 0 || errno == EAGAIN || errno == EWOULDBLOCK ? "too slow" : "send failed");
      return false;
    }
    p += w;
    n -= static_cast<std::size_t>(w);
  }
  return true;
}

// The length snprintf wrote, or 0 when it failed or did not fit (its return value is the
// length it wanted, and sending that many bytes would send past the buffer).
std::size_t fitted(int n, std::size_t cap) noexcept {
  return n > 0 && static_cast<std::size_t>(n) < cap ? static_cast<std::size_t>(n) : 0;
}

constexpr char kTooLong[] =
    "HTTP/1.1 500 Internal Server Error\r\nContent-Length: 0\r\nConnection: close\r\n\r\n";

void reply(Client& c, const char* status, const char* type, const char* body, std::string_view acao = "*") {
  char head[1024];
  const int bl = static_cast<int>(std::strlen(body));
  const std::size_t hl = fitted(std::snprintf(head, sizeof head,
                                              "HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %d\r\nCache-Control: "
                                              "no-store\r\nAccess-Control-Allow-Origin: %.*s\r\nVary: Origin\r\n"
                                              "Connection: close\r\n\r\n",
                                              status, type, bl, static_cast<int>(acao.size()), acao.data()),
                                sizeof head);
  if (hl == 0) {
    g.log.error("reply header did not fit (%zu-byte origin): sent 500", acao.size());
    send_all(c, kTooLong, sizeof kTooLong - 1);
  } else if (send_all(c, head, hl)) {
    send_all(c, body, static_cast<std::size_t>(bl));
  }
  drop(c, nullptr);
}

// /dev/pullover for reading and, when its mode lets the bridge (group 1000), writing: a side
// request needs a writable open. Falls back to reading only, so the state still flows.
int open_pullover() noexcept {
  const int fd = po::qnx::open_bounded("/dev/pullover", O_RDWR, kReadBoundNs);
  if (fd != -1 || errno != EACCES) return fd;
  return po::qnx::open_bounded("/dev/pullover", O_RDONLY, kReadBoundNs);
}

int read_view(proto::StateView& v) {
  if (g.pfd == -1) {
    g.pfd = open_pullover();
    if (g.pfd == -1) return errno;
  }
  po::qnx::bound_next_call(kReadBoundNs);
  const int e = devctl(g.pfd, DCMD_PO_GET, &v, sizeof v, nullptr);
  if (e != EOK) {
    po::qnx::close_bounded(g.pfd, kReadBoundNs);
    g.pfd = -1;
  }
  return e;
}

void sse_send(const char* event, const char* data) {
  char buf[1200];
  const std::size_t n = fitted(std::snprintf(buf, sizeof buf, "event: %s\ndata: %s\n\n", event, data), sizeof buf);
  if (n == 0) return;
  for (auto& c : g.c) {
    if (c.fd != -1 && c.sse) send_all(c, buf, n);
  }
}

std::int64_t g_last_refresh = 0;

void refresh(std::int64_t now) {
  g_last_refresh = now;
  proto::StateView v{};
  const int e = read_view(v);
  if (e == EOK) {
    if (g.down) g.log.info("pullover answers again (boot_id %s)", v.boot_id);
    g.down = false;
    g.last_ok = v;
    g.have_ok = true;
    g.last_ok_ns = now;
    g.view = v;
  } else {
    if (!g.down) {
      g.log.info("pullover does not answer (errno=%d): STATE_DOWN", e);
      g.down = true;
      g.down_since = now;
    }
    g.view = g.last_ok;
    if (!g.have_ok) std::snprintf(g.view.boot_id, sizeof g.view.boot_id, "none");
    g.view.state = proto::kStateDown;
    g.view.since_ms = static_cast<std::uint64_t>((now - g.down_since) / 1'000'000);
    // With no state read yet, no sound is known either: the age counts from the bridge's start.
    g.view.age_ms = g.last_ok.age_ms + static_cast<std::uint64_t>((now - (g.have_ok ? g.last_ok_ns : g.started)) / 1'000'000);
  }
  proto::StateView k = g.view;
  k.since_ms = 0;
  k.age_ms = 0;
  char key[sizeof g.key];
  po::statejson::format(key, sizeof key, k, 0, g.qnx);
  const bool changed = std::strcmp(key, g.key) != 0;
  if (changed || now - g.last_event >= kRefreshNs) {
    std::memcpy(g.key, key, sizeof key);
    ++g.seq;
    po::statejson::format(g.obj, sizeof g.obj, g.view, g.seq, g.qnx);
    sse_send("state", g.obj);
    g.last_event = now;
    g.last_beat = now;
    ++g.events;
  } else if (now - g.last_beat >= kHeartbeatNs) {
    char hb[64];
    std::snprintf(hb, sizeof hb, "{\"v\":1,\"seq\":%llu}", static_cast<unsigned long long>(g.seq));
    sse_send("heartbeat", hb);
    g.last_beat = now;
    ++g.beats;
  }
}

// The whole body must be exactly one object with two members, "v":1 and "side":"right" or
// "left", in either order, with optional whitespace between tokens and nothing after it.
// Returns 0 (right), 1 (left), or -1 for anything else.
int parse_settings(std::string_view b) noexcept {
  std::size_t i = 0;
  const auto ws = [&] {
    while (i < b.size() && (b[i] == ' ' || b[i] == '\t' || b[i] == '\r' || b[i] == '\n')) ++i;
  };
  const auto lit = [&](std::string_view t) {
    ws();
    if (b.substr(i, t.size()) != t) return false;
    i += t.size();
    return true;
  };
  int side = -1;
  bool have_v = false;
  if (!lit("{")) return -1;
  for (int member = 0; member < 2; ++member) {
    if (member == 1 && !lit(",")) return -1;
    if (lit("\"v\"")) {
      if (have_v || !lit(":") || !lit("1")) return -1;
      if (i < b.size() && b[i] >= '0' && b[i] <= '9') return -1;  // 12, not 1
      have_v = true;
    } else if (lit("\"side\"")) {
      if (side != -1 || !lit(":")) return -1;
      if (lit("\"right\"")) {
        side = 0;
      } else if (lit("\"left\"")) {
        side = 1;
      } else {
        return -1;
      }
    } else {
      return -1;
    }
  }
  if (!lit("}")) return -1;
  ws();
  return have_v && i == b.size() ? side : -1;
}

void settings(Client& c, std::string_view body, std::string_view acao) {
  const int side = parse_settings(body);
  if (side < 0) {
    reply(c, "400 Bad Request", "application/json",
          "{\"accepted\":false,\"reason\":\"expected {\\\"v\\\":1,\\\"side\\\":\\\"right\\\"|\\\"left\\\"}\"}");
    return;
  }
  proto::SideRequest r{};
  r.side = static_cast<std::uint8_t>(side);
  std::memcpy(r.key, g_key, sizeof r.key);
  int e = EOK;
  if (g.pfd == -1) {
    g.pfd = open_pullover();
    if (g.pfd == -1) e = errno;
  }
  if (e == EOK) {
    po::qnx::bound_next_call(kReadBoundNs);
    e = devctl(g.pfd, DCMD_PO_SIDE, &r, sizeof r, nullptr);
  }
  char out[160];
  if (e != EOK) {
    std::snprintf(out, sizeof out, "{\"accepted\":false,\"reason\":\"the state service did not answer (errno %d)\"}", e);
  } else {
    r.reason[sizeof r.reason - 1] = '\0';
    std::snprintf(out, sizeof out, "{\"accepted\":%s,\"reason\":\"%s\"}", r.accepted ? "true" : "false", r.reason);
  }
  g.log.info("settings request side=%s -> %s", side ? "left" : "right", out);
  reply(c, "202 Accepted", "application/json", out, acao);
}

// The value of header `name` (case-insensitive) in the request head, or empty.
std::string_view header(std::string_view head, const char* name) {
  const std::size_t nl = std::strlen(name);
  for (std::size_t i = head.find("\r\n"); i != std::string_view::npos; i = head.find("\r\n", i + 2)) {
    const std::size_t s = i + 2;
    if (s + nl + 1 > head.size() || strncasecmp(head.data() + s, name, nl) != 0 || head[s + nl] != ':') continue;
    std::size_t b = s + nl + 1;
    while (b < head.size() && (head[b] == ' ' || head[b] == '\t')) ++b;
    std::size_t e = head.find("\r\n", b);
    if (e == std::string_view::npos) e = head.size();
    while (e > b && (head[e - 1] == ' ' || head[e - 1] == '\t')) --e;
    return head.substr(b, e - b);
  }
  return {};
}

// The Content-Length value in a header block (case-insensitive name): one to four digits
// after optional spaces or tabs, then only spaces or tabs to the end of its line. -1 when
// it is absent, empty, longer or anything else. Reads only inside the header block.
long content_length(std::string_view head) {
  constexpr std::string_view name = "\r\nContent-Length:";
  for (std::size_t i = 0; i + name.size() <= head.size(); ++i) {
    if (strncasecmp(head.data() + i, name.data(), name.size()) != 0) continue;
    std::size_t j = i + name.size();
    while (j < head.size() && (head[j] == ' ' || head[j] == '\t')) ++j;
    long value = 0;
    std::size_t digits = 0;
    while (j < head.size() && head[j] >= '0' && head[j] <= '9') {
      if (++digits > 4) return -1;
      value = value * 10 + (head[j] - '0');
      ++j;
    }
    while (j < head.size() && (head[j] == ' ' || head[j] == '\t')) ++j;
    return digits > 0 && (j == head.size() || head[j] == '\r') ? value : -1;
  }
  return -1;
}

bool origin_allowed(std::string_view origin) {
  if (origin.empty()) return false;
  std::string_view list(g_origins);
  while (!list.empty()) {
    const std::size_t comma = list.find(',');
    const std::string_view one = list.substr(0, comma);
    if (one == origin) return true;
    if (comma == std::string_view::npos) break;
    list.remove_prefix(comma + 1);
  }
  return false;
}

// Reads the pairing code while still root. Anything but a root-only regular file holding
// exactly 8 characters from the alphabet on its first line leaves no code set, so every
// settings request is refused. Returns a short reason for the log (never the code).
const char* load_pair_code(const char* path) {
  const int fd = open(path, O_RDONLY | O_NOFOLLOW);
  if (fd == -1) return "no pairing code file";
  struct stat st{};
  char buf[64] = {};
  const char* why = nullptr;
  if (fstat(fd, &st) != 0 || !S_ISREG(st.st_mode)) {
    why = "the pairing code file is not a regular file";
  } else if (st.st_uid != 0 || (st.st_mode & 077) != 0) {
    why = "the pairing code file is not root-only (owner root, mode 0400 or 0600)";
  } else {
    const ssize_t n = read(fd, buf, sizeof buf - 1);
    std::size_t len = 0;
    while (n > 0 && len < static_cast<std::size_t>(n) && buf[len] != '\n' && buf[len] != '\r') ++len;
    bool ok = len == kCodeLen;
    for (std::size_t i = 0; ok && i < len; ++i) ok = std::strchr(kCodeAlphabet, buf[i]) != nullptr && buf[i] != '\0';
    if (!ok) {
      why = "the pairing code file does not hold an 8-character code";
    } else {
      std::memcpy(g_pair.code, buf, kCodeLen);
      g_pair.set = true;
    }
  }
  std::memset(buf, 0, sizeof buf);
  close(fd);
  return why;
}

// Constant time in the supplied code: every byte of the 8 is compared whatever the input.
bool code_matches(std::string_view got) {
  unsigned diff = got.size() == kCodeLen ? 0u : 1u;
  for (std::size_t i = 0; i < kCodeLen; ++i) {
    const unsigned char a = i < got.size() ? static_cast<unsigned char>(got[i]) : 0u;
    diff |= a ^ static_cast<unsigned char>(g_pair.code[i]);
  }
  return g_pair.set && diff == 0;
}

// Checks a settings request's code. Returns true when it may go on. Otherwise it has
// replied 403 (no code set) or put the connection on hold for a 401 in 1 s.
bool authorized(Client& c, std::string_view head, std::int64_t now, std::string_view acao) {
  if (!g_pair.set) {
    reply(c, "403 Forbidden", "application/json",
          "{\"accepted\":false,\"reason\":\"no pairing code is set on the car; settings are off\"}", acao);
    return false;
  }
  const std::string_view h = header(head, "Authorization");
  std::string_view code;
  if (h.size() > 7 && strncasecmp(h.data(), "Bearer ", 7) == 0) {
    code = h.substr(7);
    while (!code.empty() && code.front() == ' ') code.remove_prefix(1);
  }
  if (!code.empty()) {
    const std::int64_t t = po::qnx::now_ns();  // this request's own time, not the loop pass's
    PeerWrong* p = peer_of(c.peer);
    const bool peer_busy = p->addr == c.peer && p->last != 0 && t - p->last < 1'000'000'000;
    const std::int64_t oldest = g_pair.wrong_at[g_pair.wrong_next];
    const bool full = oldest != 0 && t - oldest < 1'000'000'000;
    if (full || peer_busy) {
      ++g_pair.limited;
      reply(c, "429 Too Many Requests", "application/json",
            "{\"accepted\":false,\"reason\":\"too many wrong codes; try again in a second\"}", acao);
      return false;
    }
    if (code_matches(code)) return true;
    g_pair.wrong_at[g_pair.wrong_next] = t;
    g_pair.wrong_next = (g_pair.wrong_next + 1) % kWrongPerSecond;
    p->addr = c.peer;
    p->last = t;
  }
  ++g_pair.refused;
  if (now - g_pair.last_log >= kRefusedLogNs) {
    g.log.info("settings requests refused for a missing or wrong pairing code: %llu so far (each answered 401 after 1 s)",
               static_cast<unsigned long long>(g_pair.refused));
    g_pair.last_log = now;
  }
  std::size_t occupied = 0;  // every open connection, streams included, this one too
  for (const auto& o : g.c) occupied += o.fd != -1;
  c.held = true;
  c.missing = code.empty();
  // One slot always stays free, so the paired phone can connect during a flood: when this
  // hold would leave none, it is answered at once instead of after its second.
  c.answer_at = occupied >= kMaxClients ? now : now + kWrongDelayNs;
  std::snprintf(c.acao, sizeof c.acao, "%.*s", static_cast<int>(acao.size()), acao.data());
  return false;
}

// Answers the held connections whose second has passed (called on every loop pass, at least
// every 100 ms).
void answer_held(std::int64_t now) {
  for (auto& c : g.c) {
    if (c.fd == -1 || !c.held || now < c.answer_at) continue;
    char acao[sizeof c.acao];
    std::memcpy(acao, c.acao, sizeof acao);
    reply(c, "401 Unauthorized", "application/json",
          c.missing ? "{\"accepted\":false,\"reason\":\"a pairing code is required\"}"
                    : "{\"accepted\":false,\"reason\":\"wrong pairing code\"}",
          acao);
  }
}

// Handles one complete request in c.in. Returns false while more bytes are needed.
bool handle(Client& c, std::int64_t now) {
  const std::string_view in(c.in, c.len);
  const std::size_t head_end = in.find("\r\n\r\n");
  if (head_end == std::string_view::npos) {
    if (c.len == kInMax) reply(c, "431 Request Header Fields Too Large", "text/plain", "too large\n");
    return c.fd == -1;
  }
  const std::string_view line = in.substr(0, in.find("\r\n"));
  const std::size_t sp1 = line.find(' ');
  const std::size_t sp2 = sp1 == std::string_view::npos ? sp1 : line.find(' ', sp1 + 1);
  if (sp2 == std::string_view::npos) {
    reply(c, "400 Bad Request", "text/plain", "bad request\n");
    return true;
  }
  const std::string_view method = line.substr(0, sp1);
  std::string_view path = line.substr(sp1 + 1, sp2 - sp1 - 1);
  if (const std::size_t q = path.find('?'); q != std::string_view::npos) path = path.substr(0, q);
  const std::string_view origin = header(in.substr(0, head_end), "Origin");
  if (method == "OPTIONS") {  // a browser's preflight: only a listed origin may go on to POST
    if (!origin_allowed(origin)) {
      g.log.info("preflight from origin %.*s refused", static_cast<int>(origin.size() > 80 ? 80 : origin.size()),
                 origin.data());
      reply(c, "403 Forbidden", "text/plain", "origin not allowed\n");
      return true;
    }
    char pre[1024];
    const std::size_t n = fitted(
        std::snprintf(pre, sizeof pre,
                      "HTTP/1.1 204 No Content\r\nAccess-Control-Allow-Origin: %.*s\r\nVary: Origin\r\n"
                      "Access-Control-Allow-Methods: GET, POST, OPTIONS\r\nAccess-Control-Allow-Headers: "
                      "Content-Type, Authorization\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
                      static_cast<int>(origin.size()), origin.data()),
        sizeof pre);
    if (n == 0) {
      send_all(c, kTooLong, sizeof kTooLong - 1);
    } else {
      send_all(c, pre, n);
    }
    drop(c, nullptr);
    return true;
  }
  if (method == "GET" && (path == "/state" || path == "/state.json")) {
    // Earlier work in this loop pass (a settings call can wait 250 ms on pullover) may have
    // made the last read old: read again before answering.
    const std::int64_t t = po::qnx::now_ns();
    if (t - g_last_refresh >= kTickNs) refresh(t);
  }
  if (method == "GET" && path == "/state") {
    std::size_t streams = 0;
    for (const auto& o : g.c) streams += o.fd != -1 && o.sse;
    if (streams >= kMaxStreams) {
      reply(c, "503 Service Unavailable", "application/json", "{\"reason\":\"too many state streams\"}");
      return true;
    }
    static const char head[] =
        "HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nCache-Control: no-store\r\n"
        "Access-Control-Allow-Origin: *\r\nConnection: keep-alive\r\n\r\n";
    c.sse = true;
    c.len = 0;
    if (!send_all(c, head, sizeof head - 1)) return true;
    char buf[1200];
    const std::size_t n = fitted(std::snprintf(buf, sizeof buf, "event: state\ndata: %s\n\n", g.obj), sizeof buf);
    if (n != 0) send_all(c, buf, n);
    return true;
  }
  if (method == "GET" && path == "/state.json") {
    reply(c, "200 OK", "application/json", g.obj);
    return true;
  }
  if (method == "GET" && path == "/health") {
    char body[128];
    std::snprintf(body, sizeof body, "{\"v\":1,\"boot_id\":\"%s\",\"uptime_ms\":%lld}", g.view.boot_id,
                  static_cast<long long>((now - g.started) / 1'000'000));
    reply(c, "200 OK", "application/json", body);
    return true;
  }
  if (method == "POST" && path == "/settings") {
    if (!origin.empty() && !origin_allowed(origin)) {
      g.log.info("settings request from origin %.*s refused", static_cast<int>(origin.size() > 80 ? 80 : origin.size()),
                 origin.data());
      reply(c, "403 Forbidden", "application/json", "{\"accepted\":false,\"reason\":\"origin not allowed\"}");
      return true;
    }
    const std::string_view acao = origin.empty() ? std::string_view("*") : origin;
    if (!authorized(c, in.substr(0, head_end), now, acao)) return true;
    const long want = content_length(in.substr(0, head_end));
    if (want <= 0 || want > 256) {
      reply(c, "400 Bad Request", "application/json", "{\"accepted\":false,\"reason\":\"a JSON body is required\"}");
      return true;
    }
    if (c.len < head_end + 4 + static_cast<std::size_t>(want)) return false;
    settings(c, in.substr(head_end + 4, static_cast<std::size_t>(want)), acao);
    return true;
  }
  reply(c, "404 Not Found", "text/plain", "not found\n");
  return true;
}

void on_readable(Client& c, std::int64_t now) {
  if (c.sse || c.held) {  // nothing more is read from these; read only to notice a close
    char tmp[256];
    const ssize_t r = recv(c.fd, tmp, sizeof tmp, 0);
    if (r == 0 || (r < 0 && errno != EAGAIN && errno != EWOULDBLOCK)) drop(c, "stream closed");
    return;
  }
  const ssize_t r = recv(c.fd, c.in + c.len, kInMax - c.len, 0);
  if (r == 0) {
    drop(c, nullptr);
    return;
  }
  if (r < 0) {
    if (errno != EAGAIN && errno != EWOULDBLOCK) drop(c, "recv failed");
    return;
  }
  c.len += static_cast<std::size_t>(r);
  handle(c, now);
}

// Takes at most kAcceptsPerPass new connections per loop pass, so a stream of new connections
// cannot keep the loop here while state reads, heartbeats and held replies wait.
constexpr int kAcceptsPerPass = 4;

void on_accept(std::int64_t now) {
  for (int n = 0; n < kAcceptsPerPass; ++n) {
    sockaddr_in from{};
    socklen_t from_len = sizeof from;
    const int fd = accept(g.lfd, reinterpret_cast<sockaddr*>(&from), &from_len);
    if (fd == -1) return;
    set_nonblock(fd);  // before anything is sent on it, the 503 below included
    Client* slot = nullptr;
    for (auto& c : g.c) {
      if (c.fd == -1) {
        slot = &c;
        break;
      }
    }
    if (!slot) {
      static const char busy[] = "HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n";
      (void)send(fd, busy, sizeof busy - 1, 0);
      close(fd);
      continue;
    }
    const int one = 1;
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
    slot->fd = fd;
    slot->peer = from.sin_addr.s_addr;
    slot->opened = now;
  }
}

} // namespace

int main(int argc, char** argv) {
  int port = kDefaultPort;
  const char* pair_file = kDefaultPairFile;
  for (int i = 1; i < argc; ++i) {
    if (std::strcmp(argv[i], "--pair-file") == 0 && i + 1 < argc) {
      pair_file = argv[++i];
    } else {
      port = std::atoi(argv[i]);
    }
  }
  const int prio = po::prio::pick(po::prio::kBridge);
  const int pe = po::qnx::set_fifo(prio);
  g.log.init("bridge");
  std::signal(SIGPIPE, SIG_IGN);  // a client that closes mid-send is an errno, not a signal
  if (const char* o = std::getenv("PO_BRIDGE_ORIGINS")) std::snprintf(g_origins, sizeof g_origins, "%s", o);
  const char* pair_why = load_pair_code(pair_file);  // before the drop: the file is root-only
  utsname u{};
  if (uname(&u) == 0) std::snprintf(g.qnx, sizeof g.qnx, "%.32s %.48s %.32s %.32s", u.sysname, u.nodename, u.release, u.machine);
  g.lfd = socket(AF_INET, SOCK_STREAM, 0);
  const int one = 1;
  sockaddr_in sa{};
  sa.sin_family = AF_INET;
  sa.sin_port = htons(static_cast<std::uint16_t>(port));
  sa.sin_addr.s_addr = htonl(INADDR_ANY);
  if (g.lfd == -1 || setsockopt(g.lfd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one) != 0 ||
      bind(g.lfd, reinterpret_cast<sockaddr*>(&sa), sizeof sa) != 0 || listen(g.lfd, 16) != 0) {
    g.log.error("cannot listen on port %d errno=%d", port, errno);
    return 1;
  }
  set_nonblock(g.lfd);
  // Still root, and only now that the port is ours (a second bridge that fails to bind
  // changes nothing): the stack's bridge writes a fresh key into /po_bkey, which only root
  // and pullover can read, and keeps a copy to send with each side request; and names
  // itself in /po_dir (for the record; pullover goes by the key). Both are unmapped again
  // before the drop. A bridge on another port does neither: its side requests are refused.
  if (port == kDefaultPort) {
    int e = 0;
    const int rfd = open("/dev/urandom", O_RDONLY);
    const bool got = rfd != -1 && read(rfd, g_key, sizeof g_key) == static_cast<ssize_t>(sizeof g_key);
    if (rfd != -1) close(rfd);
    // The key goes out bound to this pid, as one change (key_publish). Without randomness
    // the record is set to the all-zero key, so an earlier bridge's key never stays valid.
    proto::BridgeKey* k = po::qnx::open_key(true, false, proto::kStateUid, e);
    if (k) proto::key_publish(*k, getpid(), got ? g_key : nullptr);
    po::qnx::close_key(k);
    if (!k || !got) {
      std::memset(g_key, 0, sizeof g_key);
      g.log.error("no bridge key (%s, errno=%d): side requests will be refused", got ? "cannot write /po_bkey" : "no randomness", e);
    }
    if (proto::Dir* d = po::qnx::open_dir(true, e)) {
      proto::slot_publish(d->bridge, getpid());
      po::qnx::close_dir(d);
    }
  } else {
    g.log.info("not on port %d: no bridge key; this bridge's side requests will be refused", kDefaultPort);
  }
  const int dr = po::qnx::drop_privileges(kUserUid, nullptr, "/dev/bridge_probe", g.log);
  if (dr != 0) {
    g.log.error("privilege drop failed rc=%d", dr);
    return 1;
  }
  g.started = po::qnx::now_ns();
  g.seq = static_cast<std::uint64_t>(g.started / 1'000'000);
  refresh(g.started);
  g.log.info("bridge pid=%d prio=%d set_fifo=%d uid=%d port=%d settings_origins=%s", getpid(), prio, pe, getuid(), port,
             g_origins[0] ? g_origins : "none (apps without an Origin only)");
  if (g_pair.set) {
    g.log.info("pairing code set from %s: settings need it", pair_file);
  } else {
    g.log.info("%s (%s): every settings request is refused", pair_why ? pair_why : "no pairing code", pair_file);
  }
  std::int64_t next = g.started + kTickNs;
  pollfd fds[1 + kMaxClients];
  for (;;) {
    std::size_t n = 0;
    fds[n++] = {g.lfd, POLLIN, 0};
    Client* who[kMaxClients];
    for (auto& c : g.c) {
      if (c.fd == -1) continue;
      who[n - 1] = &c;
      fds[n++] = {c.fd, POLLIN, 0};
    }
    const std::int64_t now0 = po::qnx::now_ns();
    const int wait_ms = next > now0 ? static_cast<int>((next - now0) / 1'000'000) + 1 : 0;
    const int pr = poll(fds, n, wait_ms);
    const std::int64_t now = po::qnx::now_ns();
    // An overdue read of pullover comes first: after a stall (the bridge was stopped or
    // starved) no request is answered from the state read before it.
    if (now >= next) {
      refresh(now);
      next += kTickNs;
      if (next < now) next = now + kTickNs;
    }
    if (pr > 0) {
      for (std::size_t i = 1; i < n; ++i) {
        if (fds[i].revents & (POLLIN | POLLHUP | POLLERR)) on_readable(*who[i - 1], now);
      }
      if (fds[0].revents & POLLIN) on_accept(now);
    }
    for (auto& c : g.c) {
      if (c.fd != -1 && !c.sse && !c.held && now - c.opened > kRequestNs) drop(c, "request too slow");
    }
    answer_held(now);
  }
}
