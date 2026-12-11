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
// Reads are open to any web page (Access-Control-Allow-Origin: *). A settings request is
// not: a browser request carries an Origin header, and one not listed in PO_BRIDGE_ORIGINS
// (comma-separated, exact match) gets 403, and so does its preflight. Without this, any page
// open in the Mac's browser could change the pull-over side through 127.0.0.1:8090. The
// phone apps send no Origin and are not affected.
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
//   bridge [port]     default 8080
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
#include <sys/utsname.h>
#include <unistd.h>

namespace {

namespace proto = po::proto;

constexpr unsigned kUserUid = 1000;
constexpr int kDefaultPort = 8080;
constexpr std::size_t kMaxClients = 16;
constexpr std::size_t kInMax = 2048;
constexpr std::int64_t kTickNs = 100'000'000;       // read pullover every 100 ms
constexpr std::int64_t kReadBoundNs = 250'000'000;  // pullover must answer within this
constexpr std::int64_t kHeartbeatNs = 400'000'000;  // the protocol asks for at most 500 ms
constexpr std::int64_t kRefreshNs = 1'000'000'000;  // a state event at least this often
constexpr std::int64_t kRequestNs = 5'000'000'000;  // a request must arrive within this
char g_origins[512] = "";  // PO_BRIDGE_ORIGINS, read once at start

struct Client {
  int fd = -1;
  bool sse = false;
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
  proto::StateView last_ok{};  // the last view pullover gave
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

void reply(Client& c, const char* status, const char* type, const char* body, std::string_view acao = "*") {
  char head[512];
  const int bl = static_cast<int>(std::strlen(body));
  const int hl = std::snprintf(head, sizeof head,
                               "HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %d\r\nCache-Control: no-store\r\n"
                               "Access-Control-Allow-Origin: %.*s\r\nVary: Origin\r\nConnection: close\r\n\r\n",
                               status, type, bl, static_cast<int>(acao.size()), acao.data());
  if (send_all(c, head, static_cast<std::size_t>(hl))) send_all(c, body, static_cast<std::size_t>(bl));
  drop(c, nullptr);
}

int read_view(proto::StateView& v) {
  if (g.pfd == -1) {
    g.pfd = po::qnx::open_bounded("/dev/pullover", O_RDONLY, kReadBoundNs);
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
  const int n = std::snprintf(buf, sizeof buf, "event: %s\ndata: %s\n\n", event, data);
  for (auto& c : g.c) {
    if (c.fd != -1 && c.sse) send_all(c, buf, static_cast<std::size_t>(n));
  }
}

void refresh(std::int64_t now) {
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
    g.view.age_ms = g.last_ok.age_ms + (g.have_ok ? static_cast<std::uint64_t>((now - g.last_ok_ns) / 1'000'000) : 0);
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

// Finds "name" : <value> in a small JSON body. Returns the value's first character or null.
const char* json_value(std::string_view body, const char* name) {
  char pat[32];
  std::snprintf(pat, sizeof pat, "\"%s\"", name);
  const std::size_t at = body.find(pat);
  if (at == std::string_view::npos) return nullptr;
  std::size_t i = at + std::strlen(pat);
  while (i < body.size() && (body[i] == ' ' || body[i] == '\t' || body[i] == '\n' || body[i] == '\r')) ++i;
  if (i >= body.size() || body[i] != ':') return nullptr;
  ++i;
  while (i < body.size() && (body[i] == ' ' || body[i] == '\t' || body[i] == '\n' || body[i] == '\r')) ++i;
  return i < body.size() ? body.data() + i : nullptr;
}

void settings(Client& c, std::string_view body, std::string_view acao) {
  const char* v = json_value(body, "v");
  const char* s = json_value(body, "side");
  const char* end = body.data() + body.size();
  int side = -1;
  if (s && end - s >= 7 && std::strncmp(s, "\"right\"", 7) == 0) side = 0;
  if (s && end - s >= 6 && std::strncmp(s, "\"left\"", 6) == 0) side = 1;
  if (!v || end - v < 1 || *v != '1' || (end - v > 1 && v[1] >= '0' && v[1] <= '9') || side < 0) {
    reply(c, "400 Bad Request", "application/json",
          "{\"accepted\":false,\"reason\":\"expected {\\\"v\\\":1,\\\"side\\\":\\\"right\\\"|\\\"left\\\"}\"}");
    return;
  }
  proto::SideRequest r{};
  r.side = static_cast<std::uint8_t>(side);
  int e = EOK;
  if (g.pfd == -1) {
    g.pfd = po::qnx::open_bounded("/dev/pullover", O_RDONLY, kReadBoundNs);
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
    char pre[512];
    const int n = std::snprintf(pre, sizeof pre,
                                "HTTP/1.1 204 No Content\r\nAccess-Control-Allow-Origin: %.*s\r\nVary: Origin\r\n"
                                "Access-Control-Allow-Methods: GET, POST, OPTIONS\r\nAccess-Control-Allow-Headers: "
                                "Content-Type\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
                                static_cast<int>(origin.size()), origin.data());
    send_all(c, pre, static_cast<std::size_t>(n));
    drop(c, nullptr);
    return true;
  }
  if (method == "GET" && path == "/state") {
    static const char head[] =
        "HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nCache-Control: no-store\r\n"
        "Access-Control-Allow-Origin: *\r\nConnection: keep-alive\r\n\r\n";
    c.sse = true;
    c.len = 0;
    if (!send_all(c, head, sizeof head - 1)) return true;
    char buf[1200];
    const int n = std::snprintf(buf, sizeof buf, "event: state\ndata: %s\n\n", g.obj);
    send_all(c, buf, static_cast<std::size_t>(n));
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
    std::size_t want = 0;
    // Content-Length, case-insensitive name.
    for (std::size_t i = 0; i + 15 < head_end; ++i) {
      if (strncasecmp(c.in + i, "\r\nContent-Length:", 17) == 0) {
        want = static_cast<std::size_t>(std::strtoul(c.in + i + 17, nullptr, 10));
        break;
      }
    }
    if (want == 0 || want > 256) {
      reply(c, "400 Bad Request", "application/json", "{\"accepted\":false,\"reason\":\"a JSON body is required\"}");
      return true;
    }
    if (c.len < head_end + 4 + want) return false;
    settings(c, in.substr(head_end + 4, want), origin.empty() ? std::string_view("*") : origin);
    return true;
  }
  reply(c, "404 Not Found", "text/plain", "not found\n");
  return true;
}

void on_readable(Client& c, std::int64_t now) {
  if (c.sse) {  // a stream client sends nothing more; read to notice it closing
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

void on_accept(std::int64_t now) {
  for (;;) {
    const int fd = accept(g.lfd, nullptr, nullptr);
    if (fd == -1) return;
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
    set_nonblock(fd);
    const int one = 1;
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
    slot->fd = fd;
    slot->opened = now;
  }
}

} // namespace

int main(int argc, char** argv) {
  const int port = argc > 1 ? std::atoi(argv[1]) : kDefaultPort;
  const int prio = po::prio::pick(po::prio::kBridge);
  const int pe = po::qnx::set_fifo(prio);
  g.log.init("bridge");
  std::signal(SIGPIPE, SIG_IGN);  // a client that closes mid-send is an errno, not a signal
  if (const char* o = std::getenv("PO_BRIDGE_ORIGINS")) std::snprintf(g_origins, sizeof g_origins, "%s", o);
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
    if (pr > 0) {
      for (std::size_t i = 1; i < n; ++i) {
        if (fds[i].revents & (POLLIN | POLLHUP | POLLERR)) on_readable(*who[i - 1], now);
      }
      if (fds[0].revents & POLLIN) on_accept(now);
    }
    for (auto& c : g.c) {
      if (c.fd != -1 && !c.sse && now - c.opened > kRequestNs) drop(c, "request too slow");
    }
    if (now >= next) {
      refresh(now);
      next += kTickNs;
      if (next < now) next = now + kTickNs;
    }
  }
}
